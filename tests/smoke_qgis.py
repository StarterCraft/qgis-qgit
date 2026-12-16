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
if sys.platform == "win32":
    # offscreen Qt maps the default "Sans Serif" to a font with wrong glyphs: name a real one
    from qgis.PyQt.QtGui import QFont  # noqa: E402
    app.setFont(QFont("Segoe UI", 9))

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
check(plugin.panel.pages.currentIndex() == PAGE_REPO, "the panel shows the repository")
check(iface.bar.currentItem() is not None, "a not-ready action leaves a message")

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

# ---- the history graph ------------------------------------------------------------ #
import time  # noqa: E402

from qgit.core.repo import Repo  # noqa: E402
from qgit.ui.history_view import COL_MESSAGE  # noqa: E402

AUTHORS = {"vg": ("Владислав Голубев", "vladislav@example.com"), "sd": ("Степан Дубровский", "stepan@example.com"),
           "mk": ("Михаил Кузнецов", "mikhail@example.com")}
clock = [1733300000]


def run_git(cwd, *args, who="vg"):
    name, email = AUTHORS[who]
    clock[0] += 1800
    env = dict(os.environ, GIT_AUTHOR_NAME=name, GIT_AUTHOR_EMAIL=email, GIT_COMMITTER_NAME=name,
               GIT_COMMITTER_EMAIL=email, GIT_AUTHOR_DATE="{} +0300".format(clock[0]),
               GIT_COMMITTER_DATE="{} +0300".format(clock[0]))
    return subprocess.run([find_git(), "-c", "init.defaultBranch=master", "-c", "core.autocrlf=false"] + list(args),
                          cwd=cwd, env=env, capture_output=True, check=True).stdout.decode("utf-8").strip()


def commit(cwd, message, who="vg", name=None):
    path = os.path.join(cwd, name or "{}.txt".format(who))
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(message + "\n")
    run_git(cwd, "add", "-A", who=who)
    run_git(cwd, "commit", "-q", "-m", message, who=who)


remote = os.path.join(tmp, "origin.git")
mine = os.path.join(tmp, "история")
theirs = os.path.join(tmp, "коллега")
run_git(tmp, "init", "-q", "--bare", remote)
run_git(tmp, "clone", "-q", remote, mine)
commit(mine, "йоу йоу карты", "sd")
run_git(mine, "push", "-q", "-u", "origin", "master")
run_git(tmp, "clone", "-q", remote, theirs)
run_git(mine, "switch", "-q", "-c", "ландшафт")
commit(mine, "Полное обновление ландшафта", "mk", "landscape.txt")
run_git(mine, "switch", "-q", "master")
commit(mine, "Актуализация данных о рабочих местах", "vg")
run_git(mine, "merge", "-q", "--no-ff", "-m", "Merge branch 'ландшафт'", "ландшафт")
commit(theirs, "Подсчитан генплан", "sd")
run_git(theirs, "push", "-q")
run_git(mine, "fetch", "-q")
run_git(mine, "merge", "-q", "--no-ff", "-m", "Merge remote-tracking branch 'origin/master'", "origin/master")
run_git(mine, "push", "-q")
run_git(mine, "tag", "v0.1")
run_git(mine, "switch", "-q", "-c", "эксперимент", "HEAD~1")
commit(mine, "Пробная тема карты", "mk", "theme.txt")
run_git(mine, "switch", "-q", "master")
for message, who in (("Карты обоснования ячеек", "sd"), ("удалил жд из ячеек", "sd"),
                     ("Карты для типичных ячеек", "vg"), ("Исправление отображения СИ", "vg")):
    commit(mine, message, who)
run_git(mine, "push", "-q")
commit(mine, "Строительное использование", "vg")
commit(mine, "Стили строительного использования", "vg")

panel = plugin.panel
panel.setFloating(True)
panel.resize(1250, 640)
panel.show()
panel.set_repo(Repo(mine))
app.processEvents()
model = panel.history.model()
subjects = [row.commit.subject for row in model.rows]
check(len(model.rows) == 13 and model.error is None, "history: {} commits {}".format(len(model.rows), model.error))
check(model.rows[0].commit.subject == "Стили строительного использования" and model.rows[0].lane == 0,
      "HEAD on top, lane 0")
check(all(row.lane == 0 for row in model.rows if row.on_head_line), "the HEAD line is straight in lane 0")
check(model.lanes >= 2, "branches use more lanes: {}".format(model.lanes))
check(panel.branch_button.text() == "master" and "↑2" in panel.sync_label.text(),
      "toolbar: {!r} {!r}".format(panel.branch_button.text(), panel.sync_label.text()))
check(not panel.history.compact, "wide layout when wide")
panel.history.setCurrentIndex(model.index_of(model.rows[2].commit.sha))
app.processEvents()
check(panel.details.files.topLevelItemCount() == 1 and
      panel.details.message.toPlainText() == "Исправление отображения СИ", "details of the selected commit")
shot(panel, "graph-wide")

panel.resize(400, 720)
app.processEvents()
check(panel.history.compact, "compact layout when narrow")
shot(panel, "graph-compact")

# a new commit outside QGIS: the watcher refreshes the panel
commit(mine, "Определение слоя строительного использования", "vg")
deadline = time.time() + 5
while time.time() < deadline and len(model.rows) < 14:
    app.processEvents()
    time.sleep(0.05)
check(len(model.rows) == 14 and model.rows[0].commit.subject.startswith("Определение"),
      "a commit made elsewhere shows up by itself")
check(panel.history.currentIndex().isValid() and
      panel.history.model().row_at(panel.history.currentIndex()).commit.subject == "Исправление отображения СИ",
      "the selection is kept after a refresh")
shot(panel, "graph-compact-refreshed")
panel.history.setCurrentIndex(panel.history.model().index(0, COL_MESSAGE))
panel.hide()
commit(mine, "Пока панель скрыта", "vg")
time.sleep(0.6)
app.processEvents()
check(len(model.rows) == 14, "a hidden panel does not run git")
panel.show()
deadline = time.time() + 2
while time.time() < deadline and len(model.rows) < 15:
    app.processEvents()
    time.sleep(0.05)
check(len(model.rows) == 15, "shown again, it catches up")

# many parallel branches in a narrow panel: the graph is squeezed, the messages keep their room
from qgit.ui import painting  # noqa: E402
from qgit.ui.history_view import COL_GRAPH, GRAPH_SHARE_COMPACT  # noqa: E402

branchy = os.path.join(tmp, "много-веток")
run_git(tmp, "init", "-q", branchy)
commit(branchy, "Начало", "vg")
for number in range(12):
    run_git(branchy, "switch", "-q", "-c", "участник-{}".format(number), "master")
    commit(branchy, "Работа участника {}".format(number), ("sd", "mk")[number % 2], "work{}.txt".format(number))
run_git(branchy, "switch", "-q", "master")
for number in range(12):
    run_git(branchy, "merge", "-q", "--no-ff", "-m", "Слияние участника {}".format(number), "участник-{}".format(number))
panel.resize(340, 640)
panel.set_repo(Repo(branchy))
app.processEvents()
view = panel.history
viewport_width = view.viewport().width()
widest = view.metrics().width(view.model().lanes)
check(view.compact and view.model().lanes >= 10, "narrow with {} lanes".format(view.model().lanes))
check(view.isColumnHidden(COL_GRAPH) and view.header().sectionSize(COL_MESSAGE) >= viewport_width - 2,
      "compact: the graph is drawn in the message cell")
check(widest <= viewport_width * GRAPH_SHARE_COMPACT + 1 and view.metrics().lane_width < painting.COMPACT.lane_width,
      "graph squeezed: {} of {} px, lanes {:.1f} px".format(widest, viewport_width, view.metrics().lane_width))
check(painting.fit(painting.COMPACT, 30, 200).avatars is False, "nodes too small for an avatar are dots")
top_row = view.model().rows[0]
check(view.metrics().width(top_row.width) < widest / 2,
      "the text of a row follows its own lanes ({} lanes on top, {} at most)".format(top_row.width,
                                                                                  view.model().lanes))
view.scrollToBottom()
shot(panel, "graph-many-lanes-narrow")
panel.resize(1250, 640)
app.processEvents()
check(not view.compact and view.metrics().avatars, "widened: the wide layout with avatars again")
shot(panel, "graph-many-lanes-wide")

plugin.unload()
app.processEvents()
check(not iface.menu and not iface.registered, "unload removes the menu items and registrations")
check(window.findChild(QToolBar, "mGitToolBar") is None or not window.findChild(QToolBar, "mGitToolBar").isVisible(),
      "unload removes the toolbar")

app.exitQgis()
print("{} failure(s)".format(len(failures)))
sys.exit(1 if failures else 0)
