r"""Smoke test inside QGIS: the plugin loads, its actions and panel work, it unloads cleanly.

    "C:\Program Files\QGIS 4.4.0\bin\python-qgis.bat" tests\smoke_qgis.py [screenshot folder]

Set QT_QPA_FONTDIR=C:/Windows/Fonts for readable text in the screenshots.
"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
SHOTS = sys.argv[1] if len(sys.argv) > 1 else None

from qgis.core import QgsApplication  # noqa: E402

app = QgsApplication([], True, tempfile.mkdtemp())
app.initQgis()

from qgis.PyQt.QtCore import QObject, pyqtSignal  # noqa: E402
from qgis.PyQt.QtWidgets import QMainWindow, QToolBar  # noqa: E402
from qgis.gui import QgsMessageBar  # noqa: E402

import qgit  # noqa: E402
from qgit.ui.qt import QAction  # noqa: E402

failures = []


def check(condition, message):
    print(("ok   " if condition else "FAIL ") + message)
    if not condition:
        failures.append(message)


def shot(widget, name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        widget.grab().save(os.path.join(SHOTS, name + ".png"))


class FakeIface(QObject):
    projectRead = pyqtSignal()
    newProjectCreated = pyqtSignal()
    initializationCompleted = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.window = QMainWindow()
        self.window.resize(1000, 700)
        self.bar = QgsMessageBar(self.window)
        self.menu = []
        self.registered = []

    def mainWindow(self):
        return self.window

    def messageBar(self):
        return self.bar

    def addPluginToMenu(self, _menu, action):
        self.menu.append(action)

    def removePluginMenu(self, _menu, action):
        self.menu.remove(action)

    def addToolBar(self, name):
        return self.window.addToolBar(name)

    def addDockWidget(self, area, dock):
        self.window.addDockWidget(area, dock)

    def removeDockWidget(self, dock):
        self.window.removeDockWidget(dock)

    def registerMainWindowAction(self, action, _shortcut):
        self.registered.append(action)
        return True

    def unregisterMainWindowAction(self, action):
        self.registered.remove(action)
        return True


EXPECTED = ["mActionGitPanel", "mActionGitPull", "mActionGitPush", "mActionGitCommit", "mActionGitSwitch",
            "mActionGitCheckout", "mActionGitSetRepoRoot", "mActionGitRepoConfig", "mActionGitPluginConfig"]

iface = FakeIface()
plugin = qgit.classFactory(iface)
plugin.initGui()
window = iface.mainWindow()

names = [action.objectName() for action in window.findChildren(QAction) if action.objectName().startswith("mActionGit")]
check(sorted(names) == sorted(EXPECTED), "actions by objectName {}".format(names))
check(all(not action.icon().isNull() for action in plugin.actions.values()), "every action has an icon")
check(len(iface.registered) == len(EXPECTED), "actions registered for shortcuts")
check(sum(1 for item in iface.menu if item.isSeparator()) == 3, "menu with 3 separators")
toolbar = window.findChild(QToolBar, "mGitToolBar")
check(toolbar is not None and len(toolbar.actions()) == 5, "toolbar mGitToolBar with 5 buttons")

panel_action = plugin.actions["mActionGitPanel"]
check(plugin.panel.isHidden() and not panel_action.isChecked(), "panel hidden at start")
window.show()
panel_action.trigger()
app.processEvents()
check(plugin.panel.isVisible() and panel_action.isChecked(), "panel action shows the panel")
shot(window, "panel")
panel_action.trigger()
app.processEvents()
check(not plugin.panel.isVisible() and not panel_action.isChecked(), "panel action hides the panel")

plugin.actions["mActionGitPull"].trigger()
app.processEvents()
check(iface.bar.currentItem() is not None, "a not-ready action leaves a message")

plugin.unload()
app.processEvents()
check(not iface.menu and not iface.registered, "unload removes the menu items and registrations")
check(window.findChild(QToolBar, "mGitToolBar") is None or not window.findChild(QToolBar, "mGitToolBar").isVisible(),
      "unload removes the toolbar")

app.exitQgis()
print("{} failure(s)".format(len(failures)))
sys.exit(1 if failures else 0)
