"""Records every frame to disk and keeps the total size under a limit by dropping the oldest data.

A recording is a series of segment pairs, named by their start time:
  <ns>.dat  the full data, one FRAME_BYTES record per frame (little endian):
            float64 unix time of arrival, uint32 us per sample, 500 x int16 dBm*10, 500 x float32 watts
  <ns>.idx  what the chart needs, 3 x float64 per frame: unix time of the max sample, max dBm, mean power in mW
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
DETAIL_FRAMES = 20  # up to about this many frames in a window are charted sample by sample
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
        peak = max(dbm)
        row = array("d", [t - (len(dbm) - 1 - dbm.index(peak)) * us_sample / 1e6, peak, sum(10 ** (d / 10) for d in dbm) / len(dbm)])
        data = struct.pack("<dI", t, us_sample) + array("h", [round(d * 10) for d in dbm]).tobytes() + array("f", watts).tobytes()
        for f, b in zip(self.files, (data, row.tobytes())):
            if f.write(b) != len(b):
                raise OSError("disk full")
            self.size += len(b)
        self.t.append(row[0])
        self.peak.append(row[1])
        self.mean.append(row[2])

    def samples(self, i):
        """Frame i as (time of its first sample, seconds per sample, dBm values), None if the file is damaged or gone."""
        try:
            with open(self.dat, "rb") as f:
                f.seek(i * FRAME_BYTES)
                data = f.read(FRAME_BYTES)
        except OSError:
            return None
        if len(data) != FRAME_BYTES:
            return None
        t, us = struct.unpack_from("<dI", data)
        step = us / 1e6
        # shortcut: a frame carries no time of its own; it is taken to end when it arrived (error: USB delay)
        return t - (FRAME_SAMPLES - 1) * step, step, [d / 10 for d in array("h", data[12:12 + FRAME_SAMPLES * 2])]

    def bounds(self, i):
        """Times of the first and last sample of frame i."""
        frame = self.samples(i)
        return (frame[0], frame[0] + (FRAME_SAMPLES - 1) * frame[1]) if frame else (self.t[i], self.t[i])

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
        self.began = None  # when REC was last pressed: zero of the chart's time axis
        try:
            settings = json.loads((self.folder / "settings.json").read_text())
            self.began = settings.get("began")
            self.limit = settings["limit"]
            if self.limit not in LIMITS:
                raise ValueError
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            # with lost settings, never pick a limit that would drop what is already there
            self.limit = next((n for n in LIMITS[3:] if n >= self._used()), LIMITS[-1])

    def _used(self):
        return sum(s.size for s in self._segs)

    def _save(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "settings.json").write_text(json.dumps({"limit": self.limit, "began": self.began}))

    def configure(self, body):
        if "limit" in body:
            limit = body["limit"]
            if limit not in LIMITS:
                raise ValueError("limit must be one of %s" % LIMITS)
            with self._lock:
                self.limit = limit
                self._save()
                self._roll()
                self._prune()
        if "on" in body:
            self.start() if body["on"] else self.stop()

    def start(self):
        with self._lock:
            if self._queue:
                return
            self.began = time.time()
            self._save()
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
            # names must be new and in order, also with a coarse clock (Windows) or one that was set back
            newest = int(self._segs[-1].idx.stem) if self._segs else 0
            self._cur = Segment(self.folder / str(max(time.time_ns(), newest + 1)))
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

    def points(self, span, end=None, forward=False, n=1200):
        """`span` seconds up to `end` (default: the latest) in at most n buckets of [time of max, max dBm, mean dBm].

        span 0 is everything. first/last tell how far the recording reaches. No line belongs between points more
        than `gap` seconds apart, except to show that the meter was blind in between. before/after are the nearest
        points outside the window, to run the curve to its edges. The meter is blind most of the time between frames, so a short window can miss
        all data: then the nearest data before it is returned instead (after it if `forward`).
        """
        if not 0 <= span <= 1e10 or not (end is None or 0 <= end <= 1e10):
            raise ValueError("bad span or end")
        with self._lock:
            segs = [s for s in self._segs if s.t]
            if not segs:
                now = time.time()
                return {"start": now - (span or 1), "end": now, "first": now, "last": now, "began": self.began or now, "gap": 1,
                        "points": [], "before": None, "after": None}
            first, last = segs[0].bounds(0)[0], segs[-1].bounds(len(segs[-1].t) - 1)[1]
            if end is None or not span:
                end = last
            start = end - span if span else min(first, end - 1)
            buckets, gap, edges = self._buckets(segs, start, end, n)
            if not buckets:
                before = next(((s, k - 1) for s in reversed(segs) if (k := bisect_left(s.t, start))), None)
                after = next(((s, k) for s in segs if (k := bisect_right(s.t, end)) < len(s.t)), None)
                if after and (forward or before is None):
                    end = after[0].bounds(after[1])[0] + span
                elif before is not None:
                    end = before[0].bounds(before[1])[1]
                start = end - span
                buckets, gap, edges = self._buckets(segs, start, end, n)
        def point(t, peak, total, k):
            return [t, peak, round(10 * math.log10(total / k), 2)]

        return {"start": start, "end": end, "first": first, "last": last, "began": self.began or first, "gap": gap,
                "points": [point(*acc) for _, acc in sorted(buckets.items())],
                "before": edges[0] and point(*edges[0]), "after": edges[1] and point(*edges[1])}

    @staticmethod
    def _buckets(segs, start, end, n):
        """Returns ({bucket number: [time of max, max dBm, sum of mW, count]}, gap, [entry before, entry after])."""
        # Buckets lie on a fixed grid in time, in steps of 2: a window that follows the latest data must not regroup
        # the old data on every update, that makes the curve flicker.
        width = 2.0 ** math.ceil(math.log2((end - start) / n))
        buckets, edges = {}, [None, None]

        def put(b, t, peak, total, count):
            acc = buckets.setdefault(b, [0, -math.inf, 0, 0])
            if peak > acc[1]:
                acc[:2] = t, peak
            acc[2] += total
            acc[3] += count

        ranges = [(s, bisect_left(s.t, start), bisect_right(s.t, end)) for s in segs]
        # Decide by span and frame length, not by counting: a count near the limit would switch back and forth.
        s, i = next(((s, i) for s, i, _ in ranges if i < len(s.t)), (segs[-1], len(segs[-1].t) - 1))
        first, last = s.bounds(i)
        frame_time = max(0.2, last - first)  # frames come at most about every 0.15 s
        # Frames much narrower than the window (1 ms of data every 150 ms) would be mere dots: use one point per frame then.
        if end - start <= min(DETAIL_FRAMES * frame_time, 400 * (last - first)) and sum(stop - i for _, i, stop in ranges) <= 3 * DETAIL_FRAMES:
            longest = 0
            for s, i, stop in ranges:
                for k in range(max(0, i - 1), min(stop + 1, len(s.t))):  # neighbours may reach into the window
                    frame = s.samples(k)
                    if not frame:
                        if i <= k < stop:
                            put(int(s.t[k] / width), s.t[k], s.peak[k], s.mean[k], 1)
                        continue
                    t0, step, dbm = frame
                    for j, d in enumerate(dbm):
                        t = t0 + j * step
                        if start <= t <= end:
                            longest = max(longest, step)
                            put(int(t / width), t, d, 10 ** (d / 10), 1)
                        elif t < start:
                            edges[0] = (t, d, 10 ** (d / 10), 1)
                        elif not edges[1]:
                            edges[1] = (t, d, 10 ** (d / 10), 1)
                if stop < len(s.t):
                    break
            return buckets, max(2.5 * longest, 2.5 * width), edges
        for s, i, stop in ranges:
            i = bisect_left(s.t, int(start / width) * width)  # the whole first bucket
            if i:
                edges[0] = (s.t[i - 1], s.peak[i - 1], s.mean[i - 1], 1)
            if stop < len(s.t) and not edges[1]:
                edges[1] = (s.t[stop], s.peak[stop], s.mean[stop], 1)
            while i < stop:
                b = int(s.t[i] / width)
                j = bisect_left(s.t, (b + 1) * width, i + 1, stop)
                peaks = s.peak[i:j]
                peak = max(peaks)
                put(b, s.t[i + peaks.index(peak)], peak, sum(s.mean[i:j]), j - i)
                i = j
        return buckets, max(25, 2.5 * width), edges  # the slowest timebase sends a frame every 8 s
