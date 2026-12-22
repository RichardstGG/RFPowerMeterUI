"""Collect the licenses of everything in the packages into rfpm/static/licenses.txt. Run before PyInstaller."""
import platform
import sys
import sysconfig
from importlib.metadata import distribution
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).parent.parent
RAW = "https://raw.githubusercontent.com/"
APPIMAGE_RUNTIME = "20251108"  # same as in build.yml
# The shared libraries that PyInstaller takes from Ubuntu 22.04; build.yml checks that there are no others.
UBUNTU = ["libssl3", "libffi8", "libbz2-1.0", "liblzma5", "zlib1g"]


def fetch(path):
    with urlopen(RAW + path, timeout=30) as r:
        return r.read().decode()


def python_license():
    for folder in (sys.base_prefix, sysconfig.get_path("stdlib")):
        path = Path(folder, "LICENSE.txt")
        if path.exists():
            return path.read_text(encoding="utf-8", errors="replace")
    raise SystemExit("Python's LICENSE.txt not found")


pyinstaller = distribution("pyinstaller")
parts = [
    ("RFPowerMeter", (ROOT / "LICENSE").read_text(encoding="utf-8")),
    ("pySerial", fetch("pyserial/pyserial/v%s/LICENSE.txt" % distribution("pyserial").version)),
    ("Python", python_license()),
    ("Software included in Python", fetch("python/cpython/v%s/Doc/license.rst" % platform.python_version())),
    ("PyInstaller bootloader", next(f for f in pyinstaller.files if f.name == "COPYING.txt").read_text(encoding="utf-8")),
]
if sys.platform == "linux":
    parts.append(("AppImage runtime (source: https://github.com/AppImage/type2-runtime/tree/%s)" % APPIMAGE_RUNTIME,
                  fetch("AppImage/type2-runtime/%s/LICENSE" % APPIMAGE_RUNTIME)))
    parts += [(p + " (Ubuntu package)", Path("/usr/share/doc", p, "copyright").read_text(encoding="utf-8")) for p in UBUNTU]

line = "=" * 80
text = "This package contains the following software.\n\n" + "\n".join("- " + name for name, _ in parts) + "\n"
text += "".join("\n%s\n%s\n%s\n\n%s\n" % (line, name, line, body.strip()) for name, body in parts)
(ROOT / "rfpm/static/licenses.txt").write_text(text, encoding="utf-8")
print("%d licenses, %d bytes" % (len(parts), len(text)))
