"""RF-Power-Meter-V5.0 serial protocol and connection.

Device -> host (continuous stream, no start command needed):
  a<sample>*500A   one waveform frame; sample = [+-]DDDPPPPP[u|m|w]
                   DDD = dBm*10, PPPPP = power*100 in uW/mW/W
                   e.g. -39200011u -> -39.2 dBm, 0.11 uW
  R<FFFF><+OO.O>A  parameters: frequency (MHz), offset (dB), reply to "Read"
Host -> device (each line ends with CRLF):
  Read             request parameters
  A<FFFF><+OO.O>   set frequency and offset, e.g. A1000-10.0
  K<NN>            timebase 01..18 (see TIMEBASES)
"""
import queue
import re
import threading
import time

import serial
import serial.tools.list_ports

VID, PID = 0x0483, 0x5740  # STM32 Virtual COM Port
BAUD = 921600  # USB CDC ignores it; kept for the record
CMD_GAP = 0.25  # seconds between commands
SAVE_GAP = 1.5  # after "A...", while the device stores the settings
FRAME_SAMPLES = 500

# (us per division, us per sample) for each timebase step; 10 divisions per screen.
# The device only has 18 sample rates: steps 1-4 all send K01, step n>4 sends K(n-3).
TIMEBASES = [
    (10, 2), (20, 2), (50, 2), (100, 2), (200, 4), (300, 8), (500, 16),
    (1000, 32), (2000, 64), (4000, 128), (6000, 256), (10000, 256),
    (15000, 512), (20000, 512), (40000, 1024), (60000, 2048),
    (100000, 4096), (150000, 4096), (200000, 8192), (300000, 8192),
    (500000, 16384),
]
UNIT_W = {"u": 1e-6, "m": 1e-3, "w": 1.0}

_FRAME = re.compile(rb"a([^aAR]*)A")
_PARAM = re.compile(rb"R(\d{4})([+-]\d\d\.\d)A")
_SAMPLE = re.compile(rb"([+-])(\d{3})(\d{5})([umw])")


def parse(buf):
    """Pull complete messages out of buf. Returns (events, rest-of-buffer)."""
    events, end = [], 0
    for m in sorted([*_FRAME.finditer(buf), *_PARAM.finditer(buf)], key=lambda m: m.start()):
        if m.start() < end:
            continue
        end = m.end()
        if m.re is _PARAM:
            events.append({"type": "param", "freq": int(m[1]), "offset": float(m[2])})
            continue
        samples = _SAMPLE.findall(m[1])
        # A corrupted frame would shift the time axis, so drop it whole.
        if len(samples) != FRAME_SAMPLES or len(m[1]) != FRAME_SAMPLES * 10:
            continue
        dbm = [(-1 if s == b"-" else 1) * int(d) / 10 for s, d, _, _ in samples]
        watts = [int(p) / 100 * UNIT_W[u.decode()] for _, _, p, u in samples]
        last = samples[-1]
        events.append({"type": "frame", "dbm": dbm, "w": watts, "raw": b"".join(last).decode()})
    # Keep only the tail that may hold an unfinished message.
    rest = buf[end:]
    start = max(rest.rfind(b"a"), rest.rfind(b"R"))
    return events, (rest[start:] if start >= 0 else b"")[-FRAME_SAMPLES * 12:]


def timebase_cmd(step):
    return "K%02d" % max(1, step - 3)


def set_cmd(freq, offset):
    if not (0 <= freq <= 9999) or not (-99.9 <= offset <= 99.9):
        raise ValueError("freq 0-9999 MHz, offset -99.9..99.9 dB")
    return "A%04d%+05.1f" % (freq, offset)


def list_ports():
    return [{"device": p.device, "desc": p.description, "meter": (p.vid, p.pid) == (VID, PID)}
            for p in serial.tools.list_ports.comports()]


class Meter:
    """Owns the serial port and fans events out to any number of listeners."""

    def __init__(self):
        self._lock = threading.Lock()
        self._send_lock = threading.Lock()
        self._next_send = 0.0
        self._ser = None
        self._listeners = set()
        self.state = {"port": None, "connected": False, "timebase": 1, "freq": None, "offset": None}

    def subscribe(self):
        q = queue.Queue(maxsize=50)
        with self._lock:
            self._listeners.add(q)
        return q

    def unsubscribe(self, q):
        with self._lock:
            self._listeners.discard(q)

    def _emit(self, ev):
        with self._lock:
            listeners = list(self._listeners)
        for q in listeners:
            try:
                q.put_nowait(ev)
            except queue.Full:  # slow client: drop, it will catch up on the next frame
                pass

    def _status(self):
        self._emit({"type": "state", **self.state})

    def connect(self, port=None):
        self.disconnect()
        ports = list_ports()
        if port is None:
            port = next((p["device"] for p in ports if p["meter"]), None)
            if port is None:
                raise OSError("power meter not found")
        elif port not in [p["device"] for p in ports]:  # LAN clients must not open arbitrary paths
            raise ValueError("unknown serial port: %s" % port)
        ser = serial.Serial(port, BAUD, timeout=0.2)
        with self._lock:
            self._ser = ser
        self.state.update(port=port, connected=True)
        threading.Thread(target=self._reader, args=(ser,), daemon=True).start()
        self._status()
        time.sleep(0.3)  # commands sent right after opening the port are ignored by the device
        self.send(timebase_cmd(self.state["timebase"]))
        self.send("Read")

    def disconnect(self):
        with self._lock:
            ser, self._ser = self._ser, None
        if ser:
            ser.close()
        if self.state["connected"]:
            self.state["connected"] = False
            self._status()

    def send(self, cmd):
        with self._lock:
            ser = self._ser
        if not ser:
            raise OSError("not connected")
        with self._send_lock:
            # The device drops a command that comes too soon after the previous one.
            time.sleep(max(0, self._next_send - time.monotonic()))
            ser.write(cmd.encode() + b"\r\n")
            self._next_send = time.monotonic() + (SAVE_GAP if cmd.startswith("A") else CMD_GAP)
        self._emit({"type": "log", "text": "S-" + cmd})

    def set_timebase(self, step):
        if not 1 <= step <= len(TIMEBASES):
            raise ValueError("timebase 1-%d" % len(TIMEBASES))
        self.state["timebase"] = step
        if self._ser:
            self.send(timebase_cmd(step))
        self._status()

    def set_params(self, freq, offset):
        self.send(set_cmd(freq, offset))
        # Echo the stored values back so every client sees them (send waits out SAVE_GAP).
        threading.Thread(target=self._quiet_read, daemon=True).start()

    def _quiet_read(self):
        try:
            self.send("Read")
        except OSError:  # disconnected meanwhile
            pass

    def _reader(self, ser):
        buf = b""
        while self._ser is ser:
            try:
                buf += ser.read(max(1, ser.in_waiting))
            except (OSError, serial.SerialException, TypeError):  # TypeError: pyserial, when closed during a read
                if self._ser is ser:  # unplugged, not a deliberate disconnect
                    self.disconnect()
                return
            events, buf = parse(buf)
            for ev in events:
                if ev["type"] == "param":
                    self.state.update(freq=ev["freq"], offset=ev["offset"])
                    self._emit({"type": "log", "text": "R-R%04d%+05.1fA" % (ev["freq"], ev["offset"])})
                    self._status()
                else:
                    ev["t"] = time.time()
                    self._emit(ev)
