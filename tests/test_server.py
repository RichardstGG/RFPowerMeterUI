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
                mock.patch("webbrowser.open") as opened, \
                mock.patch.object(Meter, "connect", side_effect=OSError("no meter")) as connect, \
                mock.patch.object(ThreadingHTTPServer, "serve_forever", side_effect=KeyboardInterrupt), \
                mock.patch("builtins.print"):
            server.main()
        return [c.args[0] for c in opened.call_args_list], connect

    def test_second_start_opens_the_running_one(self):
        meter = Meter()
        port = self.serve(server.make_handler(meter, Recorder(meter, "/nonexistent")))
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


if __name__ == "__main__":
    unittest.main()
