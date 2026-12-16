'''The version control panel (a dock widget).

Two pages: before a repository is known, and the repository: a toolbar (branch,
commits to pull and push, the commands), the changes with the commit message, the
history graph and the details of the selected commit. The panel follows the repository by itself (a watcher on ``.git``)
while it is shown, and catches up when it is shown again.
'''

import os
from collections.abc import Iterable

from qgis.gui import QgsDockWidget

from ..core import operations
from ..core.git import GitError
from ..core.graph import Row
from ..core.i18n import tr
from ..core.log import Commit
from ..core.repo import Repo, Status
from .avatars import AvatarProvider
from .changes import ChangesView
from .details import CommitDetails
from .historyView import HistoryView
from .qt import QAction, Qt, QtCore, QtGui, QtWidgets, icon, themeIcon

PANEL_NAME: str = 'QGitPanel'       # objectName: QGIS saves and restores docks by it
PAGE_NO_REPO: int = 0
PAGE_REPO: int = 1
REFRESH_DELAY: int = 400            # ms after the last change in .git


def stateName(state: str) -> str:
    '''"A merge", "A rebase"...: an operation left half done.'''
    names: dict[str, str] = {operations.STATE_MERGE: tr('A merge'), operations.STATE_REBASE: tr('A rebase'),
                             operations.STATE_CHERRY_PICK: tr('A cherry-pick'), operations.STATE_REVERT: tr('A revert')}
    return names.get(state, state)


class VersionControlPanel(QgsDockWidget):
    '''The dock "Version Control".

    Requests to the plugin: ``findRepositoryRequested``, ``switchRequested(branch or "")``
    (the branch button, or a branch of the context menu), ``checkoutRequested(sha)``.
    '''

    findRepositoryRequested: QtCore.pyqtSignal = QtCore.pyqtSignal()
    switchRequested: QtCore.pyqtSignal = QtCore.pyqtSignal(str)
    checkoutRequested: QtCore.pyqtSignal = QtCore.pyqtSignal(str)

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(tr('Version Control'), parent)
        self.setObjectName(PANEL_NAME)
        self.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)
        self.repo: Repo | None = None
        self.status: Status | None = None
        self._stale: bool = False
        self.avatars: AvatarProvider = AvatarProvider(self)

        self.pages: QtWidgets.QStackedWidget = QtWidgets.QStackedWidget(self)
        self.pages.addWidget(self._noRepositoryPage())
        self.pages.addWidget(self._repositoryPage())
        self.setWidget(self.pages)

        self.watcher: QtCore.QFileSystemWatcher = QtCore.QFileSystemWatcher(self)
        self.watcher.directoryChanged.connect(self.refreshSoon)
        self.watcher.fileChanged.connect(self.refreshSoon)
        self.timer: QtCore.QTimer = QtCore.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(REFRESH_DELAY)
        self.timer.timeout.connect(self.refresh)
        self.visibilityChanged.connect(self._visibilityChanged)

    # ------------------------------------------------------------------ #
    def _noRepositoryPage(self) -> QtWidgets.QWidget:
        page: QtWidgets.QWidget = QtWidgets.QWidget(self)
        layout: QtWidgets.QVBoxLayout = QtWidgets.QVBoxLayout(page)
        layout.addStretch(1)
        label: QtWidgets.QLabel = QtWidgets.QLabel(tr('No repository yet. QGit looks for it next to the project '
                                                      'when you use one of its commands.'), page)
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(label)
        button: QtWidgets.QPushButton = QtWidgets.QPushButton(tr('Find the Repository'), page)
        button.clicked.connect(self.findRepositoryRequested)
        row: QtWidgets.QHBoxLayout = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addStretch(2)
        return page

    def _repositoryPage(self) -> QtWidgets.QWidget:
        page: QtWidgets.QWidget = QtWidgets.QWidget(self)
        layout: QtWidgets.QVBoxLayout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.toolbar: QtWidgets.QToolBar = QtWidgets.QToolBar(page)
        self.toolbar.setIconSize(QtCore.QSize(16, 16))
        self.branchButton: QtWidgets.QToolButton = QtWidgets.QToolButton(self.toolbar)
        self.branchButton.setIcon(icon('git_switch'))
        self.branchButton.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.branchButton.setToolTip(tr('Switch to another branch'))
        self.branchButton.clicked.connect(lambda: self.switchRequested.emit(''))
        self.toolbar.addWidget(self.branchButton)
        self.syncLabel: QtWidgets.QLabel = QtWidgets.QLabel(self.toolbar)
        self.syncLabel.setContentsMargins(6, 0, 6, 0)
        self.toolbar.addWidget(self.syncLabel)
        spacer: QtWidgets.QWidget = QtWidgets.QWidget(self.toolbar)
        spacer.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Preferred)
        self._spacer: QAction = self.toolbar.addWidget(spacer)
        self.refreshAction: QAction = QAction(themeIcon('mActionRefresh.svg'), tr('Refresh'), self)
        self.refreshAction.triggered.connect(self.refresh)
        self.toolbar.addAction(self.refreshAction)
        layout.addWidget(self.toolbar)

        self.message: QtWidgets.QLabel = QtWidgets.QLabel(page)
        self.message.setWordWrap(True)
        self.message.setContentsMargins(6, 4, 6, 4)
        self.message.hide()
        layout.addWidget(self.message)

        self.splitter: QtWidgets.QSplitter = QtWidgets.QSplitter(Qt.Orientation.Vertical, page)
        self.changes: ChangesView = ChangesView(self.splitter)
        self.changes.changed.connect(self.refresh)
        self.changes.errorRaised.connect(self._showMessage)
        self.history: HistoryView = HistoryView(self.avatars, self.splitter)
        self.history.commitSelected.connect(self._showDetails)
        self.history.commitMenuRequested.connect(self._commitMenu)
        self.details: CommitDetails = CommitDetails(self.avatars, self.splitter)
        self.splitter.addWidget(self.changes)
        self.splitter.addWidget(self.history)
        self.splitter.addWidget(self.details)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 3)
        self.splitter.setStretchFactor(2, 1)
        self.splitter.setSizes([230, 520, 170])
        layout.addWidget(self.splitter, 1)
        return page

    def addActions(self, actions: Iterable[QAction]) -> None:
        '''Commands of the plugin on the panel's toolbar (before Refresh).'''
        for action in actions: self.toolbar.insertAction(self.refreshAction, action)

    # ------------------------------------------------------------------ #
    def setRepo(self, repo: Repo | None) -> None:
        '''Show ``repo``, or the page without a repository for None.'''
        self.repo = repo
        self.pages.setCurrentIndex(PAGE_REPO if (repo is not None) else PAGE_NO_REPO)
        self.details.clear()
        self._watch()
        if (repo is None):
            self.history.setRepo(None)
            self.changes.setStatus(None, None, None)
            self.status = None
        else: self.refresh()

    def refreshSoon(self, *_args: object) -> None: self.timer.start()

    def refresh(self) -> None:
        if (self.repo is None): return
        if (not self.isVisible()):          # nothing to draw: catch up when shown
            self._stale = True
            return
        self._stale = False
        self.timer.stop()
        try: self.status = self.repo.status()
        except GitError as error:
            self.status = None
            self._showMessage(str(error))
            self.history.setRepo(None)
            return
        try: state: str | None = operations.repoState(self.repo.git)
        except GitError: state = None
        self._updateToolbar()
        self.changes.setStatus(self.repo, self.status, state)
        self.history.setRepo(self.repo)
        self._showMessage(self.history.model().error or self._stateMessage(state))
        self._watch()

    def _stateMessage(self, state: str | None) -> str | None:
        if (state is None or self.status is None): return None
        conflicts: int = len(self.status.conflicted)
        if (state == operations.STATE_MERGE):
            if (not conflicts): return tr('Merging: commit to finish the merge.')
            text: str = tr('Merging: {0} file(s) in conflict. Resolve them, stage them and commit.')
            return text.format(conflicts)
        return tr('{0} is in progress: finish it or abort it.').format(stateName(state))

    def _showMessage(self, text: str | None) -> None:
        self.message.setText(text or '')
        self.message.setVisible(bool(text))

    def _updateToolbar(self) -> None:
        status: Status | None = self.status
        if (status is None): return
        if (status.detached): self.branchButton.setText('HEAD {}'.format((status.sha or '')[:7]))
        else: self.branchButton.setText(status.branch or '')
        if (status.upstream):
            self.syncLabel.setText('↓{}  ↑{}'.format(status.behind, status.ahead))
            self.syncLabel.setToolTip(tr('{0}: {1} commit(s) to pull, {2} to push')
                                      .format(status.upstream, status.behind, status.ahead))
        else:
            self.syncLabel.setText('')
            self.syncLabel.setToolTip('')

    def _visibilityChanged(self, visible: bool) -> None:
        if (visible and self._stale): QtCore.QTimer.singleShot(0, self.refresh)

    def showEvent(self, event: QtGui.QShowEvent) -> None:
        super().showEvent(event)
        self._visibilityChanged(True)           # a floating dock does not always say it became visible

    def _watch(self) -> None:
        '''Watch the folders of .git whose change means a new state: HEAD, index, refs.'''
        old: list[str] = self.watcher.directories() + self.watcher.files()
        if (old): self.watcher.removePaths(old)
        if (self.repo is None): return
        gitDir: str = os.path.join(self.repo.root, '.git')
        if (not os.path.isdir(gitDir)): return      # a worktree or submodule: .git is a file; refresh by hand
        paths: list[str] = [gitDir]
        subfolders: tuple[str, ...] = ('refs', os.path.join('refs', 'heads'), os.path.join('refs', 'tags'),
                                       os.path.join('refs', 'remotes'))
        for sub in subfolders:
            folder: str = os.path.join(gitDir, sub)
            if (os.path.isdir(folder)):
                paths.append(folder)
                if (sub.endswith('remotes') or sub.endswith('heads')):
                    for root, dirs, _files in os.walk(folder): paths += [os.path.join(root, name) for name in dirs]
        self.watcher.addPaths(paths)

    # ------------------------------------------------------------------ #
    def _showDetails(self, sha: str) -> None:
        row: Row | None = self.history.model().rowAt(self.history.currentIndex())
        if (row is None or self.repo is None):
            self.details.clear()
            return
        try: self.details.showCommit(row.commit, self.repo.commitDetails(sha))
        except GitError as error:
            self.details.clear()
            self._showMessage(str(error))

    def _commitMenu(self, sha: str, position: QtCore.QPoint) -> None:
        row: Row | None = self.history.model().rowAt(self.history.model().indexOf(sha))
        if (row is None): return
        commit: Commit = row.commit
        menu: QtWidgets.QMenu = QtWidgets.QMenu(self)
        clipboard: QtGui.QClipboard = QtWidgets.QApplication.clipboard()
        menu.addAction(tr('Copy SHA'), lambda: clipboard.setText(commit.sha))
        menu.addAction(tr('Copy Message'), lambda: clipboard.setText(commit.subject))
        menu.addSeparator()
        checkout: QAction = menu.addAction(icon('git_checkout'), tr('Check Out This Commit…'))
        checkout.triggered.connect(lambda: self.checkoutRequested.emit(commit.sha))
        for ref in commit.refs:
            if (ref.kind in ('local', 'remote') and not ref.current):
                action: QAction = menu.addAction(icon('git_switch'), tr('Switch to {0}').format(ref.name))
                action.triggered.connect(lambda _checked = False, name = ref.name: self.switchRequested.emit(name))
        menu.exec(position)
