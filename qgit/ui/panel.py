"""The version control panel (a dock widget).

Two pages: before a repository is known, and the repository: a toolbar (branch,
commits to pull and push, the commands), the history graph and the details of the
selected commit. The panel follows the repository by itself (a watcher on ``.git``)
while it is shown, and catches up when it is shown again.
"""

import os

from qgis.gui import QgsDockWidget

from ..core.git import GitError
from ..core.i18n import tr
from .avatars import AvatarProvider
from .details import CommitDetails
from .history_view import HistoryView
from .qt import QAction, QtCore, QtWidgets, Qt, icon, theme_icon

PANEL_NAME = "QGitPanel"            # objectName: QGIS saves and restores docks by it
PAGE_NO_REPO, PAGE_REPO = 0, 1
REFRESH_DELAY = 400                 # ms after the last change in .git


class VersionControlPanel(QgsDockWidget):
    """The dock "Version Control".

    Requests to the plugin: ``findRepositoryRequested``, ``switchRequested(branch or "")``
    (the branch button, or a branch of the context menu), ``checkoutRequested(sha)``.
    """

    findRepositoryRequested = QtCore.pyqtSignal()
    switchRequested = QtCore.pyqtSignal(str)
    checkoutRequested = QtCore.pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(tr("Version Control"), parent)
        self.setObjectName(PANEL_NAME)
        self.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)
        self.repo = None
        self.status = None
        self._stale = False
        self.avatars = AvatarProvider(self)

        self.pages = QtWidgets.QStackedWidget(self)
        self.pages.addWidget(self._no_repository_page())
        self.pages.addWidget(self._repository_page())
        self.setWidget(self.pages)

        self.watcher = QtCore.QFileSystemWatcher(self)
        self.watcher.directoryChanged.connect(self.refresh_soon)
        self.watcher.fileChanged.connect(self.refresh_soon)
        self.timer = QtCore.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(REFRESH_DELAY)
        self.timer.timeout.connect(self.refresh)
        self.visibilityChanged.connect(self._visibility_changed)

    # ------------------------------------------------------------------ #
    def _no_repository_page(self):
        page = QtWidgets.QWidget(self)
        layout = QtWidgets.QVBoxLayout(page)
        layout.addStretch(1)
        label = QtWidgets.QLabel(tr("No repository yet. QGit looks for it next to the project when you use one of "
                                    "its commands."), page)
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(label)
        button = QtWidgets.QPushButton(tr("Find the Repository"), page)
        button.clicked.connect(self.findRepositoryRequested)
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addStretch(2)
        return page

    def _repository_page(self):
        page = QtWidgets.QWidget(self)
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.toolbar = QtWidgets.QToolBar(page)
        self.toolbar.setIconSize(QtCore.QSize(16, 16))
        self.branch_button = QtWidgets.QToolButton(self.toolbar)
        self.branch_button.setIcon(icon("git_switch"))
        self.branch_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.branch_button.setToolTip(tr("Switch to another branch"))
        self.branch_button.clicked.connect(lambda: self.switchRequested.emit(""))
        self.toolbar.addWidget(self.branch_button)
        self.sync_label = QtWidgets.QLabel(self.toolbar)
        self.sync_label.setContentsMargins(6, 0, 6, 0)
        self.toolbar.addWidget(self.sync_label)
        spacer = QtWidgets.QWidget(self.toolbar)
        spacer.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Preferred)
        self._spacer = self.toolbar.addWidget(spacer)
        self.refresh_action = QAction(theme_icon("mActionRefresh.svg"), tr("Refresh"), self)
        self.refresh_action.triggered.connect(self.refresh)
        self.toolbar.addAction(self.refresh_action)
        layout.addWidget(self.toolbar)

        self.message = QtWidgets.QLabel(page)
        self.message.setWordWrap(True)
        self.message.setContentsMargins(6, 4, 6, 4)
        self.message.hide()
        layout.addWidget(self.message)

        self.splitter = QtWidgets.QSplitter(Qt.Orientation.Vertical, page)
        self.history = HistoryView(self.avatars, self.splitter)
        self.history.commitSelected.connect(self._show_details)
        self.history.commitMenuRequested.connect(self._commit_menu)
        self.details = CommitDetails(self.avatars, self.splitter)
        self.splitter.addWidget(self.history)
        self.splitter.addWidget(self.details)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 1)
        layout.addWidget(self.splitter, 1)
        return page

    def add_actions(self, actions):
        """Commands of the plugin on the panel's toolbar (before Refresh)."""
        for action in actions:
            self.toolbar.insertAction(self.refresh_action, action)

    # ------------------------------------------------------------------ #
    def set_repo(self, repo):
        """Show ``repo`` (a core.repo.Repo), or the page without a repository for None."""
        self.repo = repo
        self.pages.setCurrentIndex(PAGE_REPO if repo is not None else PAGE_NO_REPO)
        self.details.clear()
        self._watch()
        if repo is None:
            self.history.set_repo(None)
            self.status = None
        else:
            self.refresh()

    def refresh_soon(self, *_args):
        self.timer.start()

    def refresh(self):
        if self.repo is None:
            return
        if not self.isVisible():            # nothing to draw: catch up when shown
            self._stale = True
            return
        self._stale = False
        self.timer.stop()
        try:
            self.status = self.repo.status()
        except GitError as error:
            self.status = None
            self._show_message(str(error))
            self.history.set_repo(None)
            return
        self._update_toolbar()
        self.history.set_repo(self.repo)
        error = self.history.model().error
        self._show_message(error)
        self._watch()

    def _show_message(self, text):
        self.message.setText(text or "")
        self.message.setVisible(bool(text))

    def _update_toolbar(self):
        status = self.status
        if status.detached:
            self.branch_button.setText("HEAD {}".format(status.sha[:7]))
        else:
            self.branch_button.setText(status.branch or "")
        if status.upstream:
            self.sync_label.setText("↓{}  ↑{}".format(status.behind, status.ahead))
            self.sync_label.setToolTip(tr("{0}: {1} commit(s) to pull, {2} to push")
                                       .format(status.upstream, status.behind, status.ahead))
        else:
            self.sync_label.setText("")
            self.sync_label.setToolTip("")

    def _visibility_changed(self, visible):
        if visible and self._stale:
            QtCore.QTimer.singleShot(0, self.refresh)

    def showEvent(self, event):
        super().showEvent(event)
        self._visibility_changed(True)          # a floating dock does not always say it became visible

    def _watch(self):
        """Watch the folders of .git whose change means a new state: HEAD, index, refs."""
        old = self.watcher.directories() + self.watcher.files()
        if old:
            self.watcher.removePaths(old)
        if self.repo is None:
            return
        git_dir = os.path.join(self.repo.root, ".git")
        if not os.path.isdir(git_dir):      # a worktree or submodule: .git is a file; refresh by hand
            return
        paths = [git_dir]
        for sub in ("refs", os.path.join("refs", "heads"), os.path.join("refs", "tags"),
                    os.path.join("refs", "remotes")):
            folder = os.path.join(git_dir, sub)
            if os.path.isdir(folder):
                paths.append(folder)
                if sub.endswith("remotes") or sub.endswith("heads"):
                    for root, dirs, _files in os.walk(folder):
                        paths += [os.path.join(root, name) for name in dirs]
        self.watcher.addPaths(paths)

    # ------------------------------------------------------------------ #
    def _show_details(self, sha):
        row = self.history.model().row_at(self.history.currentIndex())
        if row is None or self.repo is None:
            self.details.clear()
            return
        try:
            self.details.show_commit(row.commit, self.repo.commit_details(sha))
        except GitError as error:
            self.details.clear()
            self._show_message(str(error))

    def _commit_menu(self, sha, position):
        row = self.history.model().row_at(self.history.model().index_of(sha))
        if row is None:
            return
        commit = row.commit
        menu = QtWidgets.QMenu(self)
        clipboard = QtWidgets.QApplication.clipboard()
        menu.addAction(tr("Copy SHA"), lambda: clipboard.setText(commit.sha))
        menu.addAction(tr("Copy Message"), lambda: clipboard.setText(commit.subject))
        menu.addSeparator()
        checkout = menu.addAction(icon("git_checkout"), tr("Check Out This Commit…"))
        checkout.triggered.connect(lambda: self.checkoutRequested.emit(commit.sha))
        for ref in commit.refs:
            if ref.kind in ("local", "remote") and not ref.current:
                action = menu.addAction(icon("git_switch"), tr("Switch to {0}").format(ref.name))
                action.triggered.connect(lambda _checked=False, name=ref.name: self.switchRequested.emit(name))
        menu.exec(position)
