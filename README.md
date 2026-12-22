# RFPowerMeter

Host software for the **RF-Power-Meter-V5.0** USB RF power meter (STM32 virtual COM port, USB ID `0483:5740`).
It runs a small web server: open the page from this PC or any browser on the LAN.

Features (the vendor's Windows tool and more): live dBm / W reading, max/min with CLEAR,
waveform with Time/div (21 steps, sets the device sample rate), V-Position, Scale, trigger level,
STOP/RUN, markers (time, dBm, difference to the first marker), sectors (peak power and its time), frequency/offset Send/Read,
CSV export of the waveform on screen.

Calc Power = Raw Power + attenuator + feeder loss (dB), shown in dBm and W/mW/uW/nW.
The waveform, markers and CSV stay raw.

Record (REC) saves every received frame on the PC that runs the server, in `rfpm-records` in the home folder. The big chart then
shows the recording (maximum and average power per frame); markers, sectors and CSV export work on it, and the mouse wheel or
the slider under it goes back in time. Stopping switches back to the live waveform; "Show record" and "Show live wave" switch by hand. The time scale slider sets the length shown,
down to 100 us (10 us/div); ranges under 500 ms are drawn sample by sample, with a dashed line where the meter sent nothing. Time counts from the last press of REC.
The meter sends 1 ms of data about every 150 ms at 500 KSa/s, so short ranges skip the blind time in between. Over the chosen limit (100 KB to 10 GB)
the oldest data is deleted. 1 GB holds about 330,000 frames. File format: `rfpm/recorder.py`. Recording is off after a restart.

Drag the bars between panels to resize them (double-click a bar, or press RESET, to restore the default).
Sizes are remembered per browser.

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

There is no login: anyone on the network who can reach the port can change the meter's settings
and the recording limit, which can delete recorded data.
Use `--host 127.0.0.1` on untrusted networks.

## Protocol notes

See the docstring in `rfpm/meter.py`. Things the vendor's sheet does not say, found by testing the device:
the timebase command `K01`..`K18`, a minimum gap of about 0.25 s between commands, about 1.5 s after `A...`
while the device saves settings, and commands right after opening the port are ignored.

## Test

```sh
python3 -m unittest
```

## Packages

GitHub Actions (`.github/workflows/build.yml`) builds and smoke-tests both on every push and uploads them as artifacts of the run;
released ones are on the Releases page. They need no Python. Command-line options are the same as above.

- Windows: double-click `RFPowerMeter.exe`; it opens http://localhost:8080/ in the default browser.
- Linux x86_64 (glibc 2.35 or newer: Debian 12, Ubuntu 22.04): run it in a terminal, Ctrl+C stops it.
  The `dialout` group is needed as above.

```sh
chmod +x RFPowerMeter-x86_64.AppImage
./RFPowerMeter-x86_64.AppImage
```
