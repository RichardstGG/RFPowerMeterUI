# Development

Python 3.9+ and pyserial; the page is one static file without a build step.

| File | Content |
|---|---|
| `rfpm/meter.py` | Serial protocol (see its docstring) and connection |
| `rfpm/recorder.py` | Recording to disk (file format in its docstring) |
| `rfpm/server.py` | HTTP server, JSON API and event stream |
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

## Test

```sh
python3 -m unittest
```

## Packages

`packaging/licenses.py` collects the licenses of the bundled software; the build fails when a library is bundled that it does not cover.

`.github/workflows/build.yml` builds and smoke-tests the Windows exe and the Linux AppImage on every push and uploads them as artifacts of the run.
The AppImage is built on Ubuntu 22.04, so it needs glibc 2.35 or newer.
