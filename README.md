# WareSync

Team 48, Interdisciplinary Design Project. The robot drives and lifts a 150 g pod under phone or Mac control. A 2D simulation shows five virtual robots sharing a 5 × 5 grid. The Mac server shows both on one page.

The USB power bank powers only the ESP32-S3 camera board. Four alkaline AAs in the 2WD kit holder supply the drive motors through the L298N. A 3 A inline fuse at holder positive and the onboard kill switch feed both the L298N motor supply and a regulated 5 V branch for the lift servo and driver logic.

- **Build guide:** [website/index.html](website/index.html). Open it from Finder; it needs no server. Step 4 shows the whole circuit. Step 12 has the map of every folder and file.
- **Board guide:** [ESP32-Guide.md](ESP32-Guide.md) covers the camera, uploads, pins and troubleshooting.
- **Project demo:** [website/demo.html](website/demo.html)

## Start the dashboard (simulation only)

You need Python 3.10 or newer and nothing else.

```sh
cd "$HOME/Github Projects/Interdisciplinary Design Project "
```

```sh
python3 server/main.py --robot ""
```

The empty `--robot ""` means there is no robot.

- **On this Mac:** open <http://localhost:8000>.
- **On a phone:** join the same Wi-Fi as the Mac and open the address the server prints, for example `http://192.168.4.2:8000`.
- **To stop the server:** press **Ctrl+C**.

The page has two parts:

- **A · Fleet simulation**: 5 virtual robots with tasks.
  - **Pause / Run** stops and restarts the robots.
  - **New run** starts again with new tasks.
  - **Cell locks** turns the locks on or off (off shows the collisions).
  - **Block aisles**: turn it on, then tap a cell to block or open it.
  - **New task** gives one robot a new task.
- **B · Real robot**: the floor camera, robot state, lift, cell, marker read and round trip.
  - Hold **Forward / Left / Right / Back** to drive.
  - **Nudge** moves 1 cm or about 4°.
  - **Lift up / Lift down** moves the lift.
  - **Arrived** sets the robot's cell.
- **STOP** (red, the biggest button) stops the robot and pauses the simulation. On a Mac, the arrow keys drive and the space bar is STOP.

## With the real robot

The robot makes its own Wi-Fi network. The Mac has no internet while it is on that network. University Wi-Fi requires a personal login and blocks devices from reaching each other.

1. Leave the onboard kill switch off. Use the Mac's USB cable to upload [firmware/DriveOverWiFi](firmware/DriveOverWiFi/DriveOverWiFi.ino) as it is (ESP32 guide, section 6).
2. In the serial monitor, read the network name (`WareSync-Robot-XXXX`) and its password. The board made the password on its first start. It keeps it through restarts and uploads, and prints it at every start.
3. Close the serial monitor and move the ESP32’s USB cable from the Mac to the power bank. Rejoin the robot’s Wi-Fi when it reappears. Check the camera with the AA switch off. Raise the wheels before switching on the motor and lift circuit for its first test. See the [wiring and voltage checks](website/index.html#power).
4. Start the server:

   ```sh
   .venv/bin/python server/main.py
   ```

   The robot is always at `192.168.4.1`, which is the server's default. Add `--link ws` to use the WebSocket link on port 81, which has a lower delay. Without it, the server uses HTTP `/cmd`.
5. Join the phone to the same network and open the address the server prints, for example `http://192.168.4.2:8000`.

To use a phone hotspot instead, put its name and password in `WIFI_NAME` and `WIFI_PASSWORD` in the sketch. Never commit the file with a real password in it. Then start the server with `--robot <the address the robot prints>`.

The robot stops by itself when it gets no command for 0.5 s. That covers a closed page, lost Wi-Fi or a crashed server.

## Without the robot: the fake robot

`tools/fake_robot.py` answers exactly like the firmware, so you can test the page and the link at home:

```sh
python3 tools/fake_robot.py
```

In a second terminal:

```sh
python3 server/main.py --robot 127.0.0.1 --robot-http-port 8080 --robot-ws-port 8081
```

## Floor markers (OpenCV)

The server runs without OpenCV. Only reading the floor markers needs it. Homebrew's Python refuses global installs, so OpenCV goes into a virtual environment, `.venv`, in the project folder. Set it up once:

```sh
python3 -m venv .venv
```

```sh
.venv/bin/pip install -r server/requirements.txt
```

Then use `.venv/bin/python` in place of `python3` whenever you need the markers:

```sh
.venv/bin/python tools/make_markers.py
```

```sh
.venv/bin/python server/main.py
```

`make_markers.py` writes 25 markers and 2 A4 sheets into `markers/`, with 300 dpi stored in each file. Print them at 100%. Each black square must measure 4.0 cm. Tape marker N in cell N; the IDs go row by row.

## Tests (evidence for the test log, step 13)

| Script | Requirement | Pass |
|---|---|---|
| `python3 tests/test_planner.py` | R1, R10 | 0 collisions and 20/20 runs finished |
| `python3 tests/latency_test.py --robot <address>` | R3 | 95% of 1,000 round trips ≤ 150 ms |
| `.venv/bin/python tests/test_markers.py` | R2, R3 | all 25 IDs read from photos, misses ≤ 5% (`--synthetic` checks the decoder alone) |

Each script writes timestamped CSV files into `logs/`. The server also writes:

- `collisions.csv` (R1)
- `round_trips.csv` (R3)
- `stops.csv` (R7)
- `events.csv`

Do not commit `logs/`.

## Folders

| Folder | What is in it | Runs on |
|---|---|---|
| `firmware/` | Robot sketches: `RobotBringUp` (first motor test) and `DriveOverWiFi` (final) | ESP32-S3 (C++) |
| `CameraTest/` | Camera bench test over USB | ESP32 + Mac |
| `server/` | `main.py`, `config.py` (every number), `logs.py`, `ws.py` (WebSocket) | Mac (Python) |
| `server/sim/` | Module A: `planner.py` (space-time A*), `locks.py` (cell locks), `fleet.py` (5 robots) | Mac |
| `server/robot/` | Module B: `link.py` (commands), `markers.py` (ArUco cell reader) | Mac |
| `dashboard/` | The web page: `index.html`, `style.css`, `app.js`, `map.js` | Browser |
| `tests/` | The evidence scripts above | Mac |
| `tools/` | `make_markers.py`, `fake_robot.py` | Mac |
| `website/` | Build guide and project demo | Browser |
| `Finished Assignments/` | Assignment 1 and 2 records, including `fleet_simulation.py` | – |

## Robot letters (the same everywhere)

| Letters | Meaning |
|---|---|
| `F B L R` | Forward, back, spin left, spin right. Repeated every 200 ms while held. |
| `NF NB NL NR` | Nudge 1 cm or about 4° |
| `U D` | Lift up, lift down |
| `S` | STOP |

Change a message between two files only after telling both owners. Sidrah keeps the interface list.
