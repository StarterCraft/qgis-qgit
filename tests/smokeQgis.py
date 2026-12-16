r'''Smoke test inside QGIS: the plugin loads, its actions and panel work, it unloads cleanly.

    "C:\Program Files\QGIS 4.4.0\bin\python-qgis.bat" tests\smokeQgis.py [screenshot folder]

Set QT_QPA_FONTDIR=C:/Windows/Fonts for readable text in the screenshots.
'''
import os
import sys
import tempfile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT: str = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
SHOTS: str | None = sys.argv[1] if (len(sys.argv) > 1) else None

from qgis.core import QgsApplication  # noqa: E402

app: QgsApplication = QgsApplication([], True, tempfile.mkdtemp())
app.initQgis()
if (sys.platform == 'win32'):
    # offscreen Qt maps the default "Sans Serif" to a font with wrong glyphs: name a real one
    from qgis.PyQt.QtGui import QFont  # noqa: E402
    app.setFont(QFont('Segoe UI', 9))

from qgis.gui import QgsMessageBar  # noqa: E402
from qgis.PyQt.QtCore import QObject, Qt, pyqtSignal  # noqa: E402
from qgis.PyQt.QtWidgets import QDockWidget, QMainWindow, QToolBar, QWidget  # noqa: E402

import qgit  # noqa: E402
from qgit.plugin import QGitPlugin  # noqa: E402
from qgit.ui.qt import QAction  # noqa: E402

failures: list[str] = []


def check(condition: bool, message: str) -> None:
    print(('ok   ' if (condition) else 'FAIL ') + message)
    if (not condition): failures.append(message)


def shot(widget: QWidget, name: str) -> None:
    if (SHOTS):
        os.makedirs(SHOTS, exist_ok = True)
        widget.grab().save(os.path.join(SHOTS, name + '.png'))


class FakeIface(QObject):
    projectRead: pyqtSignal = pyqtSignal()
    newProjectCreated: pyqtSignal = pyqtSignal()
    initializationCompleted: pyqtSignal = pyqtSignal()

    def __init__(self) -> None:
        super().__init__()
        self.window: QMainWindow = QMainWindow()
        self.window.resize(1000, 700)
        self.bar: QgsMessageBar = QgsMessageBar(self.window)
        self.menu: list[QAction] = []
        self.registered: list[QAction] = []

    def mainWindow(self) -> QMainWindow: return self.window

    def messageBar(self) -> QgsMessageBar: return self.bar

    def addPluginToMenu(self, _menu: str, action: QAction) -> None: self.menu.append(action)

    def removePluginMenu(self, _menu: str, action: QAction) -> None: self.menu.remove(action)

    def addToolBar(self, name: str) -> QToolBar: return self.window.addToolBar(name)

    def addDockWidget(self, area: Qt.DockWidgetArea, dock: QDockWidget) -> None: self.window.addDockWidget(area, dock)

    def removeDockWidget(self, dock: QDockWidget) -> None: self.window.removeDockWidget(dock)

    def registerMainWindowAction(self, action: QAction, _shortcut: str) -> bool:
        self.registered.append(action)
        return True

    def unregisterMainWindowAction(self, action: QAction) -> bool:
        self.registered.remove(action)
        return True


EXPECTED: list[str] = ['mActionGitPanel', 'mActionGitPull', 'mActionGitPush', 'mActionGitCommit', 'mActionGitSwitch',
                       'mActionGitCheckout', 'mActionGitSetRepoRoot', 'mActionGitRepoConfig', 'mActionGitPluginConfig']

iface: FakeIface = FakeIface()
plugin: QGitPlugin = qgit.classFactory(iface)
plugin.initGui()
assert plugin.panel is not None
window: QMainWindow = iface.mainWindow()

names: list[str] = [action.objectName() for action in window.findChildren(QAction)
                    if (action.objectName().startswith('mActionGit'))]
check(sorted(names) == sorted(EXPECTED), 'actions by objectName {}'.format(names))
check(all(not action.icon().isNull() for action in plugin.actions.values()), 'every action has an icon')
check(len(iface.registered) == len(EXPECTED), 'actions registered for shortcuts')
check(sum(1 for item in iface.menu if (item.isSeparator())) == 3, 'menu with 3 separators')
toolbar: QToolBar | None = window.findChild(QToolBar, 'mGitToolBar')
check(toolbar is not None and len(toolbar.actions()) == 5, 'toolbar mGitToolBar with 5 buttons')

panelAction: QAction = plugin.actions['mActionGitPanel']
check(plugin.panel.isHidden() and not panelAction.isChecked(), 'panel hidden at start')
window.show()
panelAction.trigger()
app.processEvents()
check(plugin.panel.isVisible() and panelAction.isChecked(), 'panel action shows the panel')
shot(window, 'panel')
panelAction.trigger()
app.processEvents()
check(not plugin.panel.isVisible() and not panelAction.isChecked(), 'panel action hides the panel')

# ---- the repository of the project --------------------------------------------- #
import subprocess  # noqa: E402

import qgit.plugin  # noqa: E402
from qgis.core import QgsProject  # noqa: E402
from qgit.core import discovery  # noqa: E402
from qgit.core.git import findGit  # noqa: E402
from qgit.ui.panel import PAGE_NO_REPO, PAGE_REPO  # noqa: E402

GIT: str | None = findGit()
assert GIT is not None
asked: list[str] = []
answer: dict[str, str] = {'folder': ''}


def fakeDialog(_parent: QWidget, _title: str, start: str) -> str:
    asked.append(start)
    return answer['folder']


def fakeWarning(*_args: object) -> None: pass


qgit.plugin.QFileDialog.getExistingDirectory = staticmethod(fakeDialog)
qgit.plugin.QMessageBox.warning = staticmethod(fakeWarning)


def stored() -> str: return QgsProject.instance().readEntry(discovery.PROJECT_SCOPE, discovery.PROJECT_KEY, '')[0]


def sameFolder(first: str | None, second: str) -> bool:
    return first is not None and os.path.normcase(first) == os.path.normcase(second)


tmp: str = tempfile.mkdtemp(prefix = 'qgit-smoke-')
repoDir: str = os.path.join(tmp, 'репозиторий')
projectDir: str = os.path.join(repoDir, 'проекты')
os.makedirs(projectDir)
subprocess.run([GIT, '-c', 'init.defaultBranch=master', 'init', '-q', repoDir], check = True)
outsideDir: str = os.path.join(tmp, 'вне')
os.makedirs(outsideDir)

# a new project, never saved: nothing happens until a command; then the user is asked (and cancels)
QgsProject.instance().clear()
iface.newProjectCreated.emit()
check(plugin.repo is None and plugin.panel.pages.currentIndex() == PAGE_NO_REPO and not asked,
      'a project without a root: nothing happens')
plugin.actions['mActionGitPull'].trigger()
check(len(asked) == 1 and plugin.repo is None and stored() == '', 'unsaved project: asks, cancel keeps nothing')

# a project saved inside the repository: found by itself, kept relative to the project
projectPath: str = os.path.join(projectDir, 'город.qgs')
QgsProject.instance().write(projectPath)
iface.projectRead.emit()
check(plugin.repo is None and len(asked) == 1, 'opening a project without a root does not look for it')
plugin.actions['mActionGitPull'].trigger()
app.processEvents()
check(plugin.repo is not None and sameFolder(plugin.repo.root, repoDir), 'the root is found above the project home')
check(len(asked) == 1, 'found without asking')
check(stored() == '..', 'kept in the project relative to it: {!r}'.format(stored()))
check(plugin.panel.pages.currentIndex() == PAGE_REPO, 'the panel shows the repository')
check(iface.bar.currentItem() is not None, 'a not-ready action leaves a message')

# reopened: the kept root is used at once, without a command
QgsProject.instance().write(projectPath)
QgsProject.instance().clear()
iface.newProjectCreated.emit()
check(plugin.repo is None, 'a new project forgets the repository')
QgsProject.instance().read(projectPath)
iface.projectRead.emit()
check(plugin.repo is not None and len(asked) == 1, 'a reopened project uses its root at once')

# a project outside any repository: asked; a folder inside the repository is enough
outsideProject: str = os.path.join(outsideDir, 'карта.qgs')
QgsProject.instance().clear()
QgsProject.instance().write(outsideProject)
iface.projectRead.emit()
answer['folder'] = projectDir
plugin.actions['mActionGitPush'].trigger()
check(len(asked) == 2 and plugin.repo is not None and sameFolder(plugin.repo.root, repoDir),
      'outside a repository: asked, the folder above the answer is used')
check(stored() == '../репозиторий', 'kept relative to the project: {!r}'.format(stored()))

# set by hand: a folder without a repository changes nothing
answer['folder'] = outsideDir
plugin.actions['mActionGitSetRepoRoot'].trigger()
check(len(asked) == 3 and plugin.repo is not None and stored() == '../репозиторий',
      'a folder without a repository is refused')
plugin.actions['mActionGitPluginConfig'].trigger()
check(len(asked) == 3, 'plugin settings do not need a repository')

# ---- the history graph ------------------------------------------------------------ #
import time  # noqa: E402

from qgit.core.graph import Row  # noqa: E402
from qgit.core.repo import Repo  # noqa: E402
from qgit.ui.historyView import COL_MESSAGE, HistoryModel  # noqa: E402
from qgit.ui.panel import VersionControlPanel  # noqa: E402

AUTHORS: dict[str, tuple[str, str]] = {'vg': ('Владислав Голубев', 'vladislav@example.com'),
                                       'sd': ('Степан Дубровский', 'stepan@example.com'),
                                       'mk': ('Михаил Кузнецов', 'mikhail@example.com')}
clock: list[int] = [1733300000]


def runGit(cwd: str, *args: str, who: str = 'vg') -> str:
    name: str
    email: str
    name, email = AUTHORS[who]
    clock[0] += 1800
    env: dict[str, str] = dict(os.environ, GIT_AUTHOR_NAME = name, GIT_AUTHOR_EMAIL = email, GIT_COMMITTER_NAME = name,
                               GIT_COMMITTER_EMAIL = email, GIT_AUTHOR_DATE = '{} +0300'.format(clock[0]),
                               GIT_COMMITTER_DATE = '{} +0300'.format(clock[0]))
    command: list[str] = [str(GIT), '-c', 'init.defaultBranch=master', '-c', 'core.autocrlf=false'] + list(args)
    return subprocess.run(command, cwd = cwd, env = env, capture_output = True,
                          check = True).stdout.decode('utf-8').strip()


def commit(cwd: str, message: str, who: str = 'vg', name: str | None = None) -> None:
    path: str = os.path.join(cwd, name or '{}.txt'.format(who))
    with open(path, 'a', encoding = 'utf-8') as handle: handle.write(message + '\n')
    runGit(cwd, 'add', '-A', who = who)
    runGit(cwd, 'commit', '-q', '-m', message, who = who)


def waitForRows(model: HistoryModel, count: int, seconds: float) -> None:
    deadline: float = time.time() + seconds
    while (time.time() < deadline and len(model.rows) < count):
        app.processEvents()
        time.sleep(0.05)


remote: str = os.path.join(tmp, 'origin.git')
mine: str = os.path.join(tmp, 'история')
theirs: str = os.path.join(tmp, 'коллега')
runGit(tmp, 'init', '-q', '--bare', remote)
runGit(tmp, 'clone', '-q', remote, mine)
commit(mine, 'йоу йоу карты', 'sd')
runGit(mine, 'push', '-q', '-u', 'origin', 'master')
runGit(tmp, 'clone', '-q', remote, theirs)
runGit(mine, 'switch', '-q', '-c', 'ландшафт')
commit(mine, 'Полное обновление ландшафта', 'mk', 'landscape.txt')
runGit(mine, 'switch', '-q', 'master')
commit(mine, 'Актуализация данных о рабочих местах', 'vg')
runGit(mine, 'merge', '-q', '--no-ff', '-m', "Merge branch 'ландшафт'", 'ландшафт')
commit(theirs, 'Подсчитан генплан', 'sd')
runGit(theirs, 'push', '-q')
runGit(mine, 'fetch', '-q')
runGit(mine, 'merge', '-q', '--no-ff', '-m', "Merge remote-tracking branch 'origin/master'", 'origin/master')
runGit(mine, 'push', '-q')
runGit(mine, 'tag', 'v0.1')
runGit(mine, 'switch', '-q', '-c', 'эксперимент', 'HEAD~1')
commit(mine, 'Пробная тема карты', 'mk', 'theme.txt')
runGit(mine, 'switch', '-q', 'master')
for message, who in (('Карты обоснования ячеек', 'sd'), ('удалил жд из ячеек', 'sd'),
                     ('Карты для типичных ячеек', 'vg'), ('Исправление отображения СИ', 'vg')):
    commit(mine, message, who)
runGit(mine, 'push', '-q')
commit(mine, 'Строительное использование', 'vg')
commit(mine, 'Стили строительного использования', 'vg')

panel: VersionControlPanel = plugin.panel
panel.setFloating(True)
panel.resize(1250, 640)
panel.show()
panel.setRepo(Repo(mine))
app.processEvents()
model: HistoryModel = panel.history.model()
check(len(model.rows) == 13 and model.error is None, 'history: {} commits {}'.format(len(model.rows), model.error))
check(model.rows[0].commit.subject == 'Стили строительного использования' and model.rows[0].lane == 0,
      'HEAD on top, lane 0')
check(all(row.lane == 0 for row in model.rows if (row.onHeadLine)), 'the HEAD line is straight in lane 0')
check(model.lanes >= 2, 'branches use more lanes: {}'.format(model.lanes))
check(panel.branchButton.text() == 'master' and '↑2' in panel.syncLabel.text(),
      'toolbar: {!r} {!r}'.format(panel.branchButton.text(), panel.syncLabel.text()))
check(not panel.history.compact, 'wide layout when wide')
panel.history.setCurrentIndex(model.indexOf(model.rows[2].commit.sha))
app.processEvents()
check(panel.details.files.topLevelItemCount() == 1 and
      panel.details.message.toPlainText() == 'Исправление отображения СИ', 'details of the selected commit')
shot(panel, 'graph-wide')

panel.resize(400, 720)
app.processEvents()
check(bool(panel.history.compact), 'compact layout when narrow')
shot(panel, 'graph-compact')

# a new commit outside QGIS: the watcher refreshes the panel
commit(mine, 'Определение слоя строительного использования', 'vg')
waitForRows(model, 14, 5)
check(len(model.rows) == 14 and model.rows[0].commit.subject.startswith('Определение'),
      'a commit made elsewhere shows up by itself')
selected: Row | None = model.rowAt(panel.history.currentIndex())
check(selected is not None and selected.commit.subject == 'Исправление отображения СИ',
      'the selection is kept after a refresh')
shot(panel, 'graph-compact-refreshed')
panel.history.setCurrentIndex(model.index(0, COL_MESSAGE))
panel.hide()
commit(mine, 'Пока панель скрыта', 'vg')
time.sleep(0.6)
app.processEvents()
check(len(model.rows) == 14, 'a hidden panel does not run git')
panel.show()
waitForRows(model, 15, 2)
check(len(model.rows) == 15, 'shown again, it catches up')

# many parallel branches in a narrow panel: the graph is squeezed, the messages keep their room
from qgit.ui import painting  # noqa: E402
from qgit.ui.historyView import COL_GRAPH, GRAPH_SHARE_COMPACT, HistoryView  # noqa: E402

branchy: str = os.path.join(tmp, 'много-веток')
runGit(tmp, 'init', '-q', branchy)
commit(branchy, 'Начало', 'vg')
for number in range(12):
    runGit(branchy, 'switch', '-q', '-c', 'участник-{}'.format(number), 'master')
    commit(branchy, 'Работа участника {}'.format(number), ('sd', 'mk')[number % 2], 'work{}.txt'.format(number))
runGit(branchy, 'switch', '-q', 'master')
for number in range(12):
    runGit(branchy, 'merge', '-q', '--no-ff', '-m', 'Слияние участника {}'.format(number), 'участник-{}'.format(number))
panel.resize(340, 640)
panel.setRepo(Repo(branchy))
app.processEvents()
view: HistoryView = panel.history
viewportWidth: int = view.viewport().width()
widest: int = view.metrics().width(view.model().lanes)
check(bool(view.compact) and view.model().lanes >= 10, 'narrow with {} lanes'.format(view.model().lanes))
check(view.isColumnHidden(COL_GRAPH) and view.header().sectionSize(COL_MESSAGE) >= viewportWidth - 2,
      'compact: the graph is drawn in the message cell')
check(widest <= viewportWidth * GRAPH_SHARE_COMPACT + 1 and view.metrics().laneWidth < painting.COMPACT.laneWidth,
      'graph squeezed: {} of {} px, lanes {:.1f} px'.format(widest, viewportWidth, view.metrics().laneWidth))
check(painting.fit(painting.COMPACT, 30, 200).avatars is False, 'nodes too small for an avatar are dots')
topRow: Row = view.model().rows[0]
check(view.metrics().width(topRow.width) < widest / 2,
      'the text of a row follows its own lanes ({} lanes on top, {} at most)'.format(topRow.width, view.model().lanes))
view.scrollToBottom()
shot(panel, 'graph-many-lanes-narrow')
panel.resize(1250, 640)
app.processEvents()
check(not view.compact and view.metrics().avatars, 'widened: the wide layout with avatars again')
shot(panel, 'graph-many-lanes-wide')

plugin.unload()
app.processEvents()
check(not iface.menu and not iface.registered, 'unload removes the menu items and registrations')
leftToolbar: QToolBar | None = window.findChild(QToolBar, 'mGitToolBar')
check(leftToolbar is None or not leftToolbar.isVisible(), 'unload removes the toolbar')

app.exitQgis()
print('{} failure(s)'.format(len(failures)))
sys.exit(1 if (failures) else 0)
