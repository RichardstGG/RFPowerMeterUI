import tempfile
import time
import unittest
from pathlib import Path

from rfpm.meter import FRAME_SAMPLES, Meter
from rfpm.recorder import FRAME_BYTES, Recorder


def frame(t, dbm=-60.0):
    return {"type": "frame", "t": t, "dbm": [dbm] * FRAME_SAMPLES, "w": [1e-9] * FRAME_SAMPLES, "raw": ""}


class RecorderTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.rec = Recorder(Meter(), self.dir)
        self.addCleanup(self.rec.stop)

    def disk(self):
        return sum(p.stat().st_size for p in self.dir.iterdir() if p.suffix != ".json")

    def test_oldest_dropped_over_limit(self):
        self.rec.configure({"limit": 100_000})
        for i in range(200):
            self.rec.add(frame(1000 + i))
            self.assertLessEqual(self.disk(), 100_000)
        self.assertEqual(self.disk(), self.rec.status()["used"])
        pts = self.rec.points(0)["points"]
        self.assertEqual(pts[-1][0], 1199)
        self.assertGreater(pts[0][0], 1160)
        self.assertGreater(len(pts), 25)

    def test_lower_limit_prunes_and_reload_keeps_limit_and_data(self):
        for i in range(100):
            self.rec.add(frame(1000 + i))
        self.rec.configure({"limit": 1_000_000})
        self.assertEqual(len(self.rec.points(0)["points"]), 100)
        again = Recorder(Meter(), self.dir)
        self.assertEqual(again.limit, 1_000_000)
        self.assertEqual(again.points(0), self.rec.points(0))
        self.rec.configure({"limit": 100_000})
        self.assertLessEqual(self.disk(), 100_000)

    def test_buckets_keep_the_peak_and_average_power(self):
        for i in range(1000):
            self.rec.add(frame(1000 + i, 10.0 if i == 501 else -60.0))
        pts = self.rec.points(0, n=10)["points"]
        self.assertEqual(len(pts), 10)
        self.assertEqual(max(p[1] for p in pts), 10.0)
        self.assertAlmostEqual(max(p[2] for p in pts), -10, delta=0.1)  # 1 of 100 frames at 10 mW
        self.assertEqual([p[0] for p in pts if p[1] == 10.0], [1501])
        self.assertEqual(self.rec.points(9.5)["points"][0][0], 1990)

    def test_window_in_the_past(self):
        for i in range(100):
            self.rec.add(frame(1000 + i))
        r = self.rec.points(10, end=1050)
        self.assertEqual([p[0] for p in r["points"]], list(range(1040, 1051)))
        self.assertEqual((r["start"], r["end"], r["first"], r["last"]), (1040, 1050, 1000, 1099))

    def test_file_format(self):
        self.rec.add(frame(1000))
        self.assertEqual(next(self.dir.glob("*.dat")).stat().st_size, FRAME_BYTES)

    def test_records_emitted_frames_only_while_on(self):
        self.rec.configure({"on": True})
        self.rec.meter._emit(frame(time.time()))
        for _ in range(100):
            if self.rec.status()["used"]:
                break
            time.sleep(0.02)
        self.rec.configure({"on": False})
        used = self.rec.status()["used"]
        self.assertGreater(used, 0)
        self.rec.meter._emit(frame(time.time()))
        self.assertEqual(self.rec.status()["used"], used)

    def test_bad_input(self):
        for bad in (5, "x", None, []):
            with self.assertRaises(ValueError):
                self.rec.configure({"limit": bad})
        for bad in (-1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                self.rec.points(bad)
            with self.assertRaises(ValueError):
                self.rec.points(10, end=bad)


if __name__ == "__main__":
    unittest.main()
