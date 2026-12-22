"""Collect the licenses of everything in the packages into rfpm/static/licenses.txt.

Windows: run before PyInstaller. Linux: run after it with the folder it made, which also gets the file.
"""
import html
import http.client
import platform
import re
import subprocess
import sys
import sysconfig
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import distribution
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).parent.parent
RAW = "https://raw.githubusercontent.com/"
APPIMAGE_RUNTIME = "20251108"  # same as in build.yml
QT_DOC = "https://doc.qt.io/"
# The Qt modules in the packages; see RFPowerMeter.spec
QT_MODULES = "qtcore|qtgui|qtnetwork|qtwidgets|qtdbus|qtsvg|qtqml|qtquick|qtopengl|qtprintsupport|qtpositioning|qtwebchannel|qtwaylandclient"


def fetch(path, site=RAW):
    for retry in (True, True, False):
        try:
            with urlopen(site + path, timeout=30) as r:
                return r.read().decode()
        except (OSError, http.client.HTTPException):  # the second when a download breaks off
            if not retry:
                raise


def qt_notices(folder, index, pattern):
    """The license pages of the third-party code in Qt that a page of the Qt documentation links to."""
    pages = sorted(set(re.findall(r'href="(%s)"' % pattern, fetch(folder + index, QT_DOC))))
    if len(pages) < 10:
        raise SystemExit("only %d license pages in %s" % (len(pages), index))
    with ThreadPoolExecutor(16) as pool:
        for page, text in zip(pages, pool.map(lambda p: fetch(folder + p, QT_DOC), pages)):
            title = re.search(r'<h1 class="title">(.*?)</h1>', text, re.S)
            body = text[title.end():]
            body = body[:body.index("<!-- @@@")] if "<!-- @@@" in body else body
            yield page, html.unescape(re.sub(r"<[^>]*>", "", title[1])), html.unescape(html.unescape(re.sub(r"<[^>]*>", "", body))).strip()  # some are escaped twice


def ubuntu_packages(folder):
    """The Ubuntu packages of the shared libraries that PyInstaller took from the system."""
    cache = dict(re.findall(r"^\s+(\S+) .*x86-64.* => (\S+)$", subprocess.run(
        ["/sbin/ldconfig", "-p"], capture_output=True, text=True, check=True).stdout, re.M))
    packages = set()
    for lib in sorted(p.name for p in Path(folder, "_internal").glob("lib*.so*")):
        if re.match("libpython|libpyside6|libshiboken6|libQt6|libicu", lib):
            continue
        path = Path(cache.get(lib) or "/usr/lib/x86_64-linux-gnu/nss/" + lib)
        for name in (path, path.resolve(), str(path).replace("/lib/", "/usr/lib/", 1), str(path.resolve()).replace("/usr/lib/", "/lib/", 1)):
            found = subprocess.run(["dpkg", "-S", str(name)], capture_output=True, text=True)
            if found.returncode == 0:
                packages.add(found.stdout.split(":")[0])
                break
        else:
            raise SystemExit("no Ubuntu package found for " + lib)
    return sorted(packages)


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
qt = distribution("PySide6-Essentials").version
parts += [
    ("Qt and Qt for Python %s (source: https://download.qt.io/official_releases/)" % qt,
     "Copyright (C) The Qt Company Ltd. and other contributors.\nUsed under the GNU Lesser General Public License version 3, "
     "which adds permissions to the GNU General Public License version 3. Both follow.\n"
     "The libraries are separate files, so you can replace them with your own build. "
     "On Windows, build the exe again with packaging/RFPowerMeter.spec from the source of RFPowerMeter."),
    ("GNU Lesser General Public License version 3", fetch("spdx/license-list-data/v3.25.0/text/LGPL-3.0-only.txt")),
    ("GNU General Public License version 3", fetch("spdx/license-list-data/v3.25.0/text/GPL-3.0-only.txt")),
]
for page, name, body in [*qt_notices("qt-6/", "licenses-used-in-qt.html", "(?:%s)-attribution-[^\"]+" % QT_MODULES),
                         *qt_notices("qtwebengine/", "qtwebengine-licensing.html", "qtwebengine-3rdparty-[^\"]+")]:
    parts.append((name + (" (in Qt WebEngine)" if page.startswith("qtwebengine") else " (in Qt)"), body))
if sys.platform == "linux":
    parts.append(("AppImage runtime (source: https://github.com/AppImage/type2-runtime/tree/%s)" % APPIMAGE_RUNTIME,
                  fetch("AppImage/type2-runtime/%s/LICENSE" % APPIMAGE_RUNTIME)))
    parts += [(p + " (Ubuntu package)", Path("/usr/share/doc", p, "copyright").read_text(encoding="utf-8")) for p in ubuntu_packages(sys.argv[1])]

line = "=" * 80
text = "This package contains the following software.\n\n" + "\n".join("- " + name for name, _ in parts) + "\n"
text += "".join("\n%s\n%s\n%s\n\n%s\n" % (line, name, line, body.strip()) for name, body in parts)
for folder in [ROOT, *(Path(a, "_internal") for a in sys.argv[1:])]:
    (folder / "rfpm/static/licenses.txt").write_text(text, encoding="utf-8")
print("%d licenses, %d bytes" % (len(parts), len(text)))
