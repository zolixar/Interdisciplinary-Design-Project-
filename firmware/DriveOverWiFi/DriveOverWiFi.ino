// WareSync - DriveOverWiFi
// Drive and lift the real robot from a phone or a Mac browser.
// The Mac server (server/main.py) uses the same letters over HTTP or the WebSocket below.
//
// Two ways onto Wi-Fi:
//   A. The robot makes its own Wi-Fi (default, WIFI_NAME left as it is).
//      Network "WareSync-Robot-XXXX", robot address 192.168.4.1. Join the Mac and the
//      phone to it. Works anywhere: lab, home, demo room. No internet on that network.
//      The password: the board makes a random one on its first start, keeps it, and
//      prints it in the serial monitor at every start. To choose your own, put 8 or
//      more characters in ROBOT_WIFI_PASSWORD.
//   B. The robot joins an existing 2.4 GHz network with one shared password (a phone
//      hotspot, a home router): put its name and password in WIFI_NAME / WIFI_PASSWORD.
//      Not university Wi-Fi: it needs a personal login and blocks devices from each other.
//      Do not commit the file with a real password in it.
// Upload, open the serial monitor at 115200 baud and read the network and address.
//
// Safety rules built in (Assignment 2, R7 and R12):
//   - wheels move only while a drive button is held (the page repeats it every 200 ms)
//   - releasing the button or pressing STOP stops the wheels at once
//   - no command for 0.5 s -> wheels stop (lost Wi-Fi, closed page, crashed host)
//   - the loop watchdog restarts the board if the code freezes
//   - start the ESP32 on USB with the AA switch off. Enable motor power once the controls are ready.
//
// HTTP interface (the robot's own page and the Mac server with --link http):
//   GET /cmd?c=F&id=12   c = F B L R (hold) | NF NB NL NR (nudge) | U D (lift) | S (stop)
//                        reply: {"state":"...","last":12,"lift":"down"}
//   GET /frame.jpg       one 320x240 JPEG from the floor camera
//   GET /status          same JSON as /cmd, without a command
//   GET /speed?d=150     set the drive speed (duty MIN_DUTY..MAX_DUTY); the page slider uses it
//
// WebSocket interface (the Mac server with --link ws, lower delay, R3):
//   ws://<robot>:81/     send the text "F 12" (letter, space, command id)
//                        reply: the same JSON as /cmd. Send "? 0" for the status
//                        alone; that reply has "status":true.
//   One link at a time. Closing the link stops the wheels at once.

#include <Arduino.h>
#include <WiFi.h>
#include <WebServer.h>
#include "esp_camera.h"
#include "SHA1Builder.h"
#include "base64.h"
#include <Preferences.h>
#include "esp_mac.h"

// ---- B: join an existing network (leave as it is for A) ----
const char *WIFI_NAME = "PUT_WIFI_NAME_HERE";
const char *WIFI_PASSWORD = "PUT_WIFI_PASSWORD_HERE";
// ---- A: the robot's own network ----
const char *ROBOT_WIFI_PASSWORD = "";  // empty = random one made by the board (see the serial monitor)
const int ROBOT_WIFI_CHANNEL = 6;

// ---- Robot pins (same as RobotBringUp) ----
const int PIN_ENA = 1, PIN_IN1 = 21, PIN_IN2 = 47;   // left motor
const int PIN_ENB = 14, PIN_IN3 = 41, PIN_IN4 = 42;  // right motor
const int PIN_SERVO = 2;

// ---- Settings to calibrate (build guide, step "First drive") ----
// Calibrate drive and nudge duty with the four-AA holder installed and the pod loaded.
const int MAX_DUTY = 240;          // highest duty the speed slider allows
const int START_DUTY = 160;        // speed at power-on, before the slider moves. Top speed must stay at or below 0.25 m/s (1.5 m in 6 s or more).
const int MIN_DUTY = 60;           // lowest duty the speed slider allows
const int NUDGE_DUTY = 200;        // lowest duty where both wheels start every time; aim for about 0.10 m/s
const int TRIM_LEFT = 0;           // add or remove duty if the robot pulls to one side
const int TRIM_RIGHT = 0;
const int TURN_INNER_PERCENT = 35;  // Left/Right: inner wheel runs at this % of the drive speed, so the robot curves forward. 0 = pivot on the inner wheel.
const uint32_t NUDGE_LINE_MS = 100;   // 0.10 m/s x 0.1 s = 1 cm
const uint32_t NUDGE_TURN_MS = 50;    // about 4 degrees
const uint32_t TIMEOUT_MS = 500;      // stop when no command arrives for 0.5 s
const int LIFT_DOWN_DEG = 90, LIFT_UP_DEG = 65;

const uint32_t MOTOR_HZ = 1000, SERVO_HZ = 50;
const uint8_t MOTOR_BITS = 8, SERVO_BITS = 14;

int driveDuty = START_DUTY;        // live drive speed, set from the page slider (GET /speed?d=)

WebServer server(80);
WiFiServer wsServer(81);
WiFiClient wsClient;
bool wsOpen = false;
bool cameraReady = false;
bool ownNetwork = false;  // true = A, the robot's own Wi-Fi
const char *state = "stopped";
uint32_t lastCommandMs = 0, nudgeEndMs = 0;
long lastId = -1;
bool driving = false;
int servoDeg = LIFT_DOWN_DEG, servoTarget = LIFT_DOWN_DEG;
uint32_t servoStepMs = 0;

void writeServo(int deg) {
  uint32_t us = map(constrain(deg, 0, 180), 0, 180, 500, 2500);
  ledcWrite(PIN_SERVO, us * ((1 << SERVO_BITS) - 1) / 20000);
}

// -1 back, 0 stop, +1 forward. dutyRight < 0 means the same duty as the left wheel.
void wheels(int left, int right, int duty, int dutyRight = -1) {
  if (dutyRight < 0) dutyRight = duty;
  digitalWrite(PIN_IN1, left > 0);
  digitalWrite(PIN_IN2, left < 0);
  digitalWrite(PIN_IN3, right > 0);
  digitalWrite(PIN_IN4, right < 0);
  ledcWrite(PIN_ENA, left ? constrain(duty + TRIM_LEFT, 0, 255) : 0);
  ledcWrite(PIN_ENB, right ? constrain(dutyRight + TRIM_RIGHT, 0, 255) : 0);
  driving = left || right;
}

void stopWheels(const char *why) {
  wheels(0, 0, 0);
  nudgeEndMs = 0;
  state = why;
}

void statusJson(char *json, size_t size, bool statusOnly) {
  snprintf(json, size, "{\"state\":\"%s\",\"last\":%ld,\"lift\":\"%s\",\"speed\":%d%s}", state, lastId,
           servoTarget == LIFT_UP_DEG ? "up" : "down", driveDuty, statusOnly ? ",\"status\":true" : "");
}

void reply() {
  char json[128];
  statusJson(json, sizeof json, false);
  server.send(200, "application/json", json);
}

// GET /speed?d=150 sets the live drive speed (clamped to MIN_DUTY..MAX_DUTY). Lost at restart.
void handleSpeed() {
  if (server.hasArg("d")) driveDuty = constrain(server.arg("d").toInt(), MIN_DUTY, MAX_DUTY);
  reply();
}

// Runs one command letter. Used by HTTP /cmd and by the WebSocket. false = unknown letter.
bool runCommand(const String &c, long id) {
  lastId = id;
  lastCommandMs = millis();
  if (c == "S") stopWheels("stopped");
  else if (c == "F") { wheels(1, 1, driveDuty); state = "forward"; }
  else if (c == "B") { wheels(-1, -1, driveDuty); state = "back"; }
  // Left/Right curve forward: the inner wheel turns slower than the outer one.
  else if (c == "L") { int inner = driveDuty * TURN_INNER_PERCENT / 100; wheels(inner ? 1 : 0, 1, inner, driveDuty); state = "left"; }
  else if (c == "R") { int inner = driveDuty * TURN_INNER_PERCENT / 100; wheels(1, inner ? 1 : 0, driveDuty, inner); state = "right"; }
  else if (c == "NF" || c == "NB" || c == "NL" || c == "NR") {
    int l = (c == "NF" || c == "NR") ? 1 : -1;
    int r = (c == "NF" || c == "NL") ? 1 : -1;
    wheels(l, r, NUDGE_DUTY);
    nudgeEndMs = millis() + ((c == "NF" || c == "NB") ? NUDGE_LINE_MS : NUDGE_TURN_MS);
    state = "nudge";
  }
  else if (c == "U") servoTarget = LIFT_UP_DEG;
  else if (c == "D") servoTarget = LIFT_DOWN_DEG;
  else return false;
  return true;
}

void handleCommand() {
  if (!runCommand(server.arg("c"), server.arg("id").toInt())) {
    server.send(400, "text/plain", "unknown command");
    return;
  }
  reply();
}

// ---------------- WebSocket on port 81 (RFC 6455, text messages only) ----------------
bool wsRead(uint8_t *buf, size_t n, uint32_t waitMs) {  // read exactly n bytes or give up
  uint32_t start = millis();
  size_t got = 0;
  while (got < n) {
    if (!wsClient.connected() || millis() - start > waitMs) return false;
    int a = wsClient.available();
    if (a > 0) got += wsClient.read(buf + got, n - got);
    else delay(1);
  }
  return true;
}

void wsSend(uint8_t opcode, const char *data, size_t n) {  // server frames are not masked
  uint8_t head[4] = {(uint8_t)(0x80 | opcode), 0, 0, 0};
  size_t h = 2;
  if (n < 126) head[1] = n;
  else { head[1] = 126; head[2] = n >> 8; head[3] = n & 0xFF; h = 4; }
  wsClient.write(head, h);
  if (n) wsClient.write((const uint8_t *)data, n);
}

void wsClose(const char *why) {
  if (wsOpen && wsClient.connected()) wsSend(0x8, "", 0);
  wsClient.stop();
  wsOpen = false;
  if (driving) stopWheels("link lost");
  Serial.printf("WebSocket closed (%s)\n", why);
}

void wsAccept() {
  WiFiClient c = wsServer.accept();
  if (!c) return;
  if (wsOpen) { c.stop(); return; }  // one link at a time
  wsClient = c;
  String key;
  uint32_t start = millis();
  while (wsClient.connected() && millis() - start < 1000) {  // read the upgrade request
    if (!wsClient.available()) { delay(1); continue; }
    String line = wsClient.readStringUntil('\n');
    line.trim();
    if (line.length() == 0) break;  // blank line = end of the headers
    if (line.substring(0, 18).equalsIgnoreCase("Sec-WebSocket-Key:")) { key = line.substring(18); key.trim(); }
  }
  if (key.length() == 0) { wsClient.stop(); return; }
  key += "258EAFA5-E914-47DA-95CA-C5AB0DC85B11";
  SHA1Builder sha1;
  sha1.begin();
  sha1.add((const uint8_t *)key.c_str(), key.length());
  sha1.calculate();
  uint8_t sha[20];
  sha1.getBytes(sha);
  String accept = base64::encode(sha, 20);
  wsClient.printf("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                  "Sec-WebSocket-Accept: %s\r\n\r\n", accept.c_str());
  wsClient.setNoDelay(true);
  wsOpen = true;
  Serial.println("WebSocket open");
}

void wsPoll() {
  if (!wsOpen) { wsAccept(); return; }
  if (!wsClient.connected()) { wsClose("dropped"); return; }
  if (wsClient.available() < 2) return;
  uint8_t h[2];
  if (!wsRead(h, 2, 200)) { wsClose("read failed"); return; }
  uint8_t opcode = h[0] & 0x0F;
  size_t n = h[1] & 0x7F;
  if (n == 126) {
    uint8_t ext[2];
    if (!wsRead(ext, 2, 200)) { wsClose("read failed"); return; }
    n = (ext[0] << 8) | ext[1];
  }
  if (n > 120 || !(h[1] & 0x80)) { wsClose("bad frame"); return; }  // commands are short; clients must mask
  uint8_t mask[4], data[121];
  if (!wsRead(mask, 4, 200) || !wsRead(data, n, 200)) { wsClose("read failed"); return; }
  for (size_t i = 0; i < n; i++) data[i] ^= mask[i % 4];
  data[n] = 0;
  if (opcode == 0x8) { wsClose("closed by the Mac"); return; }
  if (opcode == 0x9) { wsSend(0xA, (const char *)data, n); return; }  // ping -> pong
  if (opcode != 0x1) return;
  String text = (const char *)data;  // "F 12"
  int space = text.indexOf(' ');
  String c = space < 0 ? text : text.substring(0, space);
  long id = space < 0 ? 0 : text.substring(space + 1).toInt();
  char json[128];
  if (c == "?") statusJson(json, sizeof json, true);
  else if (runCommand(c, id)) statusJson(json, sizeof json, false);
  else snprintf(json, sizeof json, "{\"error\":\"unknown command\",\"last\":%ld}", id);
  wsSend(0x1, json, strlen(json));
}

void handleFrame() {
  if (!cameraReady) { server.send(503, "text/plain", "camera offline"); return; }
  camera_fb_t *fb = esp_camera_fb_get();
  if (!fb) { server.send(503, "text/plain", "capture failed"); return; }
  server.sendHeader("Cache-Control", "no-store");
  server.send_P(200, "image/jpeg", (const char *)fb->buf, fb->len);
  esp_camera_fb_return(fb);
}

const char PAGE[] PROGMEM = R"HTML(<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,user-scalable=no">
<title>WareSync robot</title><style>
body{margin:0;font:16px system-ui,sans-serif;background:#111;color:#eee;display:grid;gap:12px;padding:12px;max-width:520px;margin:auto}
img{width:100%;aspect-ratio:4/3;background:#000;border-radius:8px;transform:rotate(180deg)}
.pad{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
button{min-height:64px;font:600 18px system-ui;border:0;border-radius:10px;background:#2b3a4a;color:#fff;touch-action:none;user-select:none}
button:active{background:#4b6a8a}#stop{background:#c62828;min-height:84px;font-size:26px}
.row{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}#st{font-family:ui-monospace,monospace}
.spd{display:grid;grid-template-columns:auto 1fr 3ch;gap:10px;align-items:center}#spd{width:100%;height:36px}
</style><img id="cam" alt="Floor camera"><div id="st">connecting</div>
<div class="pad"><span></span><button data-h="F">Forward</button><span></span>
<button data-h="L">Left</button><span></span><button data-h="R">Right</button>
<span></span><button data-h="B">Back</button><span></span></div>
<div class="row"><button data-n="NF">Nudge F</button><button data-n="NB">Nudge B</button><button data-n="NL">Nudge L</button><button data-n="NR">Nudge R</button></div>
<div class="row" style="grid-template-columns:1fr 1fr"><button data-n="U">Lift up</button><button data-n="D">Lift down</button></div>
<label class="spd">Speed <input id="spd" type="range" min="%MIN%" max="%MAX%" step="5"> <b id="spv"></b></label>
<button id="stop">STOP</button><script>
let id=0,timer=null;const st=document.getElementById('st');
async function send(c){try{const r=await fetch('/cmd?c='+c+'&id='+(++id));const j=await r.json();show(j)}catch(e){st.textContent='no answer from robot'}}
const spd=document.getElementById('spd'),spv=document.getElementById('spv');let sliding=false;
function show(j){st.textContent=j.state+' | lift '+j.lift+' | #'+j.last;if(!sliding){spd.value=j.speed;spv.textContent=j.speed}}
spd.oninput=()=>{sliding=true;spv.textContent=spd.value;fetch('/speed?d='+spd.value)};
spd.onchange=()=>{fetch('/speed?d='+spd.value).then(r=>r.json()).then(j=>{sliding=false;show(j)})};
fetch('/status').then(r=>r.json()).then(show).catch(()=>{});
function release(){if(timer){clearInterval(timer);timer=null;send('S')}}
document.querySelectorAll('[data-h]').forEach(b=>{b.onpointerdown=e=>{e.preventDefault();b.setPointerCapture(e.pointerId);release();send(b.dataset.h);timer=setInterval(()=>send(b.dataset.h),200)};b.onpointerup=b.onpointercancel=b.onlostpointercapture=release});
document.querySelectorAll('[data-n]').forEach(b=>b.onclick=()=>send(b.dataset.n));
document.getElementById('stop').onpointerdown=()=>{release();send('S')};
document.addEventListener('visibilitychange',release);
const cam=document.getElementById('cam');(function next(){const i=new Image();i.onload=()=>{cam.src=i.src;setTimeout(next,200)};i.onerror=()=>setTimeout(next,1000);i.src='/frame.jpg?'+Date.now()})();
</script></html>)HTML";

bool startCamera() {
  camera_config_t c = {};
  c.pin_pwdn = -1; c.pin_reset = -1; c.pin_xclk = 15;
  c.pin_sccb_sda = 4; c.pin_sccb_scl = 5;
  c.pin_d0 = 11; c.pin_d1 = 9; c.pin_d2 = 8; c.pin_d3 = 10;
  c.pin_d4 = 12; c.pin_d5 = 18; c.pin_d6 = 17; c.pin_d7 = 16;
  c.pin_vsync = 6; c.pin_href = 7; c.pin_pclk = 13;
  c.xclk_freq_hz = 20000000;
  // Timer 3 / channel 7 keep the camera clock away from the motor and servo PWM.
  c.ledc_timer = LEDC_TIMER_3;
  c.ledc_channel = LEDC_CHANNEL_7;
  c.pixel_format = PIXFORMAT_JPEG;   // colour JPEG; the Mac converts it to grayscale
  c.frame_size = FRAMESIZE_QVGA;     // 320x240, about 10 KB per frame
  c.jpeg_quality = 12;
  c.fb_count = 2;
  c.grab_mode = CAMERA_GRAB_LATEST;
  c.fb_location = CAMERA_FB_IN_PSRAM;
  return esp_camera_init(&c) == ESP_OK;
}

// A: make a random password once and keep it in flash (survives uploads and restarts)
String robotPassword() {
  if (strlen(ROBOT_WIFI_PASSWORD) >= 8) return ROBOT_WIFI_PASSWORD;
  Preferences prefs;
  prefs.begin("waresync", false);
  String pw = prefs.getString("appass", "");
  if (pw.length() < 8) {
    const char *letters = "abcdefghjkmnpqrstuvwxyz23456789";  // no 0/o, 1/l/i: easy to type on a phone
    pw = "";
    for (int i = 0; i < 10; i++) pw += letters[esp_random() % 31];
    prefs.putString("appass", pw);
  }
  prefs.end();
  return pw;
}

String startWiFi() {
  ownNetwork = strcmp(WIFI_NAME, "PUT_WIFI_NAME_HERE") == 0;
  if (ownNetwork) {
    WiFi.mode(WIFI_AP);  // radio on first, so esp_random() gives true random numbers
    uint8_t mac[6];
    esp_read_mac(mac, ESP_MAC_WIFI_SOFTAP);  // this board's own address, read from its chip
    char name[32];
    snprintf(name, sizeof name, "WareSync-Robot-%02X%02X", mac[4], mac[5]);
    String pw = robotPassword();
    WiFi.softAP(name, pw.c_str(), ROBOT_WIFI_CHANNEL, 0, 4);  // visible, up to 4 phones/Macs
    WiFi.setSleep(false);
    Serial.println("------------------------------------------------");
    Serial.printf("Robot Wi-Fi:  %s\n", name);
    Serial.printf("Password:     %s\n", pw.c_str());
    Serial.println("Join the Mac and the phone to this network.");
    Serial.println("------------------------------------------------");
    return WiFi.softAPIP().toString();  // 192.168.4.1
  }
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);  // lower delay for commands
  WiFi.begin(WIFI_NAME, WIFI_PASSWORD);
  Serial.print("Joining Wi-Fi");
  while (WiFi.status() != WL_CONNECTED) { delay(300); Serial.print('.'); }
  Serial.println();
  return WiFi.localIP().toString();
}

bool linkUp() {  // is anyone able to reach the robot?
  return ownNetwork ? WiFi.softAPgetStationNum() > 0 : WiFi.status() == WL_CONNECTED;
}

void setup() {
  for (int p : {PIN_ENA, PIN_ENB, PIN_IN1, PIN_IN2, PIN_IN3, PIN_IN4}) {
    pinMode(p, OUTPUT);
    digitalWrite(p, LOW);
  }
  Serial.begin(115200);
  delay(500);
  ledcAttach(PIN_ENA, MOTOR_HZ, MOTOR_BITS);
  ledcAttach(PIN_ENB, MOTOR_HZ, MOTOR_BITS);
  ledcAttach(PIN_SERVO, SERVO_HZ, SERVO_BITS);
  stopWheels("stopped");
  writeServo(servoDeg);

  cameraReady = startCamera();
  Serial.println(cameraReady ? "Camera ready" : "Camera failed - check the ribbon");

  String address = startWiFi();
  Serial.printf("Open http://%s on your phone or Mac\n", address.c_str());

  server.on("/", [] {
    String page = FPSTR(PAGE);
    page.replace("%MIN%", String(MIN_DUTY));
    page.replace("%MAX%", String(MAX_DUTY));
    server.send(200, "text/html", page);
  });
  server.on("/cmd", handleCommand);
  server.on("/status", reply);
  server.on("/speed", handleSpeed);
  server.on("/frame.jpg", handleFrame);
  server.begin();
  wsServer.begin();
  wsServer.setNoDelay(true);
  Serial.printf("WebSocket link: ws://%s:81/\n", address.c_str());
  enableLoopWDT();  // restart if loop() freezes for about 5 s
}

void loop() {
  server.handleClient();
  wsPoll();
  uint32_t now = millis();
  if (nudgeEndMs && now >= nudgeEndMs) stopWheels("stopped");
  if (driving && !nudgeEndMs && now - lastCommandMs > TIMEOUT_MS) stopWheels("timeout stop");
  if (driving && !linkUp()) stopWheels("wifi lost");
  if (servoDeg != servoTarget && now - servoStepMs >= 15) {  // move the lift 1 degree every 15 ms
    servoDeg += servoTarget > servoDeg ? 1 : -1;
    writeServo(servoDeg);
    servoStepMs = now;
  }
}
