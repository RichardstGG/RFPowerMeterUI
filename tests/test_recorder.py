import random
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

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
        self.assertAlmostEqual(pts[-1][0], 1199, places=2)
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
        self.assertIn(len(pts), range(5, 12))
        self.assertEqual(max(p[1] for p in pts), 10.0)
        self.assertAlmostEqual(max(p[2] for p in pts), -10, delta=1.2)  # 1 of 100 to 128 frames at 10 mW
        self.assertEqual([round(p[0]) for p in pts if p[1] == 10.0], [1501])

    def test_curve_does_not_change_while_following(self):
        rnd = random.Random(1)
        for i in range(3000):
            self.rec.add(frame(1000 + i * 0.15, round(rnd.uniform(-60, -50), 1)))
        for span in (300, 0):
            before = self.rec.points(span, n=100)
            for i in range(5):
                self.rec.add(frame(self.rec.points(0)["last"] + 0.15))
            after = self.rec.points(span, n=100)
            old = [p for p in before["points"] if p[0] > after["start"]][1:-1]
            self.assertGreater(len(old), 40)
            self.assertEqual([p for p in old if p not in after["points"]], [])

    def test_window_in_the_past(self):
        for i in range(100):
            self.rec.add(frame(1000 + i))
        r = self.rec.points(10, end=1050.5)
        self.assertEqual(sorted({round(p[0]) for p in r["points"]}), list(range(1041, 1051)))
        self.assertEqual((r["start"], r["end"]), (1040.5, 1050.5))
        self.assertAlmostEqual(r["last"], 1099, places=6)
        self.assertAlmostEqual(r["first"], 1000 - 499 * 2e-6, places=6)

    def test_short_window_shows_single_samples(self):
        ev = frame(1000)
        ev["dbm"] = [-60.0] * 480 + [5.0] + [-60.0] * 19
        self.rec.add(ev)
        self.assertAlmostEqual(self.rec._segs[0].t[0], 1000 - 19 * 2e-6, places=6)  # the long view knows the exact peak time
        self.rec.add(frame(1001))
        r = self.rec.points(100e-6, end=1000)
        self.assertAlmostEqual(len(r["points"]), 50, delta=1)
        self.assertAlmostEqual(max(r["points"], key=lambda p: p[1])[0], 1000 - 19 * 2e-6, places=6)
        self.assertLess(r["gap"], 1e-4)  # no line across the time between frames

    def test_short_window_between_frames_moves_to_data(self):
        for t in (1000, 1001, 1002):
            self.rec.add(frame(t))
        self.assertAlmostEqual(self.rec.points(100e-6, end=1001.5)["end"], 1001, places=6)
        r = self.rec.points(100e-6, end=1001.5, forward=True)
        self.assertAlmostEqual(r["start"], 1002 - 499 * 2e-6, places=6)
        self.assertGreater(len(r["points"]), 45)

    def test_one_second_is_a_curve_of_frames(self):
        for i in range(40):
            self.rec.add(frame(1000 + i * 0.15))
        for span in (0.5, 1, 2):
            r = self.rec.points(span, end=1003)
            self.assertAlmostEqual(len(r["points"]), span / 0.15, delta=1.5)
            self.assertGreater(r["gap"], 0.15)  # the points are joined
            self.assertLess(r["before"][0], r["start"])
            self.assertGreater(r["after"][0], r["end"])
        r = self.rec.points(0.01, end=1003)  # detail: the neighbours are the frames on both sides
        self.assertGreater(len(r["points"]), 50)
        self.assertAlmostEqual(r["before"][0], 1002.85, places=5)
        self.assertAlmostEqual(r["after"][0], 1003.15 - 499 * 2e-6, places=5)

    def test_start_time_survives_reload(self):
        self.rec.configure({"on": True})
        self.rec.configure({"on": False})
        self.rec.configure({"limit": 1_000_000})
        self.assertAlmostEqual(Recorder(Meter(), self.dir).began, time.time(), delta=5)

    def test_segment_names_with_a_coarse_clock(self):
        self.rec.configure({"limit": 100_000})
        with mock.patch("rfpm.recorder.time.time_ns", return_value=1797908590998558000):
            for i in range(10):
                self.rec.add(frame(1000 + i))
        self.assertEqual([round(s.t[0]) for s in Recorder(Meter(), self.dir)._segs], [1000, 1002, 1004, 1006, 1008])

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
