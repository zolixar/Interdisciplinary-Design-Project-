# WareSync — Warehouse Robot Coordination Test Bench

**Team 48** · Interdisciplinary Design Project (`1400411003`, Section 2, Fall 2026)  
**Team:** Ameur El Heni (SE), Alaallah Bai (CE), Sidrah Süleyman (CE), Nazlican Tarakci (CE)

WareSync is a low-cost hybrid test bench for evaluating warehouse multi-robot coordination on a 5 × 5 grid. It combines:

- **Module A — Fleet Simulation:** Five virtual robots coordinated by prioritised space-time A\* with execution-time cell locks.
- **Module B — Physical 2WD robot.** An ESP32-S3 with an OV3660 floor camera controls two drive motors through an L298N. A phone or Mac browser controls the robot over Wi-Fi. The planned MG90S lift motor was never installed.

*(Per the Week 13 demonstration scope, Module A and Module B run as separate modules on the same server and dashboard; live closed-loop physical–virtual coupling is planned as future work.)*

---

## Quick Start

Requires **Python 3.10+**. The server and simulation use only the Python standard library; OpenCV is only needed for ArUco floor-marker decoding.

### 1. Simulation-only dashboard (no hardware needed)

```sh
python3 server/main.py --robot ""
```

Open **<http://localhost:8000>** on the host computer (or open the printed LAN address from a phone on the same Wi-Fi). Press `Ctrl+C` to stop.

- **Module A:** Pause/Run, New run, toggle **Cell locks** on/off (turn off to observe delay-induced collisions), **Block aisles** (tap any cell), and **New task**.
- **Emergency STOP:** The large red **STOP** button (or `Space` on desktop) cuts robot drive and pauses the simulation.

### 2. Local dashboard test with the simulated robot (`fake_robot.py`)

Terminal 1:
```sh
python3 tools/fake_robot.py
```

Terminal 2:
```sh
python3 server/main.py --robot 127.0.0.1 --robot-http-port 8080 --robot-ws-port 8081
```

*(Note: `tools/fake_robot.py` mirrors the core HTTP/WebSocket command and status protocol using a synthetic PNG frame and omits the `/speed` endpoint.)*

### 3. With the physical ESP32-S3 robot

The robot creates its own WPA2 Wi-Fi access point (`WareSync-Robot-XXXX`, IP `192.168.4.1`) with a board-generated password printed on the USB serial monitor (`115200` baud) at every boot.

1. Keep the AA kill switch **OFF**. Flash [firmware/DriveOverWiFi/DriveOverWiFi.ino](firmware/DriveOverWiFi/DriveOverWiFi.ino) (keeping `bootloader.bin` in the sketch folder for the XMC flash chip; see [ESP32-Guide.md](ESP32-Guide.md)).
2. Read the SSID and password from the serial monitor, then move the ESP32-S3 USB-C cable from the Mac to the 5 V USB power bank.
3. **Direct phone control (no Mac needed):** Join `WareSync-Robot-XXXX` and open `http://192.168.4.1` (includes the live speed slider, duty `60–240`, default `160`).
4. **Mac fleet dashboard mode:** Install OpenCV once (for ArUco markers), join `WareSync-Robot-XXXX`, and start the server:
   ```sh
   python3 -m venv .venv
   .venv/bin/pip install -r server/requirements.txt
   .venv/bin/python server/main.py          # add --link ws for WebSocket (port 81)
   ```

Generate printable 4.0 cm ArUco floor markers (25 markers on 2 A4 sheets at 300 dpi):
```sh
.venv/bin/python tools/make_markers.py
```

---

## Automated Verification Scripts

| Command | Checks | Expected Result |
|---|---|---|
| `python3 tests/test_planner.py` | `R1`, `R10` (T1) | 20/20 finished; **0 collisions** with cell locks on vs. **22 collisions** across 7 runs with locks off |
| `.venv/bin/python tests/test_markers.py --synthetic` | `R2` decoder (T2) | **25/25** synthetic markers decoded within ±0.3 cm and ±1° |
| `python3 tests/latency_test.py --robot 192.168.4.1` | `R3` latency (T4) | ≥95% of 1,000 `S` round trips ≤150 ms *(measured: **995/1,000**, median 23.5 ms, p95 60.4 ms, max 209.1 ms)* |

All scripts and the server write CSV logs to `logs/` (`test_planner.csv`, `latency.csv`, `round_trips.csv`, `collisions.csv`, `stops.csv`, `events.csv`), which is excluded by `.gitignore`.

---

## As-Built Hardware & Safety Notice

- **Logic supply:** 5 V / 10,000 mAh USB power bank to ESP32-S3 UART USB-C (`5.02 V` measured); ESP32 `5V` and `3V3` pins stay unconnected.
- **Actuator supply:** 4 × AA alkaline pack (`6.0 V` nominal, `6.38 V` max) through a reachable `10 A` manual kill switch and `22 AWG` leads to L298N `VS`; shared ground with ESP32-S3.
- **Motor driver.** The L298N uses `GPIO 1, 14` for 1 kHz PWM on `ENA` and `ENB`, with the enable jumpers removed. `IN1–IN4` use `GPIO 21, 47, 41, 42`. The `5V-EN` jumper is fitted so the onboard regulator powers the driver logic. The firmware reserves `GPIO 2` for the lift, but the pin is unconnected.
- **Final bill of materials.** The eight items in the prototype total **1,950.01 TL**. The total excludes the uninstalled MG90S.
- **Electrical safety.** The AA circuit has a manual switch only. The planned 3 A fuse, 10 kΩ enable pull-downs and external HW-102 regulator were omitted. Enable levels during reset were not verified. **Keep actuator power off until overcurrent protection is fitted and cleared by lab staff.**
- **Failsafe stop:** Releasing a drive button, pressing `STOP`, losing Wi-Fi, or missing commands for `0.5 s` disables motor drive (`ENA = ENB = 0`, free-running coast stop; measured ≤`0.83 s` to wheel rest in `T8`).

[The build guide](website/index.html) and [ESP32-Guide.md](ESP32-Guide.md) describe an earlier wiring plan. The final report documents the installed hardware in Appendix C.

### Failed verification tests

| Test | Requirement | Outcome |
|---|---|---|
| **T5 failed** | R4 · Pod lift | The missing lift motor prevented all 20 planned trials. No lift heights were measured. |
| **T9 failed** | R8 · Phone and Mac control | The nine drive, nudge and STOP commands worked in all ten trials, five per device across both interfaces. The two lift commands could not produce the physical motion required for a pass. |
| **T11 failed** | R12 · Lab safety | The AA circuit lacked automatic overcurrent protection. Voltage and speed met their limits, with a maximum reading of 6.38 V and a fastest run averaging 0.190 m/s at duty 240. |

---

## Robot Command Protocol

| Command | Action |
|---|---|
| `F` / `B` | Drive forward / reverse at current PWM duty (`60–240`, default `160`; repeated every 200 ms while held) |
| `L` / `R` | Curve forward left / right (inner wheel at `35%` of outer drive duty) |
| `NF` / `NB` | Timed nudge pulse (`100 ms` at duty `200`, ~1 cm) |
| `NL` / `NR` | Timed pivot pulse (`50 ms` at duty `200`, ~4°) |
| `U` / `D` | Set the software target to up (`65°`) or down (`90°`). The `lift` status reports that target. No motor is connected to move the lift. |
| `S` | Immediate motor-drive cut-off (`ENA = ENB = 0`, coast to rest) |
| `GET /speed?d=N` | Set live drive duty (`60–240`; resets to `160` on reboot) |

---

## Repository Structure

| Path | Contents | Runs on |
|---|---|---|
| `firmware/` | `DriveOverWiFi/` (final sketch, 411 lines) and `RobotBringUp/` (motor test), each with `bootloader.bin` | ESP32-S3 (C++) |
| `server/` | `main.py`, `config.py`, `logs.py`, `ws.py`, `requirements.txt` | Mac (Python) |
| `server/sim/` | `planner.py` (space-time A\*), `locks.py` (cell locks), `fleet.py` (5-robot simulation) | Mac (Python) |
| `server/robot/` | `link.py` (HTTP/WS robot link), `markers.py` (OpenCV ArUco reader) | Mac (Python) |
| `dashboard/` | Responsive web UI (`index.html`, `style.css`, `app.js`, `map.js`) | Browser |
| `tests/` | `test_planner.py`, `test_markers.py`, `latency_test.py` | Mac (Python) |
| `tools/` | `fake_robot.py` (protocol stand-in), `make_markers.py` (ArUco sheet generator) | Mac (Python) |
| `CameraTest/` | USB camera bring-up sketch and viewer (`18.6 fps` at `800 × 600`) | ESP32-S3 + Mac |
| `website/` | Interactive build guide (`index.html`) and project demo (`demo.html`) | Browser |
| `ESP32-Guide.md` | Board bring-up, XMC bootloader fix, pin map, and troubleshooting | Docs |
| `startup-backup/` | Original ESP32-S3 flash startup backup (`original-startup.bin`) | Backup |
