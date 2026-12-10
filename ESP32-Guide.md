# ESP32-S3 guide for the WareSync robot

This guide covers the robot's brain: the **ESP32-S3 N16R8 board with the OV3660 camera**. It shows how to run the camera, upload a sketch, test the motors and lift, and drive the robot over Wi-Fi. A USB power bank powers the ESP32 camera board. The kit’s four-AA holder supplies the motors and lift. For the full build (chassis, power, wiring, lift), open the build guide website: [website/index.html](website/index.html).

[Run the camera](#1-run-the-camera) · [Know your board](#2-know-your-board) · [Prepare the terminal](#3-prepare-the-terminal) · [Upload a sketch](#4-upload-a-sketch) · [Robot pins](#5-robot-pins) · [Robot sketches](#6-robot-sketches) · [Restore the camera](#7-restore-the-camera) · [Camera settings](#8-camera-settings) · [Troubleshoot](#9-troubleshoot)

## Project files

| File | Runs on | What it is |
|---|---|---|
| [CameraTest/CameraTest.ino](CameraTest/CameraTest.ino) | ESP32 | Tested camera sketch. Sends 800 × 600 JPEGs over the USB cable. |
| [CameraTest/live_camera.py](CameraTest/live_camera.py) | Mac | Reads the pictures from USB and serves the viewer page. Python standard library only. |
| [CameraTest/live_camera.html](CameraTest/live_camera.html) | Browser | The viewer page. Python reads it when it starts, so restart Python after you edit it. |
| [firmware/RobotBringUp](firmware/RobotBringUp/RobotBringUp.ino) | ESP32 | First motor and lift test, typed from the serial monitor. Wheels in the air. |
| [firmware/DriveOverWiFi](firmware/DriveOverWiFi/DriveOverWiFi.ino) | ESP32 | Drive, nudge and lift from a phone or Mac on Wi-Fi, with the 0.5 s safety stop and the floor camera. |
| `bootloader.bin` (in each sketch folder) | ESP32 startup | The startup file your board needs. Every sketch folder must contain a copy. See [Know your board](#the-setting-unique-to-your-board). |
| [startup-backup/original-startup.bin](startup-backup/original-startup.bin) | Backup only | The board's original Arduino startup area, read before the fix. Do not upload it. |

All three sketches compile with the settings in this guide (checked on 02/12/2026 with Espressif Arduino core 4.0.0; DriveOverWiFi with the WebSocket rechecked on 07/12/2026).

## 1. Run the camera

The camera sketch stays on the board when you unplug it. To watch the camera:

1. Connect the Mac to the board socket labelled **TTL** or **UART** with a USB **data** cable. This one cable gives power and carries the pictures.
2. In **Antigravity**, choose **File → Open Folder** and open the [CameraTest](CameraTest/) folder. Then choose **Terminal → New Terminal**.
3. Run:

   ~~~sh
   python3 live_camera.py
   ~~~

4. Open [the live viewer](http://127.0.0.1:8765/) on this Mac. After a short delay you should see **● Live**, **800 × 600** and a moving picture. Wave at the lens. Keep the terminal open.

If your terminal is in another folder, paste these two lines. The space before `/CameraTest` is part of the folder name.

~~~sh
cd "$HOME/Github Projects/Interdisciplinary Design Project /CameraTest"
python3 live_camera.py
~~~

- **Pause feed** freezes the picture in that tab.
- **Ctrl+C** in the terminal stops Python and frees the USB port. Closing the browser tab does not stop Python.
- The page turns the picture 180°. Saved pictures keep the sensor's own direction.

**Save one picture** while the viewer runs. Open a second terminal and run this. Change the file name for each new picture.

~~~sh
curl --fail --silent --show-error -H 'X-Camera-Viewer: 1' http://127.0.0.1:8765/frame.jpg -o snapshot.jpg
~~~

## 2. Know your board

The picture travels like this: **lens → OV3660 sensor → ESP32 → USB cable → Python on the Mac → browser.** If the browser opens but says “Camera timed out”, the Mac side works. Look at the board, the cable and the sketch.

| Part | What it does |
|---|---|
| ESP32-S3 N16R8 | The microcontroller. 16 MB flash keeps programs. 8 MB OPI PSRAM holds picture buffers. |
| OV3660 and ribbon cable | The camera. It reports ID `0x3660`. Turn the power off before you touch the ribbon or its latch. |
| TTL/UART USB-C | Connect this socket to the power bank on the robot or to the Mac for uploads, serial messages and the camera bench test. USB-A–to–C and C–to–C data cables both worked on the Mac. |
| OTG USB-C | The chip's own USB. We do not use it in this project. |
| RST and BOOT | RST restarts the board. Hold BOOT while you press RST to put the board in upload mode. |
| Sketch, firmware | A sketch is the C++ code you write. Firmware is the compiled program stored on the board. |
| Bootloader, partition table | The bootloader starts the program. The partition table says where the program and data sit in flash. |
| USB port name, web port | `/dev/cu.usbmodem5D300083031` is the board's USB name on this Mac. `8765` is the viewer's web port. `127.0.0.1` means "this Mac", so it does not work from a phone. |

### The setting unique to your board

The normal Arduino bootloader kept restarting with **XMC flash startup fail** before any sketch ran. The flash chip reports maker `0x20` and device `0x7018`. A bootloader that knows this chip fixed it. That is the `bootloader.bin` file. With core 4.0.0, the build uses a `bootloader.bin` that sits in the sketch folder, so **copy it into every new sketch folder**. [Related Espressif issue](https://github.com/espressif/esp-idf/issues/18947)

Its SHA-256 fingerprint is `ca35c864d1f7978c2107b9c8cf4edacf49f38f5bcc6067c8097bd459b533a504`.

Tested settings: **Espressif Arduino core 4.0.0**, board **ESP32S3 Dev Module**, **16 MB flash**, **OPI PSRAM**, **USB CDC On Boot: Disabled** (for the TTL/UART socket), upload speed **460800**. Baud is the speed of the serial link: the camera test streams at **4000000**, the robot sketches print at **115200**. [Espressif board settings](https://docs.espressif.com/projects/arduino-esp32/en/latest/guides/tools_menu.html)

## 3. Prepare the terminal

Paste this block in each new terminal before you build or upload. It goes to the project folder, finds the Arduino command-line tool inside the Arduino IDE app, and gives short names to the board settings and the port.

~~~sh
project="$HOME/Github Projects/Interdisciplinary Design Project "
cd "$project"
cli="/Applications/Arduino IDE.app/Contents/Resources/app/lib/backend/resources/arduino-cli"
config="$HOME/.arduinoIDE/arduino-cli.yaml"
board='esp32:esp32:esp32s3:FlashSize=16M,PSRAM=opi,CDCOnBoot=default,UploadSpeed=460800'
board_wifi='esp32:esp32:esp32s3:FlashSize=16M,PSRAM=opi,CDCOnBoot=default,PartitionScheme=app3M_fat9M_16MB,UploadSpeed=460800'
port='/dev/cu.usbmodem5D300083031'
"$cli" version
"$cli" core list --config-file "$config"
ls /dev/cu.*
~~~

- You should see `esp32:esp32 4.0.0` and your board's port. If the port name changed, update `port`.
- `board` is for small sketches. `board_wifi` gives the program 3 MB of space, which Wi-Fi + camera sketches need.
- Keep the Arduino IDE app installed. The `cli` tool lives inside it. If you move the app, update `cli`.
- On a new Mac, install the Espressif board package first. [Espressif installation guide](https://docs.espressif.com/projects/arduino-esp32/en/latest/installing.html)

## 4. Upload a sketch

Practise with a tiny sketch you can recognise.

1. Next to `CameraTest`, make a folder named `HelloBoard`. Inside it, make `HelloBoard.ino`. Arduino needs the folder and the main file to share a name.

   ~~~cpp
   void setup() {
     Serial.begin(115200);
   }

   void loop() {
     Serial.print("Uptime in seconds = ");
     Serial.println(millis() / 1000);
     delay(1000);
   }
   ~~~

2. In the prepared terminal, copy the startup file and compile. **Compile** only builds the program on the Mac, so the camera can keep running.

   ~~~sh
   cp CameraTest/bootloader.bin HelloBoard/bootloader.bin
   "$cli" compile --config-file "$config" --fqbn "$board" HelloBoard
   ~~~

3. To **upload** (write it to the board), first stop the camera viewer with **Ctrl+C** and close any serial monitor. Then:

   ~~~sh
   "$cli" compile --config-file "$config" --fqbn "$board" --upload --port "$port" HelloBoard
   ~~~

4. Read the messages:

   ~~~sh
   "$cli" monitor --config-file "$config" --port "$port" --config baudrate=115200
   ~~~

   A new uptime line appears every second. Press **RST** and the count starts again. Press **Ctrl+C** to leave the monitor before the next upload.

## 5. Robot pins

Plug the team’s 5 V USB power bank into the board’s **TTL/UART USB-C socket**. It powers the ESP32 and camera. For uploads and serial tests, move that same cable to the Mac. Leave the board’s 5V and 3V3 pins open.

Fit four 1.5 V alkaline AAs in series in the kit holder (6 V nominal). Holder positive goes through a 3 A inline fuse beside the holder, then the existing onboard kill switch, before branching to the L298N motor input (`VS`, marked `12V`) and the input of a 5 V regulator. With `5V-EN` removed, the regulator feeds the L298N logic terminal and MG90S servo. Join holder negative, regulator ground, L298N GND, servo brown and ESP32 GND. Keep the USB and AA positives separate. See the [circuit](website/index.html#circuit) and [voltage checks](website/index.html#power).

The camera already uses 14 pins. Other pins are taken by the flash and PSRAM, the USB, the TTL/UART link and the start-up "strapping" pins. The robot needs 7 more pins: 6 for the L298N motor driver and 1 for the servo.

**Do not use these pins for the robot:**

| Pins | Used by |
|---|---|
| 4–13, 15–18 | Camera (see [Camera pins](#camera-pins)) |
| 26–37 | Flash and OPI PSRAM inside the module |
| 43, 44 | TTL/UART (upload and serial monitor) |
| 19, 20 | Native USB (OTG socket) |
| 0, 3, 45, 46 | Strapping pins (they decide how the chip starts) |
| 38, 39, 40 | SD-card slot on many of these carriers |
| 48 | RGB LED on many carriers |

**Planned robot pins:**

| Signal | GPIO | Goes to | Note |
|---|---|---|---|
| ENA (left speed) | 1 | L298N ENA | PWM to the input pin, jumper removed. A 10 kΩ pull-down connects ENA to driver GND. |
| IN1 | 21 | L298N IN1 | Left direction |
| IN2 | 47 | L298N IN2 | Left direction |
| ENB (right speed) | 14 | L298N ENB | PWM to the input pin, jumper removed. A separate 10 kΩ pull-down connects ENB to driver GND. |
| IN3 | 41 | L298N IN3 | Right direction |
| IN4 | 42 | L298N IN4 | Right direction |
| Servo signal | 2 | MG90S orange wire | 50 Hz PWM. If your board's LED sits on GPIO 2, it will glow dimly. That is harmless. |
| GND | GND | L298N GND | Common reference for motor control and servo signals. |

Before wiring, run the `p` pin check in RobotBringUp with the L298N unplugged. Each pin should read about 3.3 V when HIGH. All seven GPIOs in the table are assigned. If one is missing on your header, use the exact carrier pinout to identify an exposed, unused, output-capable GPIO. Update both sketches and repeat the pin check.

With both supplies disconnected, check the driver schematic for onboard enable pull-downs. Fit a 10 kΩ resistor from each enable input that lacks one to driver GND. Keep the adjacent 5 V jumper pins clear of the ESP32 wires. With the motor leads disconnected, power the ESP32 and driver and verify both enable inputs stay near 0 V while reset is held and after startup at idle. [Signal diagram and wiring steps](website/index.html#driver)

## 6. Robot sketches

Both sketches live in the [firmware](firmware/) folder and already contain `bootloader.bin`.

### RobotBringUp: first motor and lift test

Raise the wheels off the ground. Keep the AA switch off while you upload. The Mac powers the ESP32 and carries the serial commands for this test.

~~~sh
"$cli" compile --config-file "$config" --fqbn "$board" --upload --port "$port" firmware/RobotBringUp
"$cli" monitor --config-file "$config" --port "$port" --config baudrate=115200
~~~

Wait for the command menu and check polarity and the unloaded 5 V rail. With the wheels raised, turn on the AA switch. Use the minus key to lower the starting duty, then test a wheel command and the lift while measuring the loaded supplies. Type one letter and press Return.

| Key | Action |
|---|---|
| `f` `b` `l` `r` | Forward, back, spin left, spin right for 1 second |
| `s` | Stop |
| `+` `-` | More or less motor power |
| `u` `d` | Lift up or down (slowly) |
| `p` | Pin check (L298N unplugged). Each pin goes HIGH for 2 s. |

If a wheel turns the wrong way, swap that motor's two wires on the L298N. If the lever moves the wrong way, swap the `LIFT_UP_DEG` and `LIFT_DOWN_DEG` values.

### DriveOverWiFi: drive from a phone or Mac

1. Choose how the robot gets onto Wi-Fi:
   - **Its own network (the default).** Leave `WIFI_NAME` as it is. The robot makes a network called `WareSync-Robot-XXXX` and is always at `192.168.4.1`. It works in any room. University Wi-Fi does not work for the robot: it needs a personal login and blocks devices from reaching each other.
   - **A phone hotspot or home router.** Put its **2.4 GHz** name and password in `WIFI_NAME` and `WIFI_PASSWORD`. Do not share or commit the file with the real password in it.
2. Turn the AA switch off. With the ESP32 plugged into the Mac, upload with the Wi-Fi board settings.

   ~~~sh
   "$cli" compile --config-file "$config" --fqbn "$board_wifi" --upload --port "$port" firmware/DriveOverWiFi
   "$cli" monitor --config-file "$config" --port "$port" --config baudrate=115200
   ~~~

3. The monitor prints the robot's network, then `Open http://…`.
   - **On its own network:** it also prints `Robot Wi-Fi: WareSync-Robot-XXXX` and `Password: …`. The board made the password on its first start and keeps it through restarts and uploads. To choose your own, put 8 or more characters in `ROBOT_WIFI_PASSWORD`.
4. Close the serial monitor and move the ESP32's USB cable from the Mac to the power bank. Join the phone or Mac to the robot's network or chosen hotspot. Open the address from the monitor (`http://192.168.4.1` on the robot's own network).
5. Check the camera feed. With the wheels raised, turn on the AA switch and **hold** a drive button to test motion. Release it or press **STOP** to stop. The nudge buttons make one short step (1 cm or about 4°) for centring on a cell.

Safety built into the sketch: wheels stop when the button is released, when STOP is pressed, and when no command arrives for **0.5 s**. A watchdog restarts the board if the code freezes. Test all three stop cases before the robot touches the floor.

Calibrate `MAX_DUTY` on the assembled robot. A 1.5 m drive must take at least 6 s to meet the **0.25 m/s** speed limit. Adjust `NUDGE_DUTY` for short moves, `TRIM_LEFT` and `TRIM_RIGHT` for straight travel, and the lift angles for the pod.

The robot also serves `GET /frame.jpg` (320 × 240 JPEG for the floor markers), `GET /cmd?c=F&id=1` and `GET /status`. For the Mac server it also has a **WebSocket on port 81**: send the text `F 12` (letter, space, command id) and it replies with the same JSON. Only one link is allowed at a time. Closing the link stops the wheels at once. The monitor prints `WebSocket link: ws://…:81/`.

Start the dashboard from the project folder with the robot's address (see [README.md](README.md)):

~~~sh
.venv/bin/python server/main.py                    # robot's own Wi-Fi, HTTP link
.venv/bin/python server/main.py --link ws          # robot's own Wi-Fi, WebSocket link
.venv/bin/python server/main.py --robot 10.0.0.7   # hotspot example; use the robot's printed address
~~~

## 7. Restore the camera

1. Connect TTL/UART, stop anything that uses the port, and prepare the terminal.
2. From the project folder, run this. It checks the bootloader fingerprint and uploads only if the file is correct.

   ~~~sh
   echo 'ca35c864d1f7978c2107b9c8cf4edacf49f38f5bcc6067c8097bd459b533a504  CameraTest/bootloader.bin' | shasum -a 256 -c - &&
     "$cli" compile --config-file "$config" --fqbn "$board" --upload --port "$port" CameraTest
   ~~~

3. When the board has reset, run:

   ~~~sh
   python3 CameraTest/live_camera.py --port "$port"
   ~~~

4. Open [the live viewer](http://127.0.0.1:8765/). A moving picture proves the sketch uploaded **and** started.

### Optional: full flash backup before a big change

Before you try another firmware family (MicroPython, ESP-IDF) or a new partition layout, save the whole 16 MB flash. Stop the viewer, prepare the terminal, then:

~~~sh
esptool="$HOME/Library/Arduino15/packages/esp32/tools/esptool_py/5.3.1/esptool"
backup="esp32s3-full-$(date +%Y%m%d-%H%M%S).bin"
"$esptool" --chip esp32s3 --port "$port" --baud 460800 read-flash 0x0 0x1000000 "$backup" &&
  wc -c "$backup" && shasum -a 256 "$backup"
~~~

You should get **16777216 bytes**. Keep the checksum with the file. A backup can contain your Wi-Fi password, so keep it private. For normal sketch changes, [Restore the camera](#7-restore-the-camera) is enough. [Espressif read/write commands](https://docs.espressif.com/projects/esptool/en/latest/esp32s3/esptool/basic-commands.html)

## 8. Camera settings

| Setting | CameraTest (USB) | DriveOverWiFi (robot) | Note |
|---|---|---|---|
| Picture size | `FRAMESIZE_SVGA`, 800 × 600 | `FRAMESIZE_QVGA`, 320 × 240 | VGA (640 × 480) also worked. Bigger pictures take longer to send. |
| JPEG quality | `jpeg_quality = 10` | `jpeg_quality = 12` | Smaller number = better picture and bigger file. |
| Speed | `Serial.begin(4000000)` and Python's `4_000_000` | 5 pictures per second over Wi-Fi | Change both ends of the USB link together. |
| Camera clock | LEDC timer 0, channel 0 | LEDC timer 3, channel 7 | The robot moves the camera clock away from the motor and servo PWM. |
| Viewer speed | `1000 / 15` ms per frame | 200 ms per frame | Our USB test captured about 18.6 fps. |
| Rotation | `rotate(180deg)` in the HTML | `rotate(180deg)` in the page | Use `0deg` if your camera is mounted the other way. |

For a fair comparison, point the camera at a still printed page in even light, change one setting at a time, and compare at full size. On the robot, the camera looks down at the floor from about 12–13 cm. A 4 cm marker should then fill about a quarter of the picture width.

### Camera pins

| Signal | GPIO |
|---|---|
| Clock (XCLK) | 15 at 20 MHz |
| Control SDA / SCL | 4 / 5 |
| Data D0, D1, D2, D3 | 11, 9, 8, 10 |
| Data D4, D5, D6, D7 | 12, 18, 17, 16 |
| VSYNC / HREF / pixel clock | 6 / 7 / 13 |
| Power-down / reset | Not used (`-1`) |

The ribbon already connects these. The table is here so that you never use these pins for other parts.

## 9. Troubleshoot

| Problem | First check |
|---|---|
| `arduino-cli: no such file` | The app must be at `/Applications/Arduino IDE.app`. Fix `cli` in [Prepare the terminal](#3-prepare-the-terminal). |
| Browser cannot connect to the viewer | Start Python and keep the terminal open. Opening the HTML file from Finder does not work. |
| Python says the script is missing | Run `pwd` and `ls` to see where you are. Use the `cd` line from [Run the camera](#1-run-the-camera). |
| Address already in use | The viewer is probably already running. Open it. To find it: `lsof -nP -iTCP:8765 -sTCP:LISTEN`. Check the process with `ps -p PID -o command=`, then stop it with `kill -TERM PID`. |
| USB port busy during upload | Stop Python and close serial monitors. `lsof "$port"` shows who holds the port. |
| No USB port, or several | Compare `ls /dev/cu.*` before and after you plug in TTL/UART. If nothing appears, try another data cable. |
| Upload stuck at "Connecting" | Hold BOOT, tap RST, release BOOT, try again. Tap RST after the upload if the board stays in upload mode. |
| Board keeps printing "XMC flash startup fail" | The sketch folder has no `bootloader.bin`, or the wrong one. Check the fingerprint and follow [Restore the camera](#7-restore-the-camera). |
| "Sketch too big" | Wi-Fi + camera sketches need `board_wifi` (3 MB program space). |
| Viewer says Reconnecting or Camera timed out | Check the TTL/UART cable, that CameraTest is installed, and 4000000 baud on both ends. |
| "Camera offline" / "Camera failed" | Power off, check that the ribbon is straight and latched, then try again. |
| Serial monitor shows nonsense | Robot sketches use 115200. CameraTest uses 4000000 and sends raw JPEG bytes. |
| Robot never joins Wi-Fi | Use the robot's own network (leave `WIFI_NAME` as it is). On a hotspot, use 2.4 GHz and check the name and password. 5 GHz and university login networks do not work. |
| Robot network not in the Wi-Fi list | Check that the monitor printed `Robot Wi-Fi:`. Move closer. If the password is lost, read it again in the serial monitor (press RST). |
| Board resets when the motors start | Test the board on USB with the AA switch off. Check the USB cable and the shared ground. Route motor return current directly to holder negative. See the [power checks](website/index.html#power). |
| A wheel turns the wrong way | Swap that motor's two wires on the L298N output. |
| Motors run at boot or never stop | Disconnect motor power. Check that the L298N enable jumpers are off and both inputs stay low through reset. |
| Robot too slow or stalls | With power off, check that the wheels turn freely. Measure VS as the wheels start. If it falls below 5.8 V with 3.3 V control, stop and check the cells, holder contacts and leads. |
| Power bank switches itself off | Test the USB cable and the bank’s low-current mode with the AA switch off. |
