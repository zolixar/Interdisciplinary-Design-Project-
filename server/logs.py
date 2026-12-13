"""WareSync - timestamped CSV logs in logs/ (evidence for the test log, step 13).

    collisions.csv   R1  every collision in the simulation (should stay empty with locks on)
    round_trips.csv  R3  every command sent to the robot and its round trip in ms
    stops.csv        R7  every STOP: why, round trip and the robot's reply
    events.csv           blocked aisles, task changes, replans, robot online/offline

Do not commit logs/. Copy the rows you need into the report.
"""
import csv
import time
from datetime import datetime

import config

_files = {}

HEADERS = {
    "collisions": ["time", "tick", "robot_a", "robot_b", "cell", "kind", "locks_on"],
    "round_trips": ["time", "link", "id", "command", "rtt_ms", "ok", "robot_state"],
    "stops": ["time", "source", "rtt_ms", "ok", "robot_state"],
    "events": ["time", "what", "detail"],
}


def _writer(name, header):
    if name not in _files:
        config.LOG_DIR.mkdir(exist_ok=True)
        path = config.LOG_DIR / f"{name}.csv"
        new = not path.exists() or path.stat().st_size == 0
        f = open(path, "a", newline="")
        w = csv.writer(f)
        if new:
            w.writerow(header)
            f.flush()
        _files[name] = (f, w)
    return _files[name]


def write(name, *values, header=None):
    """Add one row to logs/<name>.csv. The time column is added for you."""
    cols = header or HEADERS.get(name) or ["time"] + [f"v{i}" for i in range(len(values))]
    if cols and cols[0] != "time":
        cols = ["time", *cols]
    f, w = _writer(name, cols)
    w.writerow([datetime.now().isoformat(timespec="milliseconds"), *values])
    f.flush()


def event(what, detail=""):
    write("events", what, detail)
    print(time.strftime("%H:%M:%S"), what, detail)


def close():
    for f, _ in _files.values():
        f.close()
    _files.clear()
