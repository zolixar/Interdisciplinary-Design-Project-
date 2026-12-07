"""WareSync - a small WebSocket (RFC 6455) for the server, standard library only.

Used two ways:
  - main.py accepts the page's WebSocket (browser -> Mac), and
  - robot/link.py opens a WebSocket to the robot (Mac -> ESP32, port 81).
Text messages only. Ping is answered, fragments are joined.
"""
import asyncio
import base64
import hashlib
import os
import struct

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def accept_key(key):
    return base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()


class Closed(Exception):
    pass


class WebSocket:
    def __init__(self, reader, writer, client):
        self.reader, self.writer = reader, writer
        self.client = client          # a client must mask what it sends
        self.open = True
        self._send_lock = asyncio.Lock()

    async def _frame(self, opcode, data):
        head = bytes([0x80 | opcode])
        mask_bit = 0x80 if self.client else 0
        n = len(data)
        if n < 126:
            head += bytes([mask_bit | n])
        elif n < 65536:
            head += bytes([mask_bit | 126]) + struct.pack(">H", n)
        else:
            head += bytes([mask_bit | 127]) + struct.pack(">Q", n)
        if self.client:
            mask = os.urandom(4)
            data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            head += mask
        async with self._send_lock:
            self.writer.write(head + data)
            await self.writer.drain()

    async def send(self, text):
        if not self.open:
            raise Closed()
        try:
            await self._frame(0x1, text.encode())
        except (ConnectionError, RuntimeError) as e:
            self.open = False
            raise Closed() from e

    async def recv(self):
        """Next text message, or None when the other side closed."""
        parts = []
        try:
            while True:
                b1, b2 = await self.reader.readexactly(2)
                fin, opcode = b1 & 0x80, b1 & 0x0F
                n = b2 & 0x7F
                if n == 126:
                    n = struct.unpack(">H", await self.reader.readexactly(2))[0]
                elif n == 127:
                    n = struct.unpack(">Q", await self.reader.readexactly(8))[0]
                mask = await self.reader.readexactly(4) if b2 & 0x80 else None
                data = await self.reader.readexactly(n)
                if mask:
                    data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
                if opcode == 0x8:                      # close
                    await self.close()
                    return None
                if opcode == 0x9:                      # ping -> pong
                    await self._frame(0xA, data)
                    continue
                if opcode == 0xA:                      # pong
                    continue
                parts.append(data)
                if fin:
                    return b"".join(parts).decode(errors="replace")
        except (asyncio.IncompleteReadError, ConnectionError, ValueError):
            self.open = False
            return None

    async def close(self):
        if self.open:
            self.open = False
            try:
                await self._frame(0x8, b"")
            except Exception:
                pass
        try:
            self.writer.close()
        except Exception:
            pass


async def server_handshake(reader, writer, headers):
    """Answer a browser's upgrade request. headers: dict with lower-case names."""
    key = headers.get("sec-websocket-key", "")
    writer.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                  f"Sec-WebSocket-Accept: {accept_key(key)}\r\n\r\n").encode())
    await writer.drain()
    return WebSocket(reader, writer, client=False)


async def connect(host, port, path="/", timeout=2.0):
    """Open a WebSocket to ws://host:port/path."""
    reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
    key = base64.b64encode(os.urandom(16)).decode()
    writer.write((f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                  f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
    await writer.drain()
    head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout)
    lines = head.decode(errors="replace").split("\r\n")
    if " 101 " not in lines[0] + " ":
        writer.close()
        raise ConnectionError(f"robot refused the WebSocket: {lines[0]}")
    fields = {l.split(":", 1)[0].strip().lower(): l.split(":", 1)[1].strip() for l in lines[1:] if ":" in l}
    if fields.get("sec-websocket-accept") != accept_key(key):
        writer.close()
        raise ConnectionError("robot sent a wrong WebSocket accept key")
    ws = WebSocket(reader, writer, client=True)
    return ws
