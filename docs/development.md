# Development

Python 3.9+ and pyserial, plus Qt WebEngine for the window; the page is one static file without a build step.

| File | Content |
|---|---|
| `rfpm/meter.py` | Serial protocol (see its docstring) and connection |
| `rfpm/recorder.py` | Recording to disk (file format in its docstring) |
| `rfpm/server.py` | Start, HTTP server, JSON API, event stream and network sharing |
| `rfpm/window.py` | The program's window (Qt WebEngine) |
| `rfpm/static/index.html` | The page |

## Protocol notes

The meter is an STM32 virtual COM port, USB ID `0483:5740`. Found by testing the device, not in the vendor's sheet:

- the timebase command `K01`..`K18`
- commands need a gap of about 0.25 s, and about 1.5 s after `A...` while the device saves settings
- commands right after opening the port are ignored
- at 500 KSa/s a frame of 500 samples (1 ms) arrives about every 150 ms

On Windows 10/11 the inbox USB serial driver works; the vendor's VCP driver is only needed on older versions.

## Recording

Files are in `~/rfpm-records`. 1 GB holds about 330,000 frames. Frames carry no time of their own: they are stamped when they arrive.
At 500 KSa/s, ranges under 500 ms are drawn from single samples, longer ones from the maximum and mean of each frame.

## Window and sharing

The window shows the page from a server on 127.0.0.1. Network sharing starts a second server on all interfaces, on its own port, and closes its connections when it is switched off.
`/api/share` and `/api/show` only answer a page of our own on this computer (address, `Host` and `Origin` are checked).
A second start asks the running program to show its window.

## Test

```sh
python3 -m unittest
```

## Packages

`packaging/RFPowerMeter.spec` leaves out the parts of Qt that the window does not load; some of them are GPL only and must not be in the packages.
`packaging/licenses.py` collects the licenses of the bundled software; the build fails when a system library has none.
When you change the version in `requirements-window.txt`, check that the license pages on doc.qt.io are for the same version.

`.github/workflows/build.yml` builds and smoke-tests the Windows exe and the Linux AppImage on every push and uploads them as artifacts of the run.
The AppImage is built on Ubuntu 22.04, so it needs glibc 2.35 or newer.
