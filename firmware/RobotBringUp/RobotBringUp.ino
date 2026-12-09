// WareSync - RobotBringUp
// First test of the motors and the lift servo, with the wheels in the air.
// Open the serial monitor at 115200 baud on the TTL/UART port and type one letter:
//   f b l r  drive forward / back / spin left / spin right for 1 second
//   s        stop the wheels
//   + -      more / less motor power (duty 0-255)
//   u d      lift up / lift down
//   p        pin check: each robot pin goes HIGH for 2 s, one after the other
//            (only with the L298N wires unplugged - measure with a multimeter)
//   ?        print this help again

#include <Arduino.h>

// ---- Robot pins (see the build guide, step "Wire the motor driver") ----
const int PIN_ENA = 1;    // left motor speed (PWM), ENA jumper off, wire on the input pin
const int PIN_IN1 = 21;   // left motor direction
const int PIN_IN2 = 47;   // left motor direction
const int PIN_ENB = 14;   // right motor speed (PWM), ENB jumper off, wire on the input pin
const int PIN_IN3 = 41;   // right motor direction
const int PIN_IN4 = 42;   // right motor direction
const int PIN_SERVO = 2;  // MG90S signal (orange wire)

// ---- Settings you tune on the bench ----
int driveDuty = 200;              // 0-255. On the 5 V power bank the motors need a high duty. Raise with + until both wheels turn.
const int LIFT_DOWN_DEG = 90;     // servo angle with the lever down
const int LIFT_UP_DEG = 65;       // 25 degrees of travel. Flip the sign if the lever moves the wrong way.
const uint32_t DRIVE_MS = 1000;   // each test move lasts 1 s

const uint32_t MOTOR_HZ = 1000, SERVO_HZ = 50;
const uint8_t MOTOR_BITS = 8, SERVO_BITS = 14;

uint32_t stopAt = 0;
int servoDeg = LIFT_DOWN_DEG;

void writeServo(int deg) {
  // MG90S: about 500 us = 0 deg, 2500 us = 180 deg, one pulse every 20 ms.
  uint32_t us = map(constrain(deg, 0, 180), 0, 180, 500, 2500);
  ledcWrite(PIN_SERVO, us * ((1 << SERVO_BITS) - 1) / 20000);
}

void moveServoSlowly(int target) {
  while (servoDeg != target) {
    servoDeg += (target > servoDeg) ? 1 : -1;
    writeServo(servoDeg);
    delay(15);  // slow movement keeps the pod steady and the current low
  }
}

void wheels(int left, int right) {  // -1 back, 0 stop, +1 forward
  digitalWrite(PIN_IN1, left > 0);
  digitalWrite(PIN_IN2, left < 0);
  digitalWrite(PIN_IN3, right > 0);
  digitalWrite(PIN_IN4, right < 0);
  ledcWrite(PIN_ENA, left ? driveDuty : 0);
  ledcWrite(PIN_ENB, right ? driveDuty : 0);
}

void help() {
  Serial.println("f b l r = drive 1 s | s = stop | + - = power | u d = lift | p = pin check");
  Serial.printf("power %d / 255, lift at %d deg\n", driveDuty, servoDeg);
}

void pinCheck() {
  const int pins[] = {PIN_ENA, PIN_IN1, PIN_IN2, PIN_ENB, PIN_IN3, PIN_IN4, PIN_SERVO};
  const char *names[] = {"ENA", "IN1", "IN2", "ENB", "IN3", "IN4", "SERVO"};
  wheels(0, 0);
  ledcDetach(PIN_ENA);
  ledcDetach(PIN_ENB);
  ledcDetach(PIN_SERVO);
  for (int i = 0; i < 7; i++) {
    pinMode(pins[i], OUTPUT);
    digitalWrite(pins[i], HIGH);
    Serial.printf("%s = GPIO %d is HIGH (about 3.3 V) for 2 s\n", names[i], pins[i]);
    delay(2000);
    digitalWrite(pins[i], LOW);
  }
  Serial.println("Pin check done. Press RST before driving again.");
  while (true) delay(1000);
}

void setup() {
  // Motors off before anything else.
  for (int p : {PIN_ENA, PIN_ENB, PIN_IN1, PIN_IN2, PIN_IN3, PIN_IN4}) {
    pinMode(p, OUTPUT);
    digitalWrite(p, LOW);
  }
  Serial.begin(115200);
  delay(500);
  ledcAttach(PIN_ENA, MOTOR_HZ, MOTOR_BITS);
  ledcAttach(PIN_ENB, MOTOR_HZ, MOTOR_BITS);
  ledcAttach(PIN_SERVO, SERVO_HZ, SERVO_BITS);
  wheels(0, 0);
  writeServo(servoDeg);
  Serial.println("\nWareSync RobotBringUp ready. Keep the wheels in the air.");
  help();
}

void loop() {
  if (stopAt && millis() > stopAt) {
    wheels(0, 0);
    stopAt = 0;
    Serial.println("stopped");
  }
  if (!Serial.available()) return;
  char c = Serial.read();
  switch (c) {
    case 'f': wheels(1, 1); break;
    case 'b': wheels(-1, -1); break;
    case 'l': wheels(-1, 1); break;
    case 'r': wheels(1, -1); break;
    case 's': wheels(0, 0); stopAt = 0; Serial.println("stopped"); return;
    case '+': driveDuty = min(255, driveDuty + 15); help(); return;
    case '-': driveDuty = max(0, driveDuty - 15); help(); return;
    case 'u': moveServoSlowly(LIFT_UP_DEG); help(); return;
    case 'd': moveServoSlowly(LIFT_DOWN_DEG); help(); return;
    case 'p': pinCheck(); return;
    case '?': help(); return;
    default: return;
  }
  stopAt = millis() + DRIVE_MS;
  Serial.printf("driving '%c' at power %d\n", c, driveDuty);
}
