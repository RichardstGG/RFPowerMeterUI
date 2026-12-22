"""The program's own window: the page in Qt WebEngine (Chromium)."""
import os
import signal
import sys
from pathlib import Path

import shiboken6
from PySide6.QtCore import QObject, QStandardPaths, Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

TITLE = "RF Power Meter"


def sandbox_blocked():
    """True where Linux does not let Chromium build its sandbox (Ubuntu 24.04): it would refuse to start."""
    def read(name):
        try:
            return Path("/proc/sys/kernel", name).read_text().strip()
        except OSError:
            return None
    return sys.platform == "linux" and (
        os.geteuid() == 0 or read("apparmor_restrict_unprivileged_userns") == "1" or read("unprivileged_userns_clone") == "0")


class Page(QWebEnginePage):
    def javaScriptConfirm(self, origin, message):
        return QMessageBox.question(QApplication.activeWindow(), TITLE, message, QMessageBox.Ok | QMessageBox.Cancel) == QMessageBox.Ok


class Window(QWebEngineView):
    def __init__(self, profile, ask=False):
        super().__init__()
        self.ask, self.asked = ask, False
        self.setPage(Page(profile, self))
        self.page().newWindowRequested.connect(self.open_other)
        self.setWindowTitle(TITLE)
        self.resize(1280, 820)

    def open_other(self, request):  # the licenses
        self.other = Window(self.page().profile())
        request.openIn(self.other.page())
        self.other.show()

    def closeEvent(self, event):
        if not self.ask or self.asked:  # a second try closes the window even if the page hangs
            return event.accept()
        event.ignore()
        self.asked = True
        self.page().runJavaScript("window.mayClose ? mayClose() : true", self.answered)

    def answered(self, ok):
        self.asked = ok is not False
        if self.asked:
            self.close()


class Bridge(QObject):
    show = Signal()  # sent from a server thread, handled in the window's thread


def save_file(item):
    folder = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
    path, _ = QFileDialog.getSaveFileName(QApplication.activeWindow(), TITLE, os.path.join(folder, item.downloadFileName()))
    if path:
        item.setDownloadDirectory(os.path.dirname(path))
        item.setDownloadFileName(os.path.basename(path))
        item.accept()


def make_app():
    if sandbox_blocked():  # it only shows our own page
        os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("RFPowerMeter")
    app.setDesktopFileName("rfpowermeter")
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("static") / "icon.png")))
    return app


def show_error(text):
    app = make_app()  # noqa: F841 (must stay alive while the message is open)
    QMessageBox.critical(None, TITLE, text)


def run(url, desktop=None):
    """Shows the page until its window is closed. With desktop, this is the program's main window."""
    app = make_app()
    profile = QWebEngineProfile("rfpm")  # a name keeps the display settings between starts
    profile.setHttpCacheType(QWebEngineProfile.NoCache)
    profile.downloadRequested.connect(save_file)
    win = Window(profile, ask=desktop is not None)

    def to_front():
        win.setWindowState(win.windowState() & ~Qt.WindowMinimized)
        win.show()
        win.raise_()
        win.activateWindow()

    bridge = Bridge()
    bridge.show.connect(to_front)
    if desktop:
        desktop.show = bridge.show.emit
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    signal.signal(signal.SIGTERM, lambda *_: app.quit())
    timer = QTimer()  # Python only sees signals when it gets to run
    timer.timeout.connect(lambda: None)
    timer.start(300)
    win.load(url)
    win.show()
    app.exec()
    if desktop:
        desktop.show = None
    # Qt wants the pages gone before their profile
    for w in (getattr(win, "other", None), win):
        if w:
            shiboken6.delete(w)
