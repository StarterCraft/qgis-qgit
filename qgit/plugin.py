"""QGIS side of QGit: the actions (menu, toolbar, shortcuts) and the version control panel.

Every action has a fixed objectName (``mActionGit...``): the ribbon of QGIS Studio Themes
and the keyboard shortcut settings find them by it.
"""

from .core.i18n import tr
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

    # ------------------------------------------------------------------ #
    def initGui(self):
        main = self.iface.mainWindow()
        self.panel = VersionControlPanel(main)
        self.panel.findRepositoryRequested.connect(self.set_repo_root)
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

    def unload(self):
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
    def _not_ready(self, name):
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
        self._not_ready("mActionGitSetRepoRoot")

    def repo_config(self):
        self._not_ready("mActionGitRepoConfig")

    def plugin_config(self):
        self._not_ready("mActionGitPluginConfig")
