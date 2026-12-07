"""Run with python3 live_camera.py from Antigravity on macOS."""
import argparse
import contextlib
import errno
import fcntl
import glob
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
import select
import struct
import termios
import threading
import time
import tty
from urllib.parse import urlsplit

HEADER = re.compile(rb"FRAME (\d+) (\d+) (\d+) PID ([0-9a-fA-F]+)\r?\n")
PAGE = Path(__file__).with_name("live_camera.html").read_bytes()


class Camera:
    def __init__(self, port):
        self.port = port
        self.fd = None
        self.lock = threading.Lock()

    def connect(self):
        ports = [self.port] if self.port else sorted(
            glob.glob("/dev/cu.usbmodem*") + glob.glob("/dev/cu.usbserial*")
            + glob.glob("/dev/cu.wchusbserial*"))
        if not ports:
            raise OSError("Connect the camera to the TTL/UART USB socket.")
        if len(ports) > 1:
            raise OSError("Multiple USB ports found. Restart with --port DEVICE.")
        self.fd = os.open(ports[0], os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        fcntl.ioctl(self.fd, termios.TIOCEXCL)
        tty.setraw(self.fd)
        settings = termios.tcgetattr(self.fd)
        settings[4] = settings[5] = termios.B115200
        termios.tcsetattr(self.fd, termios.TCSANOW, settings)
        # macOS IOSSIOSPEED accepts baud rates beyond the termios constants.
        fcntl.ioctl(self.fd, 0x80045402, struct.pack("I", 4_000_000))
        time.sleep(1.5)
        termios.tcflush(self.fd, termios.TCIFLUSH)

    def close(self):
        if self.fd is not None:
            with contextlib.suppress(OSError):
                os.close(self.fd)
            self.fd = None

    def frame(self):
        with self.lock:
            try:
                if self.fd is None:
                    self.connect()
                os.write(self.fd, b"j")
                deadline = time.monotonic() + 5
                data = bytearray()
                length = None
                while time.monotonic() < deadline:
                    if not select.select([self.fd], [], [], max(0, deadline - time.monotonic()))[0]:
                        break
                    chunk = os.read(self.fd, 32768)
                    if not chunk:
                        raise OSError("Camera disconnected.")
                    data.extend(chunk)
                    if length is None:
                        header = HEADER.search(data)
                        if not header:
                            if b"Camera offline" in data or b"Frame capture failed" in data:
                                raise OSError("The board reported a camera capture error.")
                            if len(data) > 8192:
                                raise OSError("Unexpected camera output. Check the diagnostic firmware.")
                            continue
                        length = int(header[3])
                        if not 4 <= length <= 262144:
                            raise OSError("Invalid camera frame size.")
                        del data[:header.end()]
                    if len(data) >= length:
                        photo = bytes(data[:length])
                        if photo.startswith(b"\xff\xd8") and photo.endswith(b"\xff\xd9"):
                            return photo
                        raise OSError("Incomplete JPEG received.")
                raise OSError("Camera timed out. Check the cable and close any serial monitor.")
            except (OSError, termios.error):
                self.close()
                raise


class Viewer(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/":
            status, mime, body = 200, "text/html; charset=utf-8", PAGE
        elif path == "/frame.jpg":
            # Local pages request frames via fetch. Block cross-site camera reads.
            if self.headers.get("X-Camera-Viewer") != "1":
                self.send_error(403)
                return
            try:
                body = self.server.camera.frame()
                status, mime = 200, "image/jpeg"
            except (OSError, termios.error) as exc:
                status, mime, body = 503, "text/plain", str(exc).encode()
        else:
            self.send_error(404)
            return
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):
            self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Local ESP32 USB camera viewer")
    parser.add_argument("--port", help="USB serial device, if several are connected")
    parser.add_argument("--http-port", type=int, default=8765)
    args = parser.parse_args()
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.http_port), Viewer)
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE:
            raise
        parser.exit(1, f"Port {args.http_port} is already in use. If the camera viewer is running, "
                       f"open http://127.0.0.1:{args.http_port}/ in your browser.\n"
                       "If another app owns the port, choose a free one with --http-port.\n")
    with server:
        server.camera = Camera(args.port)
        print(f"Open http://127.0.0.1:{server.server_port}  •  Ctrl+C to stop", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            with server.camera.lock:
                server.camera.close()
