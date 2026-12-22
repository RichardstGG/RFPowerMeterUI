# PyInstaller: one exe on Windows, a folder for the AppImage on Linux.
# PyInstaller takes all of Qt. Keep only what the window loads; some of the other modules are GPL only.
import os
import re
import sys

from PyInstaller.depend.bindepend import get_imports

ROOT = os.path.dirname(SPECPATH)
WINDOWS = sys.platform == "win32"
DROP = re.compile(r"/qml/|/qmltooling/|/platformthemes/|/printsupport/|/position/|/egldeviceintegrations/|/generic/|virtualkeyboard|libqeglfs|libqlinuxfb|libqvnc|libqvkkhr"
                  r"|/translations/(?!qtwebengine_locales/en-US)|devtools_resources", re.I)
LOADED_AT_RUN_TIME = re.compile(r"libpython|libsoftokn3|libfreebl|libnssckbi|libnssdbm3")  # no other file refers to them
# The graphics driver of the user's system needs its own, often newer, versions of these. Every desktop has them.
FROM_SYSTEM = re.compile(r"/(libstdc\+\+|libgcc_s|libgbm|libX11|libX11-xcb|libxcb|libexpat)\.so\.\d+$")
GPL_ONLY = re.compile(r"Qt6?(Charts|DataVis|Graphs|Quick3D|VirtualKeyboard|WaylandCompositor|QuickTimeline|NetworkAuth|Lottie)")


def is_library(dest):
    """A library that is only needed if another file refers to it. The rest are extension modules and plugins."""
    name = os.path.basename(dest)
    if WINDOWS:
        return name.lower().startswith("qt6") and name.lower().endswith(".dll")
    return name.startswith("lib") and ".so" in name and "/plugins/" not in dest and not LOADED_AT_RUN_TIME.match(name)


def used(binaries):
    libraries = {}
    for entry in binaries:
        if is_library(entry[0].replace("\\", "/")):
            libraries.setdefault(os.path.basename(entry[0]).lower(), []).append(entry)
    todo = [e for e in binaries if not is_library(e[0].replace("\\", "/"))]
    keep = []
    while todo:
        entry = todo.pop()
        keep.append(entry)
        if entry[2] != "SYMLINK":
            for name, _ in get_imports(entry[1]):
                todo += libraries.pop(os.path.basename(name).lower(), [])
    return keep


a = Analysis([os.path.join(ROOT, "rfpm", "__main__.py")], pathex=[ROOT],
             datas=[(os.path.join(ROOT, "rfpm", "static"), "rfpm/static")],
             excludes=["tkinter", "PySide6.QtQuickWidgets"])
a.binaries = used([e for e in a.binaries if not DROP.search("/" + e[0].replace("\\", "/")) and not FROM_SYSTEM.search("/" + e[0])])
names = {os.path.basename(e[0]) for e in a.binaries}
# PyInstaller lists links to the libraries, and on Linux some libraries, among the data files
a.datas = [e for e in a.datas if not DROP.search("/" + e[0].replace("\\", "/"))
           and not (e[2] == "SYMLINK" and os.path.basename(e[0]) not in names)]
bad = [e[0] for e in a.binaries + a.datas if GPL_ONLY.search(e[0])]
if bad:
    raise SystemExit("GPL-only Qt modules in the package: %s" % bad)

pyz = PYZ(a.pure)
if WINDOWS:
    # The console is for --headless; it is hidden when the program was started with a double-click.
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, name="RFPowerMeter", console=True, hide_console="hide-early")
else:
    exe = EXE(pyz, a.scripts, exclude_binaries=True, name="RFPowerMeter", console=True)
    COLLECT(exe, a.binaries, a.datas, name="RFPowerMeter")
