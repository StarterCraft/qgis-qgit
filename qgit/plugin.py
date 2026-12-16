'''QGIS side of QGit: the actions (menu, toolbar, shortcuts) and the version control panel.

Every action has a fixed objectName (``mActionGit...``): the ribbon of QGIS Studio Themes
and the keyboard shortcut settings find them by it.

The repository: when a project opens, QGit only reads the root kept in it. Nothing
else happens until one of its commands is used; then, without a root, it looks for
``.git`` from the project's home folder upwards, asks the user when there is none,
and keeps the answer in the project.
'''

import os
from collections.abc import Callable

from qgis.core import QgsProject, QgsSettings
from qgis.gui import QgisInterface
from qgis.PyQt.QtWidgets import QFileDialog, QMessageBox, QToolBar, QWidget

from .core import discovery
from .core.git import findGit
from .core.i18n import tr
from .core.repo import Repo
from .ui.commands import Commands
from .ui.panel import VersionControlPanel
from .ui.qt import QAction, Qt, icon, messageLevel, themeIcon

MENU: str = '&QGit'
TOOLBAR_NAME: str = 'mGitToolBar'

# objectName, icon, text, tooltip, method, on the toolbar; (None,) is a separator
ACTIONS: tuple[tuple[str | bool | None, ...], ...] = (
    ('mActionGitPanel', 'git_panel', 'Version Control Panel', 'Show or hide the version control panel', None, True),
    (None,),
    ('mActionGitPull', 'git_pull', 'Pull', 'Get the new commits of the remote branch and merge them', 'pull', True),
    ('mActionGitPush', 'git_push', 'Push', 'Send your commits to the remote branch', 'push', True),
    ('mActionGitCommit', 'git_commit', 'Commit…', 'Commit the staged changes', 'commit', True),
    (None,),
    ('mActionGitSwitch', 'git_switch', 'Switch Branch…', 'Switch to another branch', 'switch', True),
    ('mActionGitCheckout', 'git_checkout', 'Check Out Commit…', 'Put the working tree at a commit (detached HEAD)',
     'checkout', False),
    (None,),
    ('mActionGitSetRepoRoot', 'git_root', 'Set Repository Root…',
     'Choose the folder of the git repository of this project', 'setRepoRoot', False),
    ('mActionGitRepoConfig', 'git_repo_config', 'Repository Settings…',
     'Author, remotes and pull strategy of this repository', 'repoConfig', False),
    ('mActionGitPluginConfig', 'mActionOptions.svg', 'QGit Settings…', 'Git program, avatars, history graph',
     'pluginConfig', False),
)


class QGitPlugin:

    def __init__(self, iface: QgisInterface) -> None:
        self.iface: QgisInterface = iface
        self.actions: dict[str, QAction] = {}           # objectName -> QAction
        self.menuItems: list[QAction] = []              # what was added to the plugin menu, separators too
        self.toolbar: QToolBar | None = None
        self.panel: VersionControlPanel | None = None
        self.commands: Commands | None = None
        self.repo: Repo | None = None                   # the repository of the open project, once known

    # ------------------------------------------------------------------ #
    def initGui(self) -> None:
        main: QWidget = self.iface.mainWindow()
        panel: VersionControlPanel = VersionControlPanel(main)
        self.panel = panel
        panel.findRepositoryRequested.connect(self.ensureRepo)
        self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, panel)
        panel.hide()

        toolbar: QToolBar = self.iface.addToolBar(tr('Git'))
        self.toolbar = toolbar
        toolbar.setObjectName(TOOLBAR_NAME)
        for entry in ACTIONS:
            if (entry[0] is None):
                separator: QAction = QAction(main)
                separator.setSeparator(True)
                self.iface.addPluginToMenu(MENU, separator)
                self.menuItems.append(separator)
                continue
            name: str = str(entry[0])
            iconName: str = str(entry[1])
            text: str = str(entry[2])
            tooltip: str = str(entry[3])
            method: str | None = str(entry[4]) if (entry[4] is not None) else None
            onToolbar: bool = bool(entry[5])
            action: QAction = QAction(themeIcon(iconName) if (iconName.endswith('.svg')) else icon(iconName), tr(text),
                                      main)
            action.setObjectName(name)
            action.setToolTip(tr(tooltip))
            action.setStatusTip(tr(tooltip))
            if (method is None): panel.setToggleVisibilityAction(action)      # the panel: checked while it is shown
            else: action.triggered.connect(getattr(self, method))
            self.iface.registerMainWindowAction(action, '')     # its shortcut can be set in QGIS's settings
            self.iface.addPluginToMenu(MENU, action)
            self.menuItems.append(action)
            if (onToolbar): toolbar.addAction(action)
            self.actions[name] = action

        panel.addActions([self.actions['mActionGitPull'], self.actions['mActionGitPush']])
        commands: Commands = Commands(self.iface, panel, self.ensureRepo)
        self.commands = commands
        panel.switchRequested.connect(commands.switch)
        panel.checkoutRequested.connect(commands.checkout)
        panel.changes.commitRequested.connect(commands.commit)
        commands.busyChanged.connect(self._busy)

        self.iface.projectRead.connect(self.loadProjectRepo)
        self.iface.newProjectCreated.connect(self.loadProjectRepo)
        QgsProject.instance().projectSaved.connect(panel.refreshSoon)       # the project file changed
        self.loadProjectRepo()              # the plugin enabled while a project is open

    def unload(self) -> None:
        connections: list[tuple[object, Callable[..., None]]] = [
            (self.iface.projectRead, self.loadProjectRepo), (self.iface.newProjectCreated, self.loadProjectRepo)]
        if (self.panel is not None): connections.append((QgsProject.instance().projectSaved, self.panel.refreshSoon))
        for signal, slot in connections:
            try: signal.disconnect(slot)
            except (TypeError, RuntimeError): pass
        for item in self.menuItems: self.iface.removePluginMenu(MENU, item)
        for action in self.actions.values():
            self.iface.unregisterMainWindowAction(action)
            action.deleteLater()
        self.menuItems = []
        self.actions = {}
        if (self.toolbar is not None):
            self.iface.mainWindow().removeToolBar(self.toolbar)
            self.toolbar.deleteLater()
            self.toolbar = None
        if (self.panel is not None):
            self.iface.removeDockWidget(self.panel)
            self.panel.deleteLater()
            self.panel = None

    # ------------------------------------------------------------------ #
    #  The repository of the project
    # ------------------------------------------------------------------ #
    @staticmethod
    def _home() -> str | None: return QgsProject.instance().homePath() or None    # empty for a never saved project

    def _storedRoot(self) -> str | None:
        value: str
        found: bool
        value, found = QgsProject.instance().readEntry(discovery.PROJECT_SCOPE, discovery.PROJECT_KEY, '')
        return discovery.fromStored(value, self._home()) if (found) else None

    def _use(self, root: str | None) -> None:
        self.repo = Repo(root, findGit(QgsSettings().value('QGit/gitPath', '') or None)) if (root) else None
        if (self.panel is not None): self.panel.setRepo(self.repo)

    def loadProjectRepo(self) -> None:
        '''On opening a project: use the root it keeps, if it is still a repository. Never asks anything.'''
        root: str | None = self._storedRoot()
        self._use(root if (discovery.isRepoRoot(root)) else None)

    def ensureRepo(self) -> Repo | None:
        '''The repository for a command: kept in the project, else found next to it, else asked for.'''
        if (self.repo is not None and discovery.isRepoRoot(self.repo.root)): return self.repo
        root: str | None = self._storedRoot()
        if (not discovery.isRepoRoot(root)):
            root = discovery.findRepoRoot(self._home())
            if (root is None): root = self._askRoot(self._home())
            if (root is None): return None
            self._remember(root)
        self._use(root)
        return self.repo

    def _askRoot(self, start: str | None) -> str | None:
        folder: str = QFileDialog.getExistingDirectory(self.iface.mainWindow(),
                                                       tr('Where is the git repository of this project?'), start or '')
        if (not folder): return None
        root: str | None = discovery.findRepoRoot(folder)
        if (root is None):
            QMessageBox.warning(self.iface.mainWindow(), 'QGit',
                                tr('There is no git repository in {0} or in the folders above it.')
                                .format(os.path.normpath(folder)))
        return root

    def _remember(self, root: str) -> None:
        project: QgsProject = QgsProject.instance()
        value: str = discovery.toStored(root, self._home())
        if (project.readEntry(discovery.PROJECT_SCOPE, discovery.PROJECT_KEY, '')[0] != value):
            project.writeEntry(discovery.PROJECT_SCOPE, discovery.PROJECT_KEY, value)
            self.iface.messageBar().pushMessage(
                'QGit', tr('Repository: {0}. Save the project to keep it there.').format(os.path.normpath(root)),
                messageLevel('Info'), 8)

    # ------------------------------------------------------------------ #
    #  Commands
    # ------------------------------------------------------------------ #
    def _notReady(self, name: str, needRepo: bool = True) -> None:
        if (needRepo and self.ensureRepo() is None): return
        action: QAction | None = self.actions.get(name)
        text: str = action.text().rstrip('…') if (action is not None) else name
        self.iface.messageBar().pushMessage('QGit', tr('{0}: not implemented yet in this alpha.').format(text),
                                            messageLevel('Info'), 4)

    def _busy(self, busy: bool) -> None:
        for name in ('mActionGitPull', 'mActionGitPush'): self.actions[name].setEnabled(not busy)

    def pull(self) -> None:
        if (self.commands is not None): self.commands.pull()

    def push(self) -> None:
        if (self.commands is not None): self.commands.push()

    def commit(self) -> None:
        if (self.commands is not None): self.commands.showCommit()

    def switch(self) -> None:
        if (self.commands is not None): self.commands.switch()

    def checkout(self) -> None:
        if (self.commands is not None): self.commands.checkout()

    def setRepoRoot(self) -> None:
        '''Choose the root by hand, whatever the project keeps.'''
        start: str | None = self.repo.root if (self.repo is not None) else self._home()
        root: str | None = self._askRoot(start)
        if (root is not None):
            self._remember(root)
            self._use(root)

    def repoConfig(self) -> None: self._notReady('mActionGitRepoConfig')

    def pluginConfig(self) -> None: self._notReady('mActionGitPluginConfig', needRepo = False)
