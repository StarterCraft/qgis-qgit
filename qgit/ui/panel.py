"""The version control panel (a dock widget).

Two pages: before a repository is known, and the repository (for now a summary:
branch, upstream, changed files; the history graph comes next).
"""

import os

from qgis.gui import QgsDockWidget

from ..core.git import GitError
from ..core.i18n import tr
from .qt import QtCore, QtWidgets, Qt

PANEL_NAME = "QGitPanel"            # objectName: QGIS saves and restores docks by it
PAGE_NO_REPO, PAGE_REPO = 0, 1


class VersionControlPanel(QgsDockWidget):
    """The dock "Version Control". ``findRepositoryRequested`` asks the plugin to look for the repository."""

    findRepositoryRequested = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(tr("Version Control"), parent)
        self.setObjectName(PANEL_NAME)
        self.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)
        self.repo = None

        self.pages = QtWidgets.QStackedWidget(self)
        self.pages.addWidget(self._no_repository_page())
        self.pages.addWidget(self._repository_page())
        self.setWidget(self.pages)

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
        form = QtWidgets.QFormLayout()
        self.root_label = QtWidgets.QLabel(page)
        self.branch_label = QtWidgets.QLabel(page)
        self.upstream_label = QtWidgets.QLabel(page)
        self.changes_label = QtWidgets.QLabel(page)
        for label in (self.root_label, self.branch_label, self.upstream_label, self.changes_label):
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            label.setWordWrap(True)
        form.addRow(tr("Repository"), self.root_label)
        form.addRow(tr("Branch"), self.branch_label)
        form.addRow(tr("Upstream"), self.upstream_label)
        form.addRow(tr("Changed files"), self.changes_label)
        layout.addLayout(form)
        refresh = QtWidgets.QPushButton(tr("Refresh"), page)
        refresh.clicked.connect(self.refresh)
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        row.addWidget(refresh)
        layout.addLayout(row)
        note = QtWidgets.QLabel(tr("The history graph comes in the next alpha stage."), page)
        note.setWordWrap(True)
        note.setEnabled(False)
        layout.addWidget(note)
        layout.addStretch(1)
        return page

    # ------------------------------------------------------------------ #
    def set_repo(self, repo):
        """Show ``repo`` (a core.repo.Repo), or the page without a repository for None."""
        self.repo = repo
        self.pages.setCurrentIndex(PAGE_REPO if repo is not None else PAGE_NO_REPO)
        if repo is not None:
            self.refresh()

    def refresh(self):
        if self.repo is None:
            return
        self.root_label.setText(QtCore.QDir.toNativeSeparators(self.repo.root))
        self.root_label.setToolTip(os.path.basename(self.repo.root))
        try:
            status = self.repo.status()
        except GitError as error:
            self.branch_label.setText(str(error))
            self.upstream_label.clear()
            self.changes_label.clear()
            return
        if status.detached:
            self.branch_label.setText(tr("detached HEAD at {0}").format(status.sha[:7]))
        elif status.sha is None:
            self.branch_label.setText("{} ({})".format(status.branch, tr("no commits yet")))
        else:
            self.branch_label.setText(status.branch)
        if status.upstream:
            self.upstream_label.setText("{}  ↑{} ↓{}".format(status.upstream, status.ahead, status.behind))
        else:
            self.upstream_label.setText(tr("none"))
        self.changes_label.setText(str(len(status.files)))
