<div align="center">

<img src="packaging/rfpowermeter.svg" width="96" alt="">

# RFPowerMeter

**See, measure and record RF power in your browser with the USB RF-Power-Meter-V5.0**

[![Release](https://img.shields.io/badge/download-latest_release-ff8c1a)](https://github.com/RichardstGG/RFPowerMeter/releases/latest)
![Platforms](https://img.shields.io/badge/platform-Windows%20%7C%20Linux-333)
[![Build](https://github.com/RichardstGG/RFPowerMeter/actions/workflows/build.yml/badge.svg?branch=main)](https://github.com/RichardstGG/RFPowerMeter/actions/workflows/build.yml)

English | [繁體中文](README.zh-TW.md)

[Features](#features) • [Installation](#installation) • [Quick start](#quick-start) • [FAQ](#faq)

</div>

![Live waveform of two pulses with markers, a sector and the calculated power](docs/images/live.png)

RFPowerMeter is an unofficial replacement for the software that comes with the RF-Power-Meter-V5.0.
Plug in the meter, start the program, and the readings open in your browser. Other devices on your network can open the same page.

## Features

- **Live waveform**: 10 us to 500 ms per division, with trigger, adjustable scale and position
- **Real power behind an attenuator**: enter the attenuator and feeder loss, read the result in dBm and W, mW, uW or nW
- **Markers and sectors**: measure the time between two points, or find the peak power within a range
- **Recording**: save hours or days of data to disk, scroll back through it and zoom in to 100 us
- **Size limit**: choose 100 KB to 10 GB; the oldest data is deleted first
- **CSV export** of the curve on screen
- **Your layout**: drag the bars between panels to resize them
- **English and Traditional Chinese**: switch with the button in the top right corner

### Look back at what happened

Press **REC** and the main chart shows the recording. Sectors find the peak of each transmission for you.

![Five-minute recording with three transmissions and the peak of two sectors](docs/images/record.png)

<sub>The screenshots show simulated signals.</sub>

### Example: the meter on a Raspberry Pi, the screen on your desk

Leave a Raspberry Pi with the meter next to the transmitter, and watch the power from any computer, tablet or phone on the same network.

```mermaid
flowchart LR
  TX[Transmitter] --> ATT[Attenuator] --> M[RF power meter]
  M -- USB --> PI[Raspberry Pi<br>runs RFPowerMeter]
  PI -- your network --> PC[Browser on your computer]
```

On the Raspberry Pi (the AppImage does not run on it, so use the source):

```sh
sudo apt install git python3-serial
git clone https://github.com/RichardstGG/RFPowerMeter.git
cd RFPowerMeter
python3 -m rfpm --no-browser
```

On your computer, open `http://raspberrypi.local:8080/`. If the name does not work, use the IP address that `hostname -I` shows on the Pi.

- Recordings are saved on the Raspberry Pi, so they continue when you close the browser. Choose a limit that fits its SD card.
- To keep it running after you close an SSH session, start it with `nohup python3 -m rfpm --no-browser &`.
- There is no password; use it only on a network you trust.

## Installation

### Windows 10 / 11

1. Download `RFPowerMeter-…-windows-x64.exe` from the [latest release](https://github.com/RichardstGG/RFPowerMeter/releases/latest).
2. Double-click it. If SmartScreen warns about an unknown publisher (the file is not signed), choose **More info → Run anyway**.
3. If the firewall asks, allow private networks only if you want to open the page from other devices.

### Linux (x86_64)

For Debian 12, Ubuntu 22.04 and newer.

1. Allow your user to use serial devices. Do this once, then log out and back in:

   ```sh
   sudo usermod -aG dialout $USER
   ```

2. Download `RFPowerMeter-…-linux-x86_64.AppImage` from the [latest release](https://github.com/RichardstGG/RFPowerMeter/releases/latest) and run it in a terminal:

   ```sh
   chmod +x RFPowerMeter-*.AppImage
   ./RFPowerMeter-*.AppImage
   ```

   Press `Ctrl+C` to stop it.

<details>
<summary><b>Run from source</b> (Python 3.9 or newer)</summary>

```sh
git clone https://github.com/RichardstGG/RFPowerMeter.git
cd RFPowerMeter
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m rfpm
```

On Windows:

```bat
py -m pip install -r requirements.txt
py -m rfpm
```

</details>

## Quick start

> [!WARNING]
> Do not exceed the maximum input power of your meter. Use a suitable attenuator when you measure a transmitter.

1. Plug in the meter and start RFPowerMeter. Your browser opens <http://localhost:8080/>.
2. Under **Data Set**, enter the frequency of your signal and press **Send**.
3. If there is an attenuator or a long cable before the meter, enter the losses above **Calc Power**.
4. Read the power, or press **REC** to start recording.

| To do this | Do that |
|---|---|
| Freeze the chart | **STOP**; **RUN** continues |
| Measure between two points | **+ Marker**, then drag the lines on the chart |
| Find the peak in a range | **+ Sector**, then drag its edges |
| Go back in a recording | Mouse wheel on the chart, or the slider below it |
| Zoom a recording | **Time scale** in the Record panel |
| Reset max and min | **CLEAR** |

<details>
<summary><b>Command-line options</b></summary>

| Option | Meaning |
|---|---|
| `--host 127.0.0.1` | Allow this computer only |
| `--port 9000` | Use this port instead of the first free one from 8080 |
| `--serial COM5` | Choose the serial port instead of finding the meter automatically |
| `--no-browser` | Do not open the browser |

</details>

## FAQ

<details>
<summary><b>The meter is not found</b></summary>

Check the cable, press **Refresh**, choose the port marked "Power Meter" and press **Connect**.
On Linux, "Permission denied" means that your user is not in the `dialout` group yet, or that you have not logged in again since.

</details>

<details>
<summary><b>How do I stop it? I started the AppImage with a double-click</b></summary>

Started that way it runs in the background without a window. Run `pkill -f 'RFPowerMeter.*AppImage'` in a terminal to stop it.
If you closed the page, double-click the AppImage again: it opens the page of the one that is already running.

</details>

<details>
<summary><b>Can I open it from my phone or another computer?</b></summary>

Yes: open `http://<IP of the computer with the meter>:8080/` on the same network.
There is no password. Anyone who can open the page can change the settings of the meter and the recording limit, and lowering the limit can delete recorded data.
On a network you do not trust, start it with `--host 127.0.0.1`.

</details>

<details>
<summary><b>Why does a recording have dashed lines or miss short pulses?</b></summary>

At the highest sample rate the meter sends 1 ms of data only about every 150 ms. Nothing is received in between.
Dashed lines mark those times. From 500 ms up, the points are joined with a solid line.

</details>

<details>
<summary><b>Does a sector show the frequency of the peak?</b></summary>

No. The meter measures power over time, not frequency. The frequency under **Data Set** is a setting that you enter, not a measurement.

</details>

<details>
<summary><b>Where are my recordings?</b></summary>

In the folder `rfpm-records` in your home folder, on the computer with the meter. To use the data in a spreadsheet, export the part on screen as CSV.
Recording does not start again by itself after a restart; press **REC**.

</details>

<details>
<summary><b>What has been tested?</b></summary>

Linux with a real meter, from source and as AppImage. The Windows program is tested automatically, but not yet with a real meter.
The Raspberry Pi setup has not been tried on a real Pi yet.
[Reports](https://github.com/RichardstGG/RFPowerMeter/issues) are welcome.

</details>

## Development

Protocol, recording format, tests and packaging: [docs/development.md](docs/development.md).
Bug reports and ideas: [Issues](https://github.com/RichardstGG/RFPowerMeter/issues).

## License

Copyright 2026 RichardstGG. Licensed under the [Apache License 2.0](LICENSE).
The downloads also contain other software, such as Python and pySerial; its licenses are under **Licenses** in the top right corner of the page.
