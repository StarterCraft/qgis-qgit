"""QGIS side of QGit: the actions (menu, toolbar, shortcuts) and the version control panel.

Every action has a fixed objectName (``mActionGit...``): the ribbon of QGIS Studio Themes
and the keyboard shortcut settings find them by it.

The repository: when a project opens, QGit only reads the root kept in it. Nothing
else happens until one of its commands is used; then, without a root, it looks for
``.git`` from the project's home folder upwards, asks the user when there is none,
and keeps the answer in the project.
"""

import os

from qgis.core import QgsProject, QgsSettings
from qgis.PyQt.QtWidgets import QFileDialog, QMessageBox

from .core import discovery
from .core.git import find_git
from .core.i18n import tr
from .core.repo import Repo
from .ui.panel import VersionControlPanel
from .ui.qt import QAction, Qt, icon, message_level, theme_icon

MENU = "&QGit"
TOOLBAR_NAME = "mGitToolBar"

# objectName, icon, text, tooltip, method, on the toolbar
ACTIONS = (
    ("mActionGitPanel", "git_panel", "Version Control Panel", "Show or hide the version control panel", None, True),
    (None,),
    ("mActionGitPull", "git_pull", "Pull", "Get the new commits of the remote branch and merge them", "pull", True),
    ("mActionGitPush", "git_push", "Push", "Send your commits to the remote branch", "push", True),
    ("mActionGitCommit", "git_commit", "Commit…", "Commit the staged changes", "commit", True),
    (None,),
    ("mActionGitSwitch", "git_switch", "Switch Branch…", "Switch to another branch", "switch", True),
    ("mActionGitCheckout", "git_checkout", "Check Out Commit…", "Put the working tree at a commit (detached HEAD)",
     "checkout", False),
    (None,),
    ("mActionGitSetRepoRoot", "git_root", "Set Repository Root…",
     "Choose the folder of the git repository of this project", "set_repo_root", False),
    ("mActionGitRepoConfig", "git_repo_config", "Repository Settings…",
     "Author, remotes and pull strategy of this repository", "repo_config", False),
    ("mActionGitPluginConfig", "mActionOptions.svg", "QGit Settings…", "Git program, avatars, history graph",
     "plugin_config", False),
)


class QGitPlugin:

    def __init__(self, iface):
        self.iface = iface
        self.actions = {}            # objectName -> QAction
        self.menu_items = []         # what was added to the plugin menu, separators too
        self.toolbar = None
        self.panel = None
        self.repo = None             # core.repo.Repo of the open project, once known

    # ------------------------------------------------------------------ #
    def initGui(self):
        main = self.iface.mainWindow()
        self.panel = VersionControlPanel(main)
        self.panel.findRepositoryRequested.connect(self.ensure_repo)
        self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.panel)
        self.panel.hide()

        self.toolbar = self.iface.addToolBar(tr("Git"))
        self.toolbar.setObjectName(TOOLBAR_NAME)
        for entry in ACTIONS:
            if entry[0] is None:
                separator = QAction(main)
                separator.setSeparator(True)
                self.iface.addPluginToMenu(MENU, separator)
                self.menu_items.append(separator)
                continue
            name, icon_name, text, tooltip, method, on_toolbar = entry
            action = QAction(theme_icon(icon_name) if icon_name.endswith(".svg") else icon(icon_name), tr(text), main)
            action.setObjectName(name)
            action.setToolTip(tr(tooltip))
            action.setStatusTip(tr(tooltip))
            if method is None:                          # the panel: checked while it is shown
                self.panel.setToggleVisibilityAction(action)
            else:
                action.triggered.connect(getattr(self, method))
            self.iface.registerMainWindowAction(action, "")     # its shortcut can be set in QGIS's settings
            self.iface.addPluginToMenu(MENU, action)
            self.menu_items.append(action)
            if on_toolbar:
                self.toolbar.addAction(action)
            self.actions[name] = action

        self.panel.add_actions([self.actions["mActionGitPull"], self.actions["mActionGitPush"]])
        self.panel.switchRequested.connect(lambda _branch: self._not_ready("mActionGitSwitch"))
        self.panel.checkoutRequested.connect(lambda _sha: self._not_ready("mActionGitCheckout"))

        self.iface.projectRead.connect(self.load_project_repo)
        self.iface.newProjectCreated.connect(self.load_project_repo)
        QgsProject.instance().projectSaved.connect(self.panel.refresh_soon)     # the project file changed
        self.load_project_repo()            # the plugin enabled while a project is open

    def unload(self):
        for signal, slot in ((self.iface.projectRead, self.load_project_repo),
                             (self.iface.newProjectCreated, self.load_project_repo),
                             (QgsProject.instance().projectSaved, self.panel.refresh_soon)):
            try:
                signal.disconnect(slot)
            except (TypeError, RuntimeError):
                pass
        for item in self.menu_items:
            self.iface.removePluginMenu(MENU, item)
        for action in self.actions.values():
            self.iface.unregisterMainWindowAction(action)
            action.deleteLater()
        self.menu_items = []
        self.actions = {}
        if self.toolbar is not None:
            self.iface.mainWindow().removeToolBar(self.toolbar)
            self.toolbar.deleteLater()
            self.toolbar = None
        if self.panel is not None:
            self.iface.removeDockWidget(self.panel)
            self.panel.deleteLater()
            self.panel = None

    # ------------------------------------------------------------------ #
    #  The repository of the project
    # ------------------------------------------------------------------ #
    @staticmethod
    def _home():
        return QgsProject.instance().homePath() or None        # empty for a project never saved

    def _stored_root(self):
        value, found = QgsProject.instance().readEntry(discovery.PROJECT_SCOPE, discovery.PROJECT_KEY, "")
        return discovery.from_stored(value, self._home()) if found else None

    def _use(self, root):
        self.repo = Repo(root, find_git(QgsSettings().value("QGit/gitPath", "") or None)) if root else None
        self.panel.set_repo(self.repo)

    def load_project_repo(self):
        """On opening a project: use the root it keeps, if it is still a repository. Never asks anything."""
        root = self._stored_root()
        self._use(root if discovery.is_repo_root(root) else None)

    def ensure_repo(self):
        """The repository for a command: kept in the project, else found next to it, else asked for."""
        if self.repo is not None and discovery.is_repo_root(self.repo.root):
            return self.repo
        root = self._stored_root()
        if not discovery.is_repo_root(root):
            root = discovery.find_repo_root(self._home())
            if root is None:
                root = self._ask_root(self._home())
            if root is None:
                return None
            self._remember(root)
        self._use(root)
        return self.repo

    def _ask_root(self, start):
        folder = QFileDialog.getExistingDirectory(self.iface.mainWindow(),
                                                  tr("Where is the git repository of this project?"), start or "")
        if not folder:
            return None
        root = discovery.find_repo_root(folder)
        if root is None:
            QMessageBox.warning(self.iface.mainWindow(), "QGit",
                                tr("There is no git repository in {0} or in the folders above it.")
                                .format(os.path.normpath(folder)))
        return root

    def _remember(self, root):
        project = QgsProject.instance()
        value = discovery.to_stored(root, self._home())
        if project.readEntry(discovery.PROJECT_SCOPE, discovery.PROJECT_KEY, "")[0] != value:
            project.writeEntry(discovery.PROJECT_SCOPE, discovery.PROJECT_KEY, value)
            self.iface.messageBar().pushMessage(
                "QGit", tr("Repository: {0}. Save the project to keep it there.").format(os.path.normpath(root)),
                message_level("Info"), 8)

    # ------------------------------------------------------------------ #
    #  Commands
    # ------------------------------------------------------------------ #
    def _not_ready(self, name, need_repo=True):
        if need_repo and self.ensure_repo() is None:
            return
        action = self.actions.get(name)
        text = action.text().rstrip("…") if action is not None else name
        self.iface.messageBar().pushMessage("QGit", tr("{0}: not implemented yet in this alpha.").format(text),
                                            message_level("Info"), 4)

    def pull(self):
        self._not_ready("mActionGitPull")

    def push(self):
        self._not_ready("mActionGitPush")

    def commit(self):
        self._not_ready("mActionGitCommit")

    def switch(self):
        self._not_ready("mActionGitSwitch")

    def checkout(self):
        self._not_ready("mActionGitCheckout")

    def set_repo_root(self):
        """Choose the root by hand, whatever the project keeps."""
        start = self.repo.root if self.repo is not None else self._home()
        root = self._ask_root(start)
        if root is not None:
            self._remember(root)
            self._use(root)

    def repo_config(self):
        self._not_ready("mActionGitRepoConfig")

    def plugin_config(self):
        self._not_ready("mActionGitPluginConfig", need_repo=False)
