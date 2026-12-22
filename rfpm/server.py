"""HTTP UI and JSON/SSE API around one Meter, shared by every browser on the LAN."""
import argparse
import errno
import http.client
import json
import os
import queue
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .meter import TIMEBASES, Meter, list_ports
from .recorder import Recorder

INDEX = Path(__file__).with_name("static").joinpath("index.html")
LICENSES = INDEX.with_name("licenses.txt")  # made by packaging/licenses.py, only in the packages


def make_handler(meter, recorder):
    actions = {
        "/api/connect": lambda b: meter.connect(b.get("port") or None),
        "/api/disconnect": lambda b: meter.disconnect(),
        "/api/read": lambda b: meter.send("Read"),
        "/api/set": lambda b: meter.set_params(int(b["freq"]), float(b["offset"])),
        "/api/timebase": lambda b: meter.set_timebase(int(b["step"])),
        "/api/record": recorder.configure,
    }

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

        def do_GET(self):
            if self.path == "/":
                self._send(200, INDEX.read_bytes(), "text/html; charset=utf-8")
            elif self.path == "/licenses":
                path = LICENSES if LICENSES.exists() else Path(__file__).parent.parent / "LICENSE"
                self._send(200, path.read_bytes(), "text/plain; charset=utf-8")
            elif self.path == "/api/state":
                self._send(200, {**meter.state, "ports": list_ports(), "timebases": TIMEBASES})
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
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}") if n <= 4096 else None
                if not isinstance(body, dict):
                    raise ValueError("bad request body")
                action(body)
            except (KeyError, TypeError, ValueError, OSError) as e:
                self.close_connection = True  # an oversized body may still be unread
                return self._send(400, {"error": str(e)})
            self._send(200, meter.state)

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


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"  # on Windows it would let two programs share the port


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


def open_page(url):
    if getattr(sys, "frozen", False) and sys.platform == "linux":
        # PyInstaller points this at its own libraries, which can stop the browser from starting
        os.environ.pop("LD_LIBRARY_PATH", None)
        if "LD_LIBRARY_PATH_ORIG" in os.environ:
            os.environ["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH_ORIG"]
    webbrowser.open(url)  # returns False without error when no browser is available


def main():
    ap = argparse.ArgumentParser(description="RF-Power-Meter-V5.0 web host software")
    ap.add_argument("--host", default="0.0.0.0", help="listen address (default: all interfaces, LAN reachable)")
    ap.add_argument("--port", type=int, help="HTTP port (default: the first free one from 8080 to 8089)")
    ap.add_argument("--serial", help="serial port, e.g. COM5 or /dev/ttyACM0 (default: auto-detect)")
    ap.add_argument("--no-browser", action="store_true", help="do not open the page in a browser on start")
    args = ap.parse_args()

    meter = Meter()
    recorder = Recorder(meter)
    handler = make_handler(meter, recorder)
    local = "localhost" if args.host == "0.0.0.0" else args.host
    # Get the port before the meter: a second start must not take the meter from the running one.
    ports = PORTS if args.port is None else [args.port]
    for port in ports:
        url = "http://%s:%d/" % (local, port)
        if is_running(local, port):
            print("already running at", url, "- use --port to start another one", flush=True)
            if not args.no_browser:
                open_page(url)
            return
        try:
            server = Server((args.host, port), handler)
            break
        except OSError as e:
            if e.errno not in (errno.EADDRINUSE, errno.EACCES) or port == ports[-1]:
                sys.exit("cannot listen on port %d: %s" % (port, e))
    try:
        meter.connect(args.serial)
        print("connected to", meter.state["port"], flush=True)
    except (OSError, ValueError) as e:
        print("not connected:", e, "- connect from the web page", flush=True)
    print("open", url, flush=True)
    if not args.no_browser:
        open_page(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        recorder.stop()
        meter.disconnect()
