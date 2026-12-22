"""Records every frame to disk and keeps the total size under a limit by dropping the oldest data.

A recording is a series of segment pairs, named by their start time:
  <ns>.dat  the full data, one FRAME_BYTES record per frame (little endian):
            float64 unix time, uint32 us per sample, 500 x int16 dBm*10, 500 x float32 watts
  <ns>.idx  what the chart needs, 3 x float64 per frame: unix time, max dBm, mean power in mW
"""
import json
import math
import queue
import struct
import threading
import time
from array import array
from bisect import bisect_left, bisect_right
from pathlib import Path

from .meter import FRAME_SAMPLES, TIMEBASES

LIMITS = [10**n for n in range(5, 11)]  # 100 KB .. 10 GB
FRAME_BYTES = 12 + FRAME_SAMPLES * (2 + 4)
SEGMENTS = 20  # segments per limit: one drop frees about 1/20 of it


class Segment:
    def __init__(self, base):
        self.dat, self.idx = base.with_suffix(".dat"), base.with_suffix(".idx")
        self.t, self.peak, self.mean = array("d"), array("d"), array("d")
        self.size = 0
        self.files = None

    def load(self):
        raw = self.idx.read_bytes()
        rows = array("d", raw[:len(raw) // 24 * 24])  # a crash may leave half a row
        self.t, self.peak, self.mean = rows[0::3], rows[1::3], rows[2::3]
        self.size = len(raw) + (self.dat.stat().st_size if self.dat.exists() else 0)
        return self

    def append(self, t, us_sample, dbm, watts):
        if not self.files:
            self.files = [open(p, "xb", buffering=0) for p in (self.dat, self.idx)]
        row = array("d", [t, max(dbm), sum(10 ** (d / 10) for d in dbm) / len(dbm)])
        data = struct.pack("<dI", t, us_sample) + array("h", [round(d * 10) for d in dbm]).tobytes() + array("f", watts).tobytes()
        for f, b in zip(self.files, (data, row.tobytes())):
            if f.write(b) != len(b):
                raise OSError("disk full")
            self.size += len(b)
        self.t.append(row[0])
        self.peak.append(row[1])
        self.mean.append(row[2])

    def close(self):
        for f in self.files or ():
            f.close()
        self.files = None

    def delete(self):
        self.close()
        self.dat.unlink(missing_ok=True)
        self.idx.unlink(missing_ok=True)


class Recorder:
    def __init__(self, meter, folder=None):
        self.meter = meter
        self.folder = Path(folder or Path.home() / "rfpm-records")
        self.error = None
        self._lock = threading.Lock()
        self._queue = None  # not None while recording
        self._cur = None
        self._segs = [Segment(p).load() for p in sorted(self.folder.glob("*.idx"))]
        try:
            self.limit = json.loads((self.folder / "settings.json").read_text())["limit"]
            if self.limit not in LIMITS:
                raise ValueError
        except (OSError, ValueError, KeyError, TypeError):
            # with lost settings, never pick a limit that would drop what is already there
            self.limit = next((n for n in LIMITS[3:] if n >= self._used()), LIMITS[-1])

    def _used(self):
        return sum(s.size for s in self._segs)

    def configure(self, body):
        if "limit" in body:
            limit = body["limit"]
            if limit not in LIMITS:
                raise ValueError("limit must be one of %s" % LIMITS)
            self.folder.mkdir(parents=True, exist_ok=True)
            (self.folder / "settings.json").write_text(json.dumps({"limit": limit}))
            with self._lock:
                self.limit = limit
                self._roll()
                self._prune()
        if "on" in body:
            self.start() if body["on"] else self.stop()

    def start(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        with self._lock:
            if self._queue:
                return
            self.error = None
            self._queue = self.meter.subscribe()
            threading.Thread(target=self._run, args=(self._queue,), daemon=True).start()

    def stop(self):
        with self._lock:
            if self._queue:
                self.meter.unsubscribe(self._queue)
                self._queue = None
            self._roll()

    def _run(self, q):
        while self._queue is q:
            try:
                ev = q.get(timeout=1)
            except queue.Empty:
                continue
            if ev["type"] != "frame":
                continue
            try:
                with self._lock:
                    if self._queue is q:
                        self.add(ev)
            except OSError as e:  # disk full, folder removed, ...
                self.stop()
                self.error = str(e)

    def add(self, ev):
        """Store one frame. The caller holds the lock."""
        if not self._cur:
            self._cur = Segment(self.folder / str(time.time_ns()))
            self._segs.append(self._cur)
        self._cur.append(ev["t"], TIMEBASES[self.meter.state["timebase"] - 1][1], ev["dbm"], ev["w"])
        if self._cur.size >= self.limit / SEGMENTS:
            self._roll()
        self._prune()

    def _roll(self):
        if self._cur:
            self._cur.close()
            self._cur = None

    def _prune(self):
        used = self._used()
        while used > self.limit:
            seg = self._segs[0]
            if seg is self._cur:
                self._roll()
            seg.delete()
            used -= seg.size
            del self._segs[0]

    def status(self):
        with self._lock:
            return {"on": self._queue is not None, "limit": self.limit, "limits": LIMITS, "used": self._used(),
                    "folder": str(self.folder), "error": self.error}

    def points(self, span, end=None, n=1200):
        """`span` seconds up to `end` (default: the latest) in at most n buckets of [time of max, max dBm, mean dBm].

        span 0 is everything. first/last tell how far the recording reaches.
        """
        if not 0 <= span <= 1e10 or not (end is None or 0 <= end <= 1e10):
            raise ValueError("bad span or end")
        with self._lock:
            segs = [s for s in self._segs if s.t]
            now = time.time()
            if not segs:
                return {"start": now - (span or 1), "end": now, "first": now, "last": now, "points": []}
            first = segs[0].t[0]
            last = max(now, segs[-1].t[-1]) if self._queue else segs[-1].t[-1]
            if end is None or not span:
                end = last
            start = end - span if span else min(first, end - 1)
            width = (end - start) / n
            buckets = {}  # number -> [time of max, max, sum of means, frames]
            for s in segs:
                i, stop = bisect_left(s.t, start), bisect_right(s.t, end)
                while i < stop:
                    b = min(n - 1, int((s.t[i] - start) / width))
                    j = bisect_left(s.t, start + (b + 1) * width, i + 1, stop) if b < n - 1 else stop
                    peaks = s.peak[i:j]
                    peak = max(peaks)
                    acc = buckets.setdefault(b, [0, -math.inf, 0, 0])
                    if peak > acc[1]:
                        acc[:2] = s.t[i + peaks.index(peak)], peak
                    acc[2] += sum(s.mean[i:j])
                    acc[3] += j - i
                    i = j
        return {"start": start, "end": end, "first": first, "last": last,
                "points": [[t, peak, round(10 * math.log10(total / k), 2)] for t, peak, total, k in buckets.values()]}
