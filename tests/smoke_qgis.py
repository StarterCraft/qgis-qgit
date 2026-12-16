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

# ---- the repository of the project --------------------------------------------- #
import subprocess  # noqa: E402

import qgit.plugin  # noqa: E402
from qgis.core import QgsProject  # noqa: E402
from qgit.core import discovery  # noqa: E402
from qgit.core.git import find_git  # noqa: E402
from qgit.ui.panel import PAGE_NO_REPO, PAGE_REPO  # noqa: E402

asked = []
answer = {"folder": ""}


def fake_dialog(_parent, title, start):
    asked.append(start)
    return answer["folder"]


qgit.plugin.QFileDialog.getExistingDirectory = staticmethod(fake_dialog)
qgit.plugin.QMessageBox.warning = staticmethod(lambda *args: None)


def stored():
    return QgsProject.instance().readEntry(discovery.PROJECT_SCOPE, discovery.PROJECT_KEY, "")[0]


tmp = tempfile.mkdtemp(prefix="qgit-smoke-")
repo_dir = os.path.join(tmp, "репозиторий")
project_dir = os.path.join(repo_dir, "проекты")
os.makedirs(project_dir)
subprocess.run([find_git(), "-c", "init.defaultBranch=master", "init", "-q", repo_dir], check=True)
outside_dir = os.path.join(tmp, "вне")
os.makedirs(outside_dir)

# a new project, never saved: nothing happens until a command; then the user is asked (and cancels)
QgsProject.instance().clear()
iface.newProjectCreated.emit()
check(plugin.repo is None and plugin.panel.pages.currentIndex() == PAGE_NO_REPO and not asked,
      "a project without a root: nothing happens")
plugin.actions["mActionGitPull"].trigger()
check(len(asked) == 1 and plugin.repo is None and stored() == "", "unsaved project: asks, cancel keeps nothing")

# a project saved inside the repository: found by itself, kept relative to the project
project_path = os.path.join(project_dir, "город.qgs")
QgsProject.instance().write(project_path)
iface.projectRead.emit()
check(plugin.repo is None and len(asked) == 1, "opening a project without a root does not look for it")
plugin.actions["mActionGitPull"].trigger()
app.processEvents()
check(plugin.repo is not None and os.path.normcase(plugin.repo.root) == os.path.normcase(repo_dir),
      "the root is found above the project home")
check(len(asked) == 1, "found without asking")
check(stored() == "..", "kept in the project relative to it: {!r}".format(stored()))
check(plugin.panel.pages.currentIndex() == PAGE_REPO and plugin.panel.branch_label.text().startswith("master"),
      "the panel shows the repository: {!r}".format(plugin.panel.branch_label.text()))
check(iface.bar.currentItem() is not None, "a not-ready action leaves a message")
shot(window, "panel-repo") if plugin.panel.isVisible() else None

# reopened: the kept root is used at once, without a command
QgsProject.instance().write(project_path)
QgsProject.instance().clear()
iface.newProjectCreated.emit()
check(plugin.repo is None, "a new project forgets the repository")
QgsProject.instance().read(project_path)
iface.projectRead.emit()
check(plugin.repo is not None and len(asked) == 1, "a reopened project uses its root at once")

# a project outside any repository: asked; a folder inside the repository is enough
outside_project = os.path.join(outside_dir, "карта.qgs")
QgsProject.instance().clear()
QgsProject.instance().write(outside_project)
iface.projectRead.emit()
answer["folder"] = project_dir
plugin.actions["mActionGitPush"].trigger()
check(len(asked) == 2 and plugin.repo is not None and os.path.normcase(plugin.repo.root) == os.path.normcase(repo_dir),
      "outside a repository: asked, the folder above the answer is used")
check(stored() == "../репозиторий", "kept relative to the project: {!r}".format(stored()))

# set by hand: a folder without a repository changes nothing
answer["folder"] = outside_dir
plugin.actions["mActionGitSetRepoRoot"].trigger()
check(len(asked) == 3 and plugin.repo is not None and stored() == "../репозиторий",
      "a folder without a repository is refused")
plugin.actions["mActionGitPluginConfig"].trigger()
check(len(asked) == 3, "plugin settings do not need a repository")

plugin.unload()
app.processEvents()
check(not iface.menu and not iface.registered, "unload removes the menu items and registrations")
check(window.findChild(QToolBar, "mGitToolBar") is None or not window.findChild(QToolBar, "mGitToolBar").isVisible(),
      "unload removes the toolbar")

app.exitQgis()
print("{} failure(s)".format(len(failures)))
sys.exit(1 if failures else 0)
