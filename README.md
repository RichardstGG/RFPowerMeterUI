# RFPowerMeter

Host software for the **RF-Power-Meter-V5.0** USB RF power meter (STM32 virtual COM port, USB ID `0483:5740`).
It runs a small web server: open the page from this PC or any browser on the LAN.

Features (same as the vendor's Windows tool): live dBm / W reading, max/min with CLEAR,
waveform with Time/div (21 steps, sets the device sample rate), V-Position, Scale, trigger level,
STOP/RUN, two markers (time, dBm, T2-T1, 1/(T2-T1)), frequency/offset Send/Read, command log,
CSV export of the waveform on screen.

## Run

Needs Python 3.9+ and pyserial.

Debian:

```sh
sudo apt install python3-serial      # or: pip install -r requirements.txt
sudo usermod -aG dialout $USER       # once, then log out and in again
python3 -m rfpm
```

Windows 10/11 (the inbox USB serial driver works; the vendor's VCP driver is only needed on older Windows):

```bat
py -m pip install -r requirements.txt
py -m rfpm
```

Then open http://localhost:8080/ (other PCs: `http://<this-pc-ip>:8080/`).
On Windows allow Python through the firewall for private networks when asked.

The page opens in the default browser on start.

Options: `--port 8080` (HTTP port), `--host 127.0.0.1` (this PC only), `--serial COM5` (skip auto-detect),
`--no-browser` (do not open a browser, e.g. when running as a service).

There is no login: anyone on the network who can reach the port can change the meter's settings.
Use `--host 127.0.0.1` on untrusted networks.

## Protocol notes

See the docstring in `rfpm/meter.py`. Things the vendor's sheet does not say, found by testing the device:
the timebase command `K01`..`K18`, a minimum gap of about 0.25 s between commands, about 1.5 s after `A...`
while the device saves settings, and commands right after opening the port are ignored.

## Test

```sh
python3 -m unittest
```

## Windows exe

GitHub Actions (`.github/workflows/build-windows.yml`) builds `RFPowerMeter.exe` with PyInstaller on every push,
smoke-tests it, and uploads it as the `RFPowerMeter-windows` artifact of the run.
Double-click the exe; it opens http://localhost:8080/ in the default browser. Command-line options are the same as above.
