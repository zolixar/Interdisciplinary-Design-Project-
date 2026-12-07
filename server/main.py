"""WareSync - the Mac server. Starts everything.

    python3 server/main.py                    robot on its own Wi-Fi (192.168.4.1): join the Mac to
                                              WareSync-Robot-XXXX first
    python3 server/main.py --link ws          same, over the WebSocket link
    python3 server/main.py --robot ""         simulation only, no robot
    python3 server/main.py --robot 10.0.0.7   robot on another network (phone hotspot)
    .venv/bin/python server/main.py           any of these with the floor markers (OpenCV)

Then open http://localhost:8000 on this Mac, or the address it prints on a
phone on the same Wi-Fi.

What it does
  - serves the dashboard/ page and keeps one WebSocket open to each page
  - module A: runs the 5-robot simulation clock (sim/fleet.py)
  - module B: sends button presses to the real robot (robot/link.py) and reads
    the floor marker under it (robot/markers.py)
  - one STOP stops the real robot and pauses the simulation
  - writes the evidence logs in logs/ (logs.py)

Standard library only. OpenCV is needed only for the floor markers.
"""
import argparse
import asyncio
import json
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config  # noqa: E402
import logs  # noqa: E402
import ws  # noqa: E402
from robot import markers  # noqa: E402
from robot.link import RobotLink  # noqa: E402
from sim.fleet import Fleet  # noqa: E402

STATIC = {"/": "index.html", "/index.html": "index.html", "/style.css": "style.css",
          "/app.js": "app.js", "/map.js": "map.js"}
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".js": "text/javascript; charset=utf-8"}


class Server:
    def __init__(self, robot_host, link_mode, seed):
        self.seed = seed
        self.running = True
        self.clients = set()
        self.dirty = asyncio.Event()
        self.sim_lock = asyncio.Lock()
        self.fleet = Fleet(config.GRID, config.SIM_ROBOTS, seed=seed, late=config.SIM_LATE,
                           limit=config.SIM_PLAN_LIMIT, tries=config.SIM_ORDER_TRIES,
                           on_collision=lambda *a: logs.write("collisions", *a),
                           on_event=lambda what, why: logs.write("events", what, why))
        self.snap = self.fleet.snapshot()
        self.link = RobotLink(robot_host, link_mode, on_change=self.dirty.set) if robot_host else None
        self.tracker = markers.MarkerTracker()
        self.last_drive = {}                  # page -> time of its last drive command

    # ---------- module A ----------
    async def sim(self, fn, *args):
        """Run one fleet call in a worker thread, so a slow replan never delays a STOP."""
        async with self.sim_lock:
            result = await asyncio.to_thread(fn, *args)
            self.snap = await asyncio.to_thread(self.fleet.snapshot)
        self.dirty.set()
        return result

    async def sim_clock(self):
        while True:
            await asyncio.sleep(config.SIM_TICK_S)
            if self.running:
                await self.sim(self.fleet.step)

    # ---------- module B ----------
    async def marker_loop(self):
        seen = 0.0
        while True:
            await asyncio.sleep(1 / config.CAMERA_FPS)
            if not self.link or not markers.AVAILABLE or self.link.frame_time == seen:
                continue
            seen = self.link.frame_time
            read = await asyncio.to_thread(markers.decode_jpeg, self.link.frame)
            if self.tracker.feed(read):
                logs.event("real robot cell", f"marker {read['id']} confirmed")
            self.dirty.set()

    def robot_state(self):
        if not self.link:
            return {"configured": False}
        s = dict(self.link.state, configured=True)
        s["camera"] = self.link.frame is not None and time.time() - self.link.frame_time < 3
        return s

    # ---------- page messages ----------
    def message(self):
        return json.dumps({"t": "state", "running": self.running, "sim": self.snap,
                           "robot": self.robot_state(), "markers": self.tracker.snapshot(),
                           "pages": len(self.clients), "tick_s": config.SIM_TICK_S,
                           "repeat_ms": config.REPEAT_MS})

    async def broadcaster(self):
        while True:
            await self.dirty.wait()
            self.dirty.clear()
            text = self.message()
            for c in list(self.clients):
                try:
                    await c.send(text)
                except ws.Closed:
                    self.clients.discard(c)
            await asyncio.sleep(0.1)              # at most 10 updates a second

    async def handle_page(self, sock):
        self.clients.add(sock)
        logs.event("page connected", f"{len(self.clients)} open")
        await sock.send(self.message())
        try:
            while True:
                text = await sock.recv()
                if text is None:
                    break
                try:
                    msg = json.loads(text)
                except ValueError:
                    continue
                await self.on_message(sock, msg)
        finally:
            self.clients.discard(sock)
            logs.event("page closed", f"{len(self.clients)} open")
            # a page that was driving went away: stop at once, do not wait for the 0.5 s timeout
            if self.link and time.monotonic() - self.last_drive.pop(sock, 0) < 1.0:
                self.link.send("S", "page closed")

    async def on_message(self, sock, msg):
        t = msg.get("t")
        if t == "stop":                                      # the big red STOP
            if self.link:
                self.link.send("S", "STOP button")
            self.running = False
            logs.event("STOP", "robot stopped, simulation paused")
        elif t == "drive" and self.link:                     # F B L R repeated, or S on release
            c = msg.get("c")
            if c == "S":
                self.link.send("S", "button released")
                self.last_drive.pop(sock, None)
            elif self.link.send(c):
                self.last_drive[sock] = time.monotonic()
        elif t == "cmd" and self.link:                       # nudges and lift
            if msg.get("c") in {"NF", "NB", "NL", "NR", "U", "D"}:
                self.link.send(msg["c"])
        elif t == "sim":
            a = msg.get("a")
            if a == "run":
                self.running = True
            elif a == "pause":
                self.running = False
            elif a == "reset":
                self.seed += 1
                await self.sim(self.fleet.reset, self.seed)
            logs.event("simulation", a)
        elif t == "locks":
            await self.sim(self.fleet.set_locks, bool(msg.get("on")))
        elif t == "block":
            await self.sim(self.fleet.toggle_block, tuple(msg.get("cell", (-1, -1))))
        elif t == "task":
            r = int(msg.get("r", 0)) - 1
            if 0 <= r < config.SIM_ROBOTS:
                await self.sim(self.fleet.new_task, r)
        elif t == "arrived":
            cell = msg.get("cell")
            if self.tracker.arrived(cell):
                logs.event("real robot cell", f"Arrived: {self.tracker.cell}")
        self.dirty.set()

    # ---------- HTTP ----------
    async def handle_http(self, reader, writer):
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
        except (asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError):
            writer.close()
            return
        lines = head.decode(errors="replace").split("\r\n")
        parts = lines[0].split(" ")
        if len(parts) < 2 or parts[0] != "GET":
            return await self.reply(writer, 405, b"GET only", "text/plain")
        path = parts[1].split("?")[0]
        headers = {l.split(":", 1)[0].strip().lower(): l.split(":", 1)[1].strip() for l in lines[1:] if ":" in l}
        if path == "/ws" and headers.get("upgrade", "").lower() == "websocket":
            sock = await ws.server_handshake(reader, writer, headers)
            await self.handle_page(sock)
            await sock.close()
            return
        if path in STATIC:
            f = config.DASHBOARD_DIR / STATIC[path]
            return await self.reply(writer, 200, f.read_bytes(), TYPES[f.suffix])
        if path == "/camera.jpg":
            if self.link and self.link.frame:
                return await self.reply(writer, 200, self.link.frame, "image/jpeg")
            return await self.reply(writer, 503, b"no camera picture yet", "text/plain")
        if path == "/state":
            return await self.reply(writer, 200, self.message().encode(), "application/json")
        await self.reply(writer, 404, b"not found", "text/plain")

    @staticmethod
    async def reply(writer, status, body, ctype):
        text = {200: "OK", 404: "Not Found", 405: "Method Not Allowed", 503: "Service Unavailable"}[status]
        writer.write((f"HTTP/1.1 {status} {text}\r\nContent-Type: {ctype}\r\nContent-Length: {len(body)}\r\n"
                      "Cache-Control: no-store\r\nConnection: close\r\n\r\n").encode() + body)
        try:
            await writer.drain()
        except ConnectionError:
            pass
        writer.close()

    async def run(self, port):
        srv = await asyncio.start_server(self.handle_http, config.HOST, port)
        print(f"WareSync server on http://localhost:{port}")
        lan = lan_address()
        if lan:
            print(f"On a phone on the same Wi-Fi: http://{lan}:{port}")
        print("Robot:", f"{self.link.host} over {self.link.mode}" if self.link else "none (simulation only)")
        print("Floor markers:", "on" if markers.AVAILABLE else "off (start with .venv/bin/python, see server/requirements.txt)")
        print("Logs in", config.LOG_DIR, "- press Ctrl+C to stop.")
        logs.event("server started", f"port {port}, robot {self.link.host if self.link else 'none'}")
        tasks = [self.sim_clock(), self.broadcaster(), self.marker_loop()]
        if self.link:
            tasks.append(self.link.run())
        async with srv:
            await asyncio.gather(srv.serve_forever(), *tasks)


def lan_address():
    """This Mac's address on the local network (no data leaves the Mac)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return ""
    finally:
        s.close()


def main():
    sys.stdout.reconfigure(line_buffering=True)   # show each line at once
    ap = argparse.ArgumentParser(description="WareSync Mac server")
    ap.add_argument("--robot", default=config.ROBOT_HOST, help="robot address, e.g. 192.168.4.1 (the robot's own Wi-Fi)")
    ap.add_argument("--link", choices=["http", "ws"], default=config.ROBOT_LINK, help="how to reach the robot")
    ap.add_argument("--port", type=int, default=config.PORT)
    ap.add_argument("--seed", type=int, default=config.SIM_SEED, help="first simulation tasks")
    ap.add_argument("--robot-http-port", type=int, default=config.ROBOT_HTTP_PORT, help="for tools/fake_robot.py")
    ap.add_argument("--robot-ws-port", type=int, default=config.ROBOT_WS_PORT, help="for tools/fake_robot.py")
    args = ap.parse_args()
    config.ROBOT_HTTP_PORT, config.ROBOT_WS_PORT = args.robot_http_port, args.robot_ws_port
    try:
        asyncio.run(Server(args.robot, args.link, args.seed).run(args.port))
    except KeyboardInterrupt:
        print("\nServer stopped.")
    finally:
        logs.close()


if __name__ == "__main__":
    main()
