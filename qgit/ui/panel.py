"""The version control panel (a dock widget). For now only the page shown before a repository is known."""

from qgis.gui import QgsDockWidget

from ..core.i18n import tr
from .qt import QtCore, QtWidgets, Qt

PANEL_NAME = "QGitPanel"            # objectName: QGIS saves and restores docks by it


class VersionControlPanel(QgsDockWidget):
    """The dock "Version Control". ``findRepositoryRequested`` asks the plugin to look for the repository."""

    findRepositoryRequested = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(tr("Version Control"), parent)
        self.setObjectName(PANEL_NAME)
        self.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)

        self.pages = QtWidgets.QStackedWidget(self)
        self.pages.addWidget(self._no_repository_page())
        self.setWidget(self.pages)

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
