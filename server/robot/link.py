"""WareSync - the command link to the real robot (module B, R3, R7, R8).

Sends the robot letters with a command id and times each round trip:
    F B L R        drive while held (the page repeats them every 200 ms)
    NF NB NL NR    nudge 1 cm or about 4 degrees
    U D            lift up, lift down
    S              STOP
Two ways to reach the robot (config.ROBOT_LINK):
    "http"  GET http://robot/cmd?c=F&id=12    works with every DriveOverWiFi version
    "ws"    WebSocket ws://robot:81/  text "F 12"  lower delay, needs the new firmware
The robot replies {"state": "...", "last": 12, "lift": "down"}.

Safety: the page repeats a held button, this file only forwards it. If the
page stops sending (closed tab, lost Wi-Fi), nothing reaches the robot and
it stops by itself after 0.5 s. A STOP jumps the queue and throws away any
drive command still waiting.
"""
import asyncio
import http.client
import json
import time

import config
import logs
import ws

DRIVE = {"F", "B", "L", "R"}
ALL = DRIVE | {"NF", "NB", "NL", "NR", "U", "D", "S"}


class RobotLink:
    def __init__(self, host, mode="http", on_change=None):
        self.host, self.mode = host, mode
        self.on_change = on_change or (lambda: None)
        self.next_id = 1
        self.queue = []                       # commands waiting to go, oldest first
        self.wake = asyncio.Event()
        self.state = {"online": False, "state": "unknown", "lift": "unknown", "last": None,
                      "rtt_ms": None, "link": mode, "host": host, "error": ""}
        self._ws = None
        self._ws_waiters = {}
        self._last_sent = 0.0
        self.frame = None                     # newest JPEG bytes from the floor camera
        self.frame_time = 0.0

    # ---------- public ----------
    def send(self, c, source="page"):
        """Queue one command. Returns at once; the worker sends it."""
        if c not in ALL:
            return False
        if c == "S":
            self.queue = [("S", source)]      # STOP first, drop everything else
        elif c in DRIVE:
            self.queue = [q for q in self.queue if q[0] not in DRIVE]   # newest drive wins
            self.queue.append((c, source))
        else:
            self.queue.append((c, source))
        self.wake.set()
        return True

    async def run(self):
        """Run forever: send queued commands, ask for status, fetch camera frames."""
        await asyncio.gather(self._worker(), self._camera())

    async def round_trip(self, c):
        """Send one command now and wait for the reply. Returns (rtt_ms, reply or None)."""
        cid = self.next_id
        self.next_id += 1
        t0 = time.perf_counter()
        try:
            if self.mode == "ws":
                reply = await self._ws_send(c, cid)
            else:
                reply = await asyncio.to_thread(self._http_get, f"/cmd?c={c}&id={cid}")
            rtt = (time.perf_counter() - t0) * 1000
            ok = reply is not None and reply.get("last") == cid
        except Exception as e:
            rtt, reply, ok = (time.perf_counter() - t0) * 1000, None, False
            self.state["error"] = str(e) or type(e).__name__
        logs.write("round_trips", self.mode, cid, c, round(rtt, 1), ok, (reply or {}).get("state", ""))
        self._update(reply, rtt if ok else None)
        return (rtt if ok else None), reply

    # ---------- inside ----------
    async def _worker(self):
        while True:
            try:
                await asyncio.wait_for(self.wake.wait(), config.STATUS_EVERY_S)
            except asyncio.TimeoutError:
                pass
            self.wake.clear()
            if not self.queue:
                if time.monotonic() - self._last_sent >= config.STATUS_EVERY_S:
                    await self._status()
                continue
            while self.queue:
                c, source = self.queue.pop(0)
                self._last_sent = time.monotonic()
                rtt, reply = await self.round_trip(c)
                if c == "S":
                    logs.write("stops", source, round(rtt, 1) if rtt else "", rtt is not None,
                               (reply or {}).get("state", ""))

    async def _status(self):
        self._last_sent = time.monotonic()
        try:
            if self.mode == "ws":
                reply = await self._ws_send("?", 0)
            else:
                reply = await asyncio.to_thread(self._http_get, "/status")
        except Exception as e:
            reply = None
            self.state["error"] = str(e) or type(e).__name__
        self._update(reply, None)

    def _update(self, reply, rtt):
        before = (self.state["online"], self.state["state"], self.state["lift"])
        if reply is None:
            self.state["online"] = False
        else:
            self.state.update(online=True, state=reply.get("state", "?"), lift=reply.get("lift", "?"),
                              last=reply.get("last"), error="")
            if rtt is not None:
                self.state["rtt_ms"] = round(rtt, 1)
        after = (self.state["online"], self.state["state"], self.state["lift"])
        if before[0] != after[0]:
            logs.event("robot online" if after[0] else "robot offline", self.host)
        self.on_change()

    def _http_get(self, path, binary=False):
        conn = http.client.HTTPConnection(self.host, config.ROBOT_HTTP_PORT, timeout=config.SEND_TIMEOUT_S)
        try:
            conn.request("GET", path)
            r = conn.getresponse()
            body = r.read()
            if r.status != 200:
                raise ConnectionError(f"robot answered {r.status}")
            return body if binary else json.loads(body)
        finally:
            conn.close()

    async def _ws_send(self, c, cid):
        if self._ws is None or not self._ws.open:
            self._ws = await ws.connect(self.host, config.ROBOT_WS_PORT, "/", timeout=config.SEND_TIMEOUT_S)
            asyncio.create_task(self._ws_reader(self._ws))
        fut = asyncio.get_running_loop().create_future()
        self._ws_waiters[cid] = fut
        try:
            await self._ws.send(f"{c} {cid}")
            return await asyncio.wait_for(fut, config.SEND_TIMEOUT_S)
        finally:
            self._ws_waiters.pop(cid, None)

    async def _ws_reader(self, sock):
        while True:
            text = await sock.recv()
            if text is None:
                break
            try:
                reply = json.loads(text)
            except ValueError:
                continue
            key = 0 if reply.get("status") else reply.get("last")
            fut = self._ws_waiters.get(key)
            if fut and not fut.done():
                fut.set_result(reply)
        for fut in self._ws_waiters.values():
            if not fut.done():
                fut.set_exception(ConnectionError("WebSocket closed"))

    async def _camera(self):
        gap = 1 / config.CAMERA_FPS
        while True:
            t0 = time.monotonic()
            if self.state["online"]:
                try:
                    self.frame = await asyncio.to_thread(self._http_get, f"/frame.jpg?t={int(t0 * 1000)}", True)
                    self.frame_time = time.time()
                except Exception:
                    pass
            await asyncio.sleep(max(0.05, gap - (time.monotonic() - t0)) if self.state["online"] else 1.0)
