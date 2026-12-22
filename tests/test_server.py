import http.client
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from rfpm import server
from rfpm.meter import Meter
from rfpm.recorder import Recorder


class OtherProgram(BaseHTTPRequestHandler):  # answers 501 to everything
    def log_message(self, *args):
        pass


class PortTest(unittest.TestCase):
    def serve(self, handler, port=0):
        srv = ThreadingHTTPServer(("127.0.0.1", port), handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return srv.server_address[1]

    def run_main(self, *args):
        """Runs main() up to the point where it would serve. Returns (opened URLs, the Meter.connect mock)."""
        with mock.patch("sys.argv", ["rfpm", "--host", "127.0.0.1", *args]), \
                mock.patch.dict("sys.modules", {"rfpm.window": None}), \
                mock.patch("webbrowser.open") as opened, \
                mock.patch.object(Meter, "connect", side_effect=OSError("no meter")) as connect, \
                mock.patch.object(ThreadingHTTPServer, "serve_forever", side_effect=KeyboardInterrupt), \
                mock.patch("builtins.print"):
            server.main()
        return [c.args[0] for c in opened.call_args_list], connect

    def test_second_start_opens_the_running_one(self):
        meter = Meter()
        port = self.serve(server.make_handler(meter, Recorder(meter, "/nonexistent"), server.Desktop()))
        opened, connect = self.run_main("--port", str(port))
        self.assertEqual(opened, ["http://127.0.0.1:%d/" % port])
        connect.assert_not_called()  # the running one keeps the meter

    def test_default_port_taken_by_another_program(self):
        port = self.serve(OtherProgram)
        with mock.patch.object(server, "PORTS", range(port, port + 10), create=True):
            opened, connect = self.run_main()
        self.assertEqual(len(opened), 1)
        self.assertIn(int(opened[0].rsplit(":")[-1].strip("/")), range(port + 1, port + 10))
        connect.assert_called_once()

    def test_chosen_port_taken_by_another_program(self):
        with self.assertRaises(SystemExit):
            self.run_main("--port", str(self.serve(OtherProgram)))


class ShareTest(unittest.TestCase):
    def setUp(self):
        meter = Meter()
        self.desktop = server.Desktop()
        self.desktop.handler = server.make_handler(meter, Recorder(meter, "/nonexistent"), self.desktop)
        self.local = server.Server(("127.0.0.1", 0), self.desktop.handler)
        threading.Thread(target=self.local.serve_forever, daemon=True).start()
        self.addCleanup(self.local.stop)
        self.addCleanup(self.desktop.share, False)
        patcher = mock.patch.object(server, "lan_address", return_value="127.0.0.1")
        patcher.start()
        self.addCleanup(patcher.stop)

    def request(self, method, path, body=None, headers={}, port=None):
        conn = http.client.HTTPConnection("127.0.0.1", port or self.local.server_address[1], timeout=5)
        self.addCleanup(conn.close)
        conn.request(method, path, None if body is None else json.dumps(body), headers)
        r = conn.getresponse()
        return r.status, json.loads(r.read())

    def test_share_on_and_off(self):
        self.assertIsNone(self.request("GET", "/api/state")[1]["share"]["url"])
        code, state = self.request("POST", "/api/share", {"on": True})
        self.assertEqual(code, 200)
        port = int(state["share"]["url"].rsplit(":")[-1].strip("/"))
        self.assertNotEqual(port, self.local.server_address[1])
        stream = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        self.addCleanup(stream.close)
        stream.request("GET", "/api/events")
        events = stream.getresponse()
        self.addCleanup(events.close)
        self.assertTrue(events.readline().startswith(b"data:"))
        events.readline()
        self.assertIsNone(self.request("POST", "/api/share", {"on": False})[1]["share"]["url"])
        self.assertEqual(events.readline(), b"")  # an open page is cut off too
        with self.assertRaises(OSError):
            self.request("GET", "/api/state", port=port)

    def test_only_our_page_on_this_computer_may_share(self):
        for headers in ({"Origin": "http://example.com"}, {"Host": "example.com:8080"}):
            self.assertEqual(self.request("POST", "/api/share", {"on": True}, headers)[0], 403)
            self.assertIsNone(self.request("GET", "/api/state", headers=headers)[1]["share"])

        def from_other_device(handler):
            handler.client_address = ("192.0.2.7", 1234)
            BaseHTTPRequestHandler.setup(handler)
        with mock.patch.object(self.desktop.handler, "setup", from_other_device):
            self.assertEqual(self.request("POST", "/api/share", {"on": True})[0], 403)
        self.assertIsNone(self.desktop.server)

    def test_headless_sharing_cannot_be_switched(self):
        self.addCleanup(setattr, self.desktop, "fixed", False)
        self.desktop.fixed, self.desktop.url = True, "http://192.0.2.1:8080/"
        self.assertEqual(self.request("POST", "/api/share", {"on": False})[0], 400)

    def test_show_needs_a_window(self):
        port = self.local.server_address[1]
        self.assertFalse(server.show_running("127.0.0.1", port))
        self.desktop.show = mock.Mock()
        self.assertTrue(server.show_running("127.0.0.1", port))
        self.desktop.show.assert_called_once()


if __name__ == "__main__":
    unittest.main()
