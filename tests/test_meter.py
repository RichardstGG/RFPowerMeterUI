import unittest

from rfpm.meter import FRAME_SAMPLES, Meter, parse, set_cmd, timebase_cmd


def frame(sample=b"-39200011u", n=FRAME_SAMPLES):
    return b"a" + sample * n + b"A"


class ParseTest(unittest.TestCase):
    def test_frame_values(self):
        (ev,), rest = parse(frame(b"+25838194m"))
        self.assertEqual(ev["type"], "frame")
        self.assertEqual(len(ev["dbm"]), FRAME_SAMPLES)
        self.assertEqual(ev["dbm"][0], 25.8)
        self.assertAlmostEqual(ev["w"][0], 0.38194)
        self.assertEqual(ev["raw"], "+25838194m")
        self.assertEqual(rest, b"")

    def test_negative_uw(self):
        (ev,), _ = parse(frame())
        self.assertEqual(ev["dbm"][0], -39.2)
        self.assertAlmostEqual(ev["w"][0], 0.11e-6)

    def test_param_between_frames_and_partial_tail(self):
        data = b"00u-62800000uA" + b"R1000-10.0A" + frame() + b"a-6280000"
        events, rest = parse(data)
        self.assertEqual([e["type"] for e in events], ["param", "frame"])
        self.assertEqual((events[0]["freq"], events[0]["offset"]), (1000, -10.0))
        self.assertEqual(rest, b"a-6280000")

    def test_split_across_reads(self):
        data = frame()
        ev1, rest = parse(data[:3000])
        ev2, rest = parse(rest + data[3000:])
        self.assertEqual((len(ev1), len(ev2), rest), (0, 1, b""))

    def test_corrupted_frame_dropped(self):
        bad = b"a" + b"-62800000u" * 200 + b"u0u" + b"-62800000u" * 299 + b"A"
        events, _ = parse(bad + frame())
        self.assertEqual(len(events), 1)

    def test_buffer_without_markers_is_discarded(self):
        self.assertEqual(parse(b"-62800000u-631000")[1], b"")


class CommandTest(unittest.TestCase):
    def test_set_cmd(self):
        self.assertEqual(set_cmd(1000, -10), "A1000-10.0")
        self.assertEqual(set_cmd(5, 0), "A0005+00.0")
        self.assertEqual(set_cmd(2400, 3.25), "A2400+03.2")
        for bad in [(10000, 0), (-1, 0), (100, 100)]:
            with self.assertRaises(ValueError):
                set_cmd(*bad)

    def test_timebase_cmd(self):
        self.assertEqual([timebase_cmd(s) for s in (1, 4, 5, 12, 21)], ["K01", "K01", "K02", "K09", "K18"])


class ReaderTest(unittest.TestCase):
    def test_closing_during_a_read_ends_quietly(self):
        meter = Meter()

        class Port:
            in_waiting = 0

            def read(self, n):
                meter._ser = None  # disconnect() from another thread
                raise TypeError("'NoneType' object cannot be interpreted as an integer")
        meter._ser = port = Port()
        meter._reader(port)


if __name__ == "__main__":
    unittest.main()
