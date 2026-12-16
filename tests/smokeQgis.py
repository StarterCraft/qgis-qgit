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

# ---- a stand-in for Gravatar and GitHub: the test never goes online -------------- #
import threading  # noqa: E402
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402
from urllib.parse import SplitResult, parse_qs, urlsplit  # noqa: E402

from qgis.core import QgsSettings  # noqa: E402
from qgis.PyQt.QtCore import QBuffer, QByteArray, QIODevice  # noqa: E402
from qgis.PyQt.QtGui import QColor, QImage  # noqa: E402

from qgit.core import avatarSource  # noqa: E402
from qgit.ui.avatars import AvatarProvider  # noqa: E402


def pngBytes(color: str, width: int = 64, height: int = 64) -> bytes:
    image: QImage = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(QColor(color))
    data: QByteArray = QByteArray()
    buffer: QBuffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, 'PNG')
    buffer.close()
    return bytes(data)


RED: str = '#d02020'
GREEN: str = '#20a020'
RETRO: str = '#8080ff'
GITHUB: str = '#202020'
WEB: str = '#ffcc00'
PICTURES: dict[str, bytes] = {avatarSource.emailHash('vladislav@example.com'): pngBytes(RED),
                              avatarSource.emailHash('stepan@example.com'): pngBytes(GREEN)}
served: list[str] = []


class FakeAvatarServer(BaseHTTPRequestHandler):

    def do_GET(self) -> None:  # noqa: N802 - the name http.server calls
        parts: SplitResult = urlsplit(self.path)
        served.append(parts.path)
        query: dict[str, list[str]] = parse_qs(parts.query)
        body: bytes | None = None
        if (parts.path.startswith('/avatar/')):
            body = PICTURES.get(parts.path.rsplit('/', 1)[-1])
            if (body is None and query.get('d') != ['404']): body = pngBytes(RETRO)
        elif (parts.path.startswith('/u/')): body = pngBytes(GITHUB)
        elif (parts.path == '/web.png'): body = pngBytes(WEB)
        if (body is None):
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header('Content-Type', 'image/png')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args: object) -> None: pass  # noqa: N802 - the name http.server calls


server: ThreadingHTTPServer = ThreadingHTTPServer(('127.0.0.1', 0), FakeAvatarServer)
threading.Thread(target = server.serve_forever, daemon = True).start()
SERVER: str = 'http://127.0.0.1:{}'.format(server.server_address[1])
avatarDir: str = tempfile.mkdtemp(prefix = 'qgit-avatars-')


def useFakeServer(provider: AvatarProvider) -> AvatarProvider:
    provider.cacheDir = os.path.join(avatarDir, 'cache')
    provider.customDir = os.path.join(avatarDir, 'custom')
    provider.gravatarBase = SERVER + '/avatar/'
    provider.githubBase = SERVER + '/u/'
    return provider


useFakeServer(plugin.panel.avatars)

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
from qgit.core.repo import Repo, Status  # noqa: E402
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
from qgis.PyQt.QtCore import QRect  # noqa: E402
from qgit.core.graph import CENTER  # noqa: E402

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
messageDelegate: QWidget = view.itemDelegateForColumn(COL_MESSAGE)
cell: QRect = QRect(0, 0, 300, view.rowHeight())


def passesByOnTheRight(row: Row) -> bool:
    '''Lanes to the right of the node only pass by: no line across the middle of the row goes there.'''
    across: list[int] = [max(edge.fromLane, edge.toLane) for edge in row.edges
                         if (edge.fromLane != edge.toLane and CENTER in (edge.fromPos, edge.toPos))]
    return row.width - 1 > row.lane and all(lane <= row.lane for lane in across)


shot(panel, 'graph-many-lanes-narrow')
panel.setRepo(Repo(mine))                  # here lanes pass by on the right of some nodes
app.processEvents()
overlapping: list[Row] = [row for row in view.model().rows if (passesByOnTheRight(row))]
check(bool(overlapping) and all(messageDelegate.textLeft(cell, row) < view.metrics().width(row.width)
                                for row in overlapping),
      'the text runs over lanes that only pass by ({} rows)'.format(len(overlapping)))
shot(panel, 'graph-compact-overlap')
merges: list[Row] = [row for row in view.model().rows if (row.commit.isMerge and row.width > 1 and
                                                          not passesByOnTheRight(row))]
check(all(messageDelegate.textLeft(cell, row) > view.metrics().laneX(0, max(edge.toLane for edge in row.edges))
          for row in merges), 'the text starts after the lines across its row')
panel.resize(1250, 640)
app.processEvents()
check(not view.compact and view.metrics().avatars, 'widened: the wide layout with avatars again')
shot(panel, 'graph-many-lanes-wide')

# ---- avatars ---------------------------------------------------------------------- #
from qgis.PyQt import QtWidgets  # noqa: E402
from collections.abc import Callable  # noqa: E402

from qgit.ui.avatars import SETTINGS_FALLBACK, SETTINGS_ONLINE, SETTINGS_OVERRIDES  # noqa: E402


def waitFor(condition: Callable[[], bool], seconds: float = 5) -> bool:
    deadline: float = time.time() + seconds
    while (time.time() < deadline and not condition()):
        app.processEvents()
        time.sleep(0.02)
    app.processEvents()
    return condition()


def colorOf(image: QImage | None) -> str | None:
    return None if (image is None) else image.pixelColor(image.width() // 2, image.height() // 2).name()


avatars: AvatarProvider = panel.avatars
panel.resize(1250, 640)
panel.setRepo(Repo(mine))
app.processEvents()
check(waitFor(lambda: not avatars.isWaiting()), 'avatars downloaded: {}'.format(sorted(set(served))))
check(colorOf(avatars.image('vladislav@example.com')) == RED, 'a Gravatar picture')
check(colorOf(avatars.image('mikhail@example.com')) == RETRO, 'an address without Gravatar: the retro picture')
check(len([name for name in os.listdir(avatars.cacheDir) if (name.endswith('.png'))]) == 3,
      'the pictures are kept in the cache folder')
check(waitFor(lambda: model.rowCount() > 0), 'the history is shown with avatars')
shot(panel, 'graph-avatars')

askedBefore: int = len(served)
fresh: AvatarProvider = useFakeServer(AvatarProvider())
check(colorOf(fresh.image('vladislav@example.com')) == RED and not fresh.isWaiting() and len(served) == askedBefore,
      'a new session takes the pictures from the cache without asking again')
QgsSettings().setValue(SETTINGS_FALLBACK, avatarSource.FALLBACK_INITIALS)
fresh.reloadSettings()
check(fresh.image('mikhail@example.com') is None and waitFor(lambda: not fresh.isWaiting()) and
      fresh.image('mikhail@example.com') is None, 'the initials fallback: no picture for an address without Gravatar')
check(any(name.endswith('.none') for name in os.listdir(fresh.cacheDir)), 'a missing picture is remembered')
QgsSettings().setValue(SETTINGS_ONLINE, False)
fresh.reloadSettings()
askedBefore = len(served)
check(fresh.image('nobody@example.com') is None and not fresh.isWaiting() and len(served) == askedBefore,
      'online avatars turned off: nothing is asked')
QgsSettings().remove(SETTINGS_ONLINE)
QgsSettings().remove(SETTINGS_FALLBACK)

github: str = '1234567+octo@users.noreply.github.com'
avatars.image(github)
check(waitFor(lambda: colorOf(avatars.image(github)) == GITHUB) and '/u/1234567' in served,
      'a GitHub noreply address: the avatar of the GitHub account')

# overrides through the menu of the avatar in the details
vladislavRow: Row = next(row for row in model.rows if (row.commit.authorEmail == 'vladislav@example.com'))
panel.history.setCurrentIndex(model.indexOf(vladislavRow.commit.sha))
app.processEvents()
details: QWidget = panel.details
picturePath: str = os.path.join(avatarDir, 'моя фотография.png')
with open(picturePath, 'wb') as handle: handle.write(pngBytes('#0050ff', 600, 400))


def fakeOpen(*_args: object, **_options: object) -> tuple[str, str]: return picturePath, ''


answers: list[str] = []


def fakeText(*_args: object, **_options: object) -> tuple[str, bool]: return answers.pop(0), True


QtWidgets.QFileDialog.getOpenFileName = staticmethod(fakeOpen)
QtWidgets.QInputDialog.getText = staticmethod(fakeText)
panel.details.choosePicture()
override: str | None = avatars.overrideOf('Vladislav@Example.com')
picture: QImage | None = avatars.image('vladislav@example.com')
check(override is not None and override.startswith(avatars.customDir) and colorOf(picture) == '#0050ff',
      'a chosen picture is copied and shown: {}'.format(override))
check(picture is not None and min(picture.width(), picture.height()) <= 256, 'a chosen picture is kept small')
check('vladislav@example.com' in str(QgsSettings().value(SETTINGS_OVERRIDES, '')),
      'the override is kept in the settings')
check(waitFor(lambda: panel.details.avatar.pixmap() is not None and
              colorOf(panel.details.avatar.pixmap().toImage()) == '#0050ff'), 'the details show the new avatar')
shot(panel, 'details-avatar')
answers.append(SERVER + '/web.png')
panel.details.choosePictureUrl()
check(waitFor(lambda: colorOf(avatars.image('vladislav@example.com')) == WEB), 'a picture from the web')
answers.append('Stepan@Example.com')
panel.details.chooseOtherAddress()
check(colorOf(avatars.image('vladislav@example.com')) == GREEN, 'the avatar of another address')
panel.details.resetAvatar()
check(avatars.overrideOf('vladislav@example.com') is None and colorOf(avatars.image('vladislav@example.com')) == RED,
      'reset: the Gravatar picture again')
server.shutdown()

# ---- commands: commit, push, pull into the open project, switch, check out ----------- #
from qgis.PyQt.QtCore import QTimer  # noqa: E402
from qgis.PyQt.QtWidgets import QApplication, QMessageBox  # noqa: E402

from qgit.core import operations  # noqa: E402
from qgit.core.git import Git  # noqa: E402
from qgit.core.i18n import tr  # noqa: E402
from qgit.ui.commands import Commands  # noqa: E402
from qgit.ui.switchDialog import SwitchDialog  # noqa: E402

assert plugin.commands is not None
commands: Commands = plugin.commands
reopened: list[str] = []


def addProject(path: str) -> bool:
    reopened.append(path)
    return QgsProject.instance().read(path)


iface.addProject = addProject           # type: ignore[attr-defined]
replies: list[str] = []                 # the buttons to press in the next message boxes, in order
boxes: list[str] = []                   # the titles of the message boxes shown


def pressButtons() -> None:
    for widget in QApplication.topLevelWidgets():
        if (not isinstance(widget, QMessageBox) or not widget.isVisible()): continue
        boxes.append(widget.text())
        wanted: str | None = replies.pop(0) if (replies) else None
        for button in widget.buttons():
            if (wanted is not None and button.text().replace('&', '') in (wanted, tr(wanted))):
                button.click()
                break
        else: widget.reject()


boxTimer: QTimer = QTimer()
boxTimer.timeout.connect(pressButtons)
boxTimer.start(50)


def shown(text: str) -> bool:
    '''A message box with ``text`` (in the language of the interface) was shown.'''
    return any(tr(text) in box for box in boxes)


def idle() -> bool: return waitFor(lambda: not commands.busy, 60)


def head(cwd: str, revision: str = 'HEAD') -> str: return runGit(cwd, 'rev-parse', revision)


def readText(path: str) -> str:
    with open(path, encoding = 'utf-8', newline = '') as handle: return handle.read()


def writeText(path: str, text: str) -> None:
    with open(path, 'w', encoding = 'utf-8', newline = '') as handle: handle.write(text)


# the user's global git config (merge drivers, hooks) stays out of the test; git and QGit read this one
globalConfig: str = os.path.join(tmp, 'gitconfig')
writeText(globalConfig, '[user]\n\tname = Тест\n\temail = test@example.com\n')
os.environ['GIT_CONFIG_GLOBAL'] = globalConfig
origin2: str = os.path.join(tmp, 'origin2.git')
work: str = os.path.join(tmp, 'работа')
other: str = os.path.join(tmp, 'соавтор')
runGit(tmp, 'init', '-q', '--bare', origin2)
runGit(tmp, 'clone', '-q', origin2, work)
mapPath: str = os.path.join(work, 'карта.qgs')
QgsProject.instance().clear()
QgsProject.instance().setTitle('Карта района')
QgsProject.instance().write(mapPath)
QgsProject.instance().read(mapPath)
iface.projectRead.emit()
check(plugin.ensureRepo() is not None and sameFolder(plugin.repo.root if (plugin.repo) else None, work),
      'commands: the repository of the open project')
QgsProject.instance().write()
writeText(os.path.join(work, '.gitignore'), '*.qgs~\n')
runGit(work, 'add', '-A')
runGit(work, 'commit', '-q', '-m', 'Карта района')
runGit(work, 'push', '-q', '-u', 'origin', 'master')
runGit(tmp, 'clone', '-q', origin2, other)
for folder in (work, other): runGit(folder, 'config', 'pull.rebase', 'false')
panel.show()
panel.resize(420, 900)
panel.setRepo(plugin.repo)
app.processEvents()

# commit from the Changes: the subject over the limit is marked, nothing staged -> stage all
writeText(os.path.join(work, 'заметки.txt'), 'первая строка\n')
panel.refresh()
paths: list[str] = [panel.changes.files.topLevelItem(0).child(number).data(0, Qt.ItemDataRole.UserRole + 1)
                    for number in range(panel.changes.files.topLevelItem(0).childCount())]
check(paths == ['заметки.txt'], 'the Changes list the new file: {}'.format(paths))
panel.changes.editor.setText('Заметки к карте района: ' + 'очень длинная тема ' * 4)
app.processEvents()
check(panel.changes.editor.check().tooLong and panel.changes.editor.counter.text().endswith('/70'),
      'a long subject is marked: {}'.format(panel.changes.editor.counter.text()))
check(panel.changes.commitButton.isEnabled(), 'a long subject does not block the commit by default')
shot(panel, 'changes-long-subject')
panel.changes.editor.setText('Заметки к карте района\n\nЗачем: проверка коммита из QGIS.')
replies.append('Yes')
panel.changes.commitButton.click()
check(runGit(work, 'log', '-1', '--format=%s') == 'Заметки к карте района', 'committed from the Changes')
check(shown('Nothing is staged. Stage all the changes and commit them?'), 'nothing staged: asked to stage all')
check(not panel.changes.editor.text(), 'the message is cleared after the commit')

# push in the background
commands.push()
check(idle() and head(work) == head(work, 'origin/master'), 'pushed in the background')

# pull that changes the open project, while the project has unsaved changes
runGit(other, 'pull', '-q')
writeText(os.path.join(other, 'карта.qgs'), readText(os.path.join(other, 'карта.qgs'))
          .replace('</qgis>', '<!-- правка коллеги -->\n</qgis>'))
runGit(other, 'commit', '-q', '-am', 'Правка проекта коллегой')
runGit(other, 'push', '-q')
QgsProject.instance().setTitle('Карта района, моя правка')
check(QgsProject.instance().isDirty(), 'the project has unsaved changes')
replies.append('Save and Pull')
reopened.clear()
commands.pull()
idle()
check(shown('Pull changes the open project'), 'the pull warns about the open project')
check(idle() and head(work) == head(work, 'origin/master'), 'pulled')
onDisk: str = readText(mapPath)
check('правка коллеги' in onDisk and 'моя правка' in onDisk, 'both changes of the project are on disk')
check([os.path.normcase(os.path.normpath(path)) for path in reopened] == [os.path.normcase(mapPath)]
      and QgsProject.instance().title() == 'Карта района, моя правка' and not QgsProject.instance().isDirty(),
      'the project is opened again after the pull')
runGit(work, 'commit', '-q', '-am', 'Моя правка проекта')

# a rejected push offers to pull first (declined here)
commit(other, 'Ещё коммит коллеги', 'sd', 'other.txt')
runGit(other, 'push', '-q')
replies.append('Cancel')
commands.push()
idle()
check(shown('The remote branch has commits that are not here yet. Pull them first, then push again?'),
      'a rejected push offers to pull first')
commands.pull()                         # the project is not among the incoming files: no question
check(not replies and idle() and operations.aheadBehind(Git(work)) == (2, 0),
      'pulled again: my commit and the merge to push')
commands.push()
check(idle() and head(work) == head(work, 'origin/master'), 'pushed after the pull')

# switch to a branch of the remote that has another version of the project; unsaved changes dropped
runGit(other, 'pull', '-q')
runGit(other, 'switch', '-q', '-c', 'ветка')
writeText(os.path.join(other, 'карта.qgs'), readText(os.path.join(other, 'карта.qgs'))
          .replace('</qgis>', '<!-- ветка -->\n</qgis>'))
runGit(other, 'commit', '-q', '-am', 'Проект в ветке')
runGit(other, 'push', '-q', '-u', 'origin', 'ветка')
runGit(work, 'fetch', '-q')
dialog: SwitchDialog = SwitchDialog(plugin.repo.branches() if (plugin.repo) else [], window)
listed: list[str] = [dialog.list.topLevelItem(number).data(0, Qt.ItemDataRole.UserRole + 1).name
                     for number in range(dialog.list.topLevelItemCount())]
check(listed == ['master', 'origin/ветка'], 'the switch dialog: local, then remote branches: {}'.format(listed))
dialog.filter.setText('нов')
check(dialog.createButton.isEnabled() and not dialog.switchButton.isEnabled(), 'a new name can be created')
dialog.filter.setText('вет')
check(dialog.switchButton.isEnabled(), 'filtered to a branch')
shot(dialog, 'switch-dialog')
dialog.reject()
QgsProject.instance().setTitle('Не сохранять')
replies.append('Discard')
reopened.clear()
commands.switch('origin/ветка')
status: Status = Repo(work).status()
check(status.branch == 'ветка' and status.upstream == 'origin/ветка',
      'switched to a local branch tracking the remote')
check([os.path.normcase(os.path.normpath(path)) for path in reopened] == [os.path.normcase(mapPath)]
      and '<!-- ветка -->' in readText(mapPath) and
      QgsProject.instance().title() == 'Карта района, моя правка', 'the project of the branch is opened')

# check out a commit: detached HEAD after a confirmation; back to master
replies.append('OK')
commands.checkout('master~1')
check(Repo(work).status().detached and head(work) == head(work, 'master~1'), 'checked out a commit (detached)')
panel.refresh()
check(panel.branchButton.text().startswith('HEAD '), 'the panel shows the detached HEAD')
commands.switch('master')
check(Repo(work).status().branch == 'master', 'back on master')

# a pull that stops on a conflict: the panel says so; the pull is aborted
commit(other, 'Заметки коллеги', 'sd', 'заметки.txt')
runGit(other, 'switch', '-q', 'master')
writeText(os.path.join(other, 'заметки.txt'), 'строка коллеги\n')
runGit(other, 'commit', '-q', '-am', 'Заметки коллеги')
runGit(other, 'push', '-q')
writeText(os.path.join(work, 'заметки.txt'), 'моя строка\n')
runGit(work, 'commit', '-q', '-am', 'Мои заметки')
replies.append('Close')
commands.pull()
idle()
check(shown('The pull stopped on conflicts'), 'a conflict is reported')
check(operations.repoState(Git(work)) == operations.STATE_MERGE, 'the merge is left for the user')
panel.refresh()
check(panel.message.isVisible() and '1' in panel.message.text(), 'the panel shows the merge in progress')
check(panel.changes.editor.text().startswith('Merge branch'), 'the message of the merge is ready')
shot(panel, 'changes-merge')
replies.append('Abort')
commands.switch('master')
check(operations.repoState(Git(work)) is None, 'the merge is aborted')
check(not replies, 'every expected question was asked')
boxTimer.stop()

plugin.unload()
app.processEvents()
check(not iface.menu and not iface.registered, 'unload removes the menu items and registrations')
leftToolbar: QToolBar | None = window.findChild(QToolBar, 'mGitToolBar')
check(leftToolbar is None or not leftToolbar.isVisible(), 'unload removes the toolbar')

app.exitQgis()
print('{} failure(s)'.format(len(failures)))
sys.exit(1 if (failures) else 0)
