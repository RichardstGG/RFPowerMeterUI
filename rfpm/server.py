"""HTTP UI and JSON/SSE API around one Meter, for the window on this computer and, when shared, browsers on the LAN."""
import argparse
import errno
import http.client
import json
import os
import queue
import socket
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .meter import TIMEBASES, Meter, list_ports
from .recorder import Recorder

INDEX = Path(__file__).with_name("static").joinpath("index.html")
LICENSES = INDEX.with_name("licenses.txt")  # made by packaging/licenses.py, only in the packages


def make_handler(meter, recorder, desktop):
    actions = {
        "/api/connect": lambda b: meter.connect(b.get("port") or None),
        "/api/disconnect": lambda b: meter.disconnect(),
        "/api/read": lambda b: meter.send("Read"),
        "/api/set": lambda b: meter.set_params(int(b["freq"]), float(b["offset"])),
        "/api/timebase": lambda b: meter.set_timebase(int(b["step"])),
        "/api/record": recorder.configure,
        "/api/share": lambda b: desktop.share(b["on"] is True),
        "/api/show": lambda b: desktop.to_front(),
    }
    local_only = ("/api/share", "/api/show")

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # one line per frame request would flood the console
            pass

        def _send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _is_local(self):
            """True for a page of ours on this computer, not for another device or another site in a local browser."""
            host = self.headers.get("Host", "")
            return (self.client_address[0] == "127.0.0.1" and host.rsplit(":", 1)[0] in ("127.0.0.1", "localhost")
                    and self.headers.get("Origin", "http://" + host) == "http://" + host)

        def _state(self):
            return {**meter.state, "share": desktop.status() if self._is_local() else None}

        def do_GET(self):
            if self.path == "/":
                self._send(200, INDEX.read_bytes(), "text/html; charset=utf-8")
            elif self.path == "/licenses":
                path = LICENSES if LICENSES.exists() else Path(__file__).parent.parent / "LICENSE"
                self._send(200, path.read_bytes(), "text/plain; charset=utf-8")
            elif self.path == "/api/state":
                self._send(200, {**self._state(), "ports": list_ports(), "timebases": TIMEBASES})
            elif urlsplit(self.path).path == "/api/record":
                try:
                    query = {k: float(v[0]) for k, v in parse_qs(urlsplit(self.path).query).items()}
                    self._send(200, {**recorder.status(), **recorder.points(query.get("span", 0), query.get("end"), query.get("forward", 0) > 0)})
                except ValueError as e:
                    self._send(400, {"error": str(e)})
            elif self.path == "/api/events":
                self._events()
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
            action = actions.get(self.path)
            if not action:
                return self._send(404, {"error": "not found"})
            if self.path in local_only and not self._is_local():
                self.close_connection = True  # the body is unread
                return self._send(403, {"error": "only on the computer with the meter"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}") if n <= 4096 else None
                if not isinstance(body, dict):
                    raise ValueError("bad request body")
                action(body)
            except (KeyError, TypeError, ValueError, OSError) as e:
                self.close_connection = True  # an oversized body may still be unread
                return self._send(400, {"error": str(e)})
            self._send(200, self._state())

        def _events(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            q = meter.subscribe()
            try:
                self.wfile.write(b"data: %s\n\n" % json.dumps({"type": "state", **meter.state}).encode())
                while True:
                    try:
                        msg = b"data: %s\n\n" % json.dumps(q.get(timeout=15)).encode()
                    except queue.Empty:
                        msg = b": keepalive\n\n"
                    self.wfile.write(msg)
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            finally:
                meter.unsubscribe(q)

    return Handler


PORTS = range(8080, 8090)  # the first free one is used
PORT_TAKEN = (errno.EADDRINUSE, errno.EACCES)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"  # on Windows it would let two programs share the port

    def __init__(self, *args):
        self.connections = set()
        super().__init__(*args)

    def process_request(self, request, client_address):
        self.connections.add(request)
        super().process_request(request, client_address)

    def shutdown_request(self, request):
        self.connections.discard(request)
        super().shutdown_request(request)

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError):  # a closed page is no error
            super().handle_error(request, client_address)

    def stop(self):
        """Also ends open connections, which would otherwise stay usable."""
        self.shutdown()
        self.server_close()
        for conn in list(self.connections):
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass  # already closed


def lan_address():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # sends nothing, only picks the network interface
            return s.getsockname()[0]
        except OSError:
            raise OSError("no network") from None


class Desktop:
    """What only the computer with the meter may do: share the page on the LAN and show the window."""

    def __init__(self, fixed_url=None):
        self.url = fixed_url
        self.fixed = fixed_url is not None  # shared since the start, by --headless or --host
        self.handler = self.server = self.show = None
        self.lock = threading.Lock()

    def status(self):
        return {"url": self.url, "fixed": self.fixed}

    def share(self, on):
        with self.lock:
            if self.fixed:
                raise ValueError("sharing was set at the start of the program")
            if on and not self.server:
                address = lan_address()
                self.server = self.listen()
                self.url = "http://%s:%d/" % (address, self.server.server_address[1])
                threading.Thread(target=self.server.serve_forever, daemon=True).start()
            elif not on and self.server:
                self.server.stop()
                self.server = self.url = None

    def listen(self):
        for port in PORTS:
            try:
                return Server(("0.0.0.0", port), self.handler)
            except OSError as e:
                if e.errno not in PORT_TAKEN or port == PORTS[-1]:
                    raise

    def to_front(self):
        if not self.show:
            raise ValueError("no window")
        self.show()


def is_running(host, port):
    """True if this program already answers on the port."""
    conn = http.client.HTTPConnection(host, port, timeout=1)
    try:
        conn.request("GET", "/api/state")
        return "timebases" in json.loads(conn.getresponse().read())
    except (OSError, http.client.HTTPException, ValueError, TypeError):
        return False
    finally:
        conn.close()


def show_running(host, port):
    """Asks the running program to show its window. False if it has none."""
    conn = http.client.HTTPConnection(host, port, timeout=2)
    try:
        conn.request("POST", "/api/show", b"{}")
        return conn.getresponse().status == 200
    except (OSError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def open_page(url):
    if getattr(sys, "frozen", False) and sys.platform == "linux":
        # PyInstaller points this at its own libraries, which can stop the browser from starting
        os.environ.pop("LD_LIBRARY_PATH", None)
        if "LD_LIBRARY_PATH_ORIG" in os.environ:
            os.environ["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH_ORIG"]
    webbrowser.open(url)  # returns False without error when no browser is available


def main():
    ap = argparse.ArgumentParser(description="RF-Power-Meter-V5.0 host software")
    ap.add_argument("--headless", "--no-browser", action="store_true", help="no window, share the page on the LAN")
    ap.add_argument("--host", help="listen address (default: this computer only, with --headless all interfaces)")
    ap.add_argument("--port", type=int, help="HTTP port (default: the first free one from 8080 to 8089)")
    ap.add_argument("--serial", help="serial port, e.g. COM5 or /dev/ttyACM0 (default: auto-detect)")
    args = ap.parse_args()

    window = None
    if not args.headless:
        try:
            from . import window
        except ImportError as e:
            print("no window (%s), using the browser. For a window: pip install PySide6" % e, flush=True)
    show_page = window.run if window else open_page

    def fail(text):
        if window:
            window.show_error(text)  # nobody sees the terminal after a double-click
        sys.exit(text)

    host = args.host or ("0.0.0.0" if args.headless else "127.0.0.1")
    local = "localhost" if host == "0.0.0.0" else host
    meter = Meter()
    recorder = Recorder(meter)
    # Get the port before the meter: a second start must not take the meter from the running one.
    ports = PORTS if args.port is None else [args.port]
    for port in ports:
        url = "http://%s:%d/" % (local, port)
        if is_running(local, port):
            print("already running at", url, "- use --port to start another one", flush=True)
            if not args.headless and not show_running(local, port):
                show_page(url)
            return
        desktop = Desktop(None if host in ("127.0.0.1", "localhost") else url)
        desktop.handler = make_handler(meter, recorder, desktop)
        try:
            server = Server((host, port), desktop.handler)
            break
        except OSError as e:
            if e.errno not in PORT_TAKEN or port == ports[-1]:
                fail("cannot listen on port %d: %s" % (port, e))
    if desktop.fixed:
        try:
            desktop.url = "http://%s:%d/" % (lan_address() if host == "0.0.0.0" else host, port)
        except OSError:
            pass  # no network yet, keep the local address
    try:
        meter.connect(args.serial)
        print("connected to", meter.state["port"], flush=True)
    except (OSError, ValueError) as e:
        print("not connected:", e, "- connect from the page", flush=True)
    print("open", desktop.url or url, flush=True)
    try:
        if window:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            window.run(url, desktop)
        else:
            if not args.headless:
                open_page(url)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        recorder.stop()
        meter.disconnect()
