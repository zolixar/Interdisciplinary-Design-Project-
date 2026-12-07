"""WareSync - every number in one place.

Change a value here, not inside the other files. Values that differ per
computer (the robot's address) can also be given on the command line:
    python3 server/main.py --robot 192.168.4.1
"""
from pathlib import Path

# ---- Folders ----
ROOT = Path(__file__).resolve().parent.parent      # the project folder
DASHBOARD_DIR = ROOT / "dashboard"
LOG_DIR = ROOT / "logs"

# ---- Web server on the Mac ----
HOST = "0.0.0.0"        # 0.0.0.0 = phones on the same Wi-Fi can open the page
PORT = 8000             # open http://<this Mac's address>:8000

# ---- Grid (build guide step 9) ----
GRID = 5                # 5 x 5 cells
CELL_CM = 30            # one cell is 30 cm
# Marker IDs go row by row: id = row * GRID + column, so cell (x, y) has id y * 5 + x.

# ---- Module A: 2D fleet simulation (R1, R5, R10) ----
SIM_ROBOTS = 5
SIM_TICK_S = 0.6        # one move of a virtual robot takes this long on the page
SIM_LATE = 0.3          # chance that a move of virtual robot 1 is late (like Wi-Fi lag)
SIM_PLAN_LIMIT = 60     # longest plan, in steps
SIM_ORDER_TRIES = 120   # robot orders the planner tries before it gives up
SIM_SEED = 7            # same seed = same first tasks, for repeatable demos

# ---- Module B: the real robot (R2, R3, R7, R8) ----
ROBOT_HOST = "192.168.4.1"  # the robot's own Wi-Fi (WareSync-Robot-XXXX). "" = simulation only, no robot.
ROBOT_LINK = "http"     # "http" (GET /cmd, works with today's firmware) or "ws" (WebSocket, port 81)
ROBOT_HTTP_PORT = 80
ROBOT_WS_PORT = 81
REPEAT_MS = 200         # the page repeats a held drive button this often
ROBOT_TIMEOUT_MS = 500  # the robot stops by itself when no command arrives for this long
SEND_TIMEOUT_S = 1.0    # give up on one command after this long
STATUS_EVERY_S = 1.0    # ask the robot for its state this often when no button is pressed
CAMERA_FPS = 5          # frames fetched from /frame.jpg per second

# ---- Floor markers (R2) ----
MARKER_DICT = "DICT_4X4_50"
MARKER_CM = 4.0         # printed marker width
MARKER_CONFIRM = 3      # same ID in this many frames in a row = confirmed cell
CAMERA_ROTATE_180 = True    # the camera is mounted upside down (the viewer turns it 180 degrees)
CAMERA_OFFSET_CM = (0.0, 0.0)  # camera centre minus axle centre (right, forward), if not over the axle
CENTRE_TOL_CM = 2.5     # R2: stopped centred within +-2.5 cm
CENTRE_TOL_DEG = 5.0    # R2: and +-5 degrees

# ---- Pass marks for the test scripts ----
LATENCY_P95_MS = 150    # R3
