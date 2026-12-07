"""WareSync - a pretend robot on this Mac, for testing without the real one.

It answers exactly like firmware/DriveOverWiFi:
    GET /cmd?c=F&id=12   GET /status   GET /frame.jpg   WebSocket on the next port
with the same 0.5 s safety stop, and it prints every command it gets.

    python3 tools/fake_robot.py                 HTTP on 8080, WebSocket on 8081
    python3 server/main.py --robot 127.0.0.1 --robot-http-port 8080 --robot-ws-port 8081
    (add --link ws to the server to test the WebSocket link)

--delay-ms adds a pretend Wi-Fi delay to every reply.
The camera picture is a moving test pattern (PNG; browsers and OpenCV read it).
--picture serves one image file instead, e.g. a marker, to test the marker reader:
    python3 tools/fake_robot.py --picture markers/marker_07.png
"""
import argparse
import asyncio
import json
import struct
import sys
import time
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import ws  # noqa: E402

TIMEOUT_S = 0.5
DRIVE = {"F": "forward", "B": "back", "L": "left", "R": "right"}


class Robot:
    def __init__(self, delay_ms):
        self.delay = delay_ms / 1000
        self.state, self.lift, self.last = "stopped", "down", -1
        self.last_cmd = 0.0
        self.driving = False
        self.nudge_end = 0.0

    def command(self, c, cid):
        self.last, self.last_cmd = cid, time.monotonic()
        if c == "S":
            self.stop("stopped")
        elif c in DRIVE:
            self.state, self.driving = DRIVE[c], True
        elif c in {"NF", "NB", "NL", "NR"}:
            self.state, self.driving = "nudge", True
            self.nudge_end = time.monotonic() + (0.1 if c in {"NF", "NB"} else 0.05)
        elif c in {"U", "D"}:
            self.lift = "up" if c == "U" else "down"
        elif c != "?":
            return False
        if c != "?":
            print(f"{time.strftime('%H:%M:%S')}  #{cid:<5} {c:<3} -> {self.state}, lift {self.lift}")
        return True

    def stop(self, why):
        if self.driving or why == "stopped":
            self.state = why
        self.driving = False
        self.nudge_end = 0.0

    def status(self, extra=None):
        d = {"state": self.state, "last": self.last, "lift": self.lift}
        d.update(extra or {})
        return json.dumps(d)

    async def watchdog(self):
        while True:
            await asyncio.sleep(0.02)
            now = time.monotonic()
            if self.nudge_end and now >= self.nudge_end:
                self.stop("stopped")
            elif self.driving and not self.nudge_end and now - self.last_cmd > TIMEOUT_S:
                self.stop("timeout stop")
                print(f"{time.strftime('%H:%M:%S')}  no command for 0.5 s -> timeout stop")


def png(w, h, shift):
    """A grey test pattern with a moving bar, as PNG bytes (standard library only)."""
    rows = bytearray()
    for y in range(h):
        rows.append(0)
        for x in range(w):
            v = 200 if ((x // 40 + y // 40) % 2) else 120
            if (x + shift) % w < 12:
                v = 30
            rows.append(v)
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 6)) + chunk(b"IEND", b""))


async def main():
    sys.stdout.reconfigure(line_buffering=True)   # show each line at once
    ap = argparse.ArgumentParser(description="Pretend WareSync robot")
    ap.add_argument("--http-port", type=int, default=8080)
    ap.add_argument("--ws-port", type=int, default=None, help="default: HTTP port + 1")
    ap.add_argument("--delay-ms", type=float, default=0, help="pretend Wi-Fi delay per reply")
    ap.add_argument("--picture", help="serve this image file as the camera picture (e.g. a marker)")
    a = ap.parse_args()
    robot = Robot(a.delay_ms)
    frames = [Path(a.picture).read_bytes()] if a.picture else [png(320, 240, s) for s in range(0, 320, 16)]

    async def http(reader, writer):
        try:
            head = (await reader.readuntil(b"\r\n\r\n")).decode()
        except (asyncio.IncompleteReadError, ConnectionError):
            writer.close()
            return
        target = head.split(" ")[1] if " " in head else "/"
        path, _, query = target.partition("?")
        q = dict(p.split("=", 1) for p in query.split("&") if "=" in p)
        await asyncio.sleep(robot.delay)
        status, ctype, body = 200, "application/json", b""
        if path == "/cmd":
            if robot.command(q.get("c", ""), int(q.get("id", "0") or 0)):
                body = robot.status().encode()
            else:
                status, ctype, body = 400, "text/plain", b"unknown command"
        elif path == "/status":
            body = robot.status().encode()
        elif path == "/frame.jpg":
            ctype, body = "image/png", frames[int(time.time() * 5) % len(frames)]
        else:
            status, ctype, body = 404, "text/plain", b"not found"
        writer.write(f"HTTP/1.1 {status} X\r\nContent-Type: {ctype}\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode() + body)
        await writer.drain()
        writer.close()

    async def websocket(reader, writer):
        try:
            head = (await reader.readuntil(b"\r\n\r\n")).decode()
        except (asyncio.IncompleteReadError, ConnectionError):
            writer.close()
            return
        headers = {l.split(":", 1)[0].strip().lower(): l.split(":", 1)[1].strip() for l in head.split("\r\n")[1:] if ":" in l}
        sock = await ws.server_handshake(reader, writer, headers)
        print("WebSocket link open")
        while True:
            text = await sock.recv()
            if text is None:
                break
            c, _, cid = text.partition(" ")
            await asyncio.sleep(robot.delay)
            if c == "?":
                await sock.send(robot.status({"status": True}))
            elif robot.command(c, int(cid or 0)):
                await sock.send(robot.status())
        robot.stop("link lost")
        print("WebSocket link closed -> wheels stop")

    ws_port = a.ws_port or a.http_port + 1
    s1 = await asyncio.start_server(http, "127.0.0.1", a.http_port)
    s2 = await asyncio.start_server(websocket, "127.0.0.1", ws_port)
    print(f"Fake robot: HTTP on 127.0.0.1:{a.http_port}, WebSocket on {ws_port}, delay {a.delay_ms:g} ms. Ctrl+C stops it.")
    async with s1, s2:
        await asyncio.gather(s1.serve_forever(), s2.serve_forever(), robot.watchdog())


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nFake robot stopped.")
