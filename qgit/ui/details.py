'''Details of the selected commit: author, date, SHA, parents, full message, changed files.'''

import html

from ..core.i18n import tr
from ..core.log import Commit
from ..core.log import CommitDetails as CommitInfo
from .avatars import AvatarProvider
from .historyView import formatTime
from .qt import Qt, QtCore, QtGui, QtWidgets

STATUS_COLORS: dict[str, str] = {'A': '#2ea56b', 'M': '#e8711c', 'D': '#d9434f', 'R': '#1a85ff', 'C': '#1a85ff',
                                 'T': '#8a5fd1'}
STATUS_NAMES: dict[str, str] = {'A': 'Added', 'M': 'Modified', 'D': 'Deleted', 'R': 'Renamed', 'C': 'Copied',
                                'T': 'Type changed'}
PATH_ROLE: int = Qt.ItemDataRole.UserRole + 1


class CommitDetails(QtWidgets.QWidget):
    '''``fileActivated(sha, path)`` on a double click on a file.'''

    fileActivated: QtCore.pyqtSignal = QtCore.pyqtSignal(str, str)

    def __init__(self, avatars: AvatarProvider | None = None, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.avatars: AvatarProvider | None = avatars
        self.sha: str | None = None
        layout: QtWidgets.QVBoxLayout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        top: QtWidgets.QHBoxLayout = QtWidgets.QHBoxLayout()
        self.avatar: QtWidgets.QLabel = QtWidgets.QLabel(self)
        self.avatar.setFixedSize(40, 40)
        top.addWidget(self.avatar, 0, Qt.AlignmentFlag.AlignTop)
        self.header: QtWidgets.QLabel = QtWidgets.QLabel(self)
        self.header.setWordWrap(True)
        self.header.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.header.setTextFormat(Qt.TextFormat.RichText)
        top.addWidget(self.header, 1)
        layout.addLayout(top)
        self.message: QtWidgets.QPlainTextEdit = QtWidgets.QPlainTextEdit(self)
        self.message.setReadOnly(True)
        self.message.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.message.setMaximumHeight(110)
        layout.addWidget(self.message)
        self.files: QtWidgets.QTreeWidget = QtWidgets.QTreeWidget(self)
        self.files.setRootIsDecorated(False)
        self.files.setHeaderHidden(True)
        self.files.setColumnCount(2)
        self.files.itemDoubleClicked.connect(self._activated)
        layout.addWidget(self.files, 1)
        self.clear()

    def clear(self) -> None:
        self.sha = None
        self.avatar.clear()
        self.header.setText('')
        self.message.clear()
        self.files.clear()

    def showCommit(self, commit: Commit, details: CommitInfo) -> None:
        self.sha = commit.sha
        if (self.avatars is not None):
            picture: QtGui.QPixmap = self.avatars.pixmap(commit.authorEmail, commit.authorName, 40,
                                                         self.devicePixelRatioF())
            rounded: QtGui.QPixmap = QtGui.QPixmap(picture.size())
            rounded.setDevicePixelRatio(picture.devicePixelRatio())
            rounded.fill(Qt.GlobalColor.transparent)
            painter: QtGui.QPainter = QtGui.QPainter(rounded)
            painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            clip: QtGui.QPainterPath = QtGui.QPainterPath()
            clip.addEllipse(QtCore.QRectF(0, 0, 40, 40))
            painter.setClipPath(clip)
            painter.drawPixmap(0, 0, picture)
            painter.end()
            self.avatar.setPixmap(rounded)
        lines: list[str] = ['<b>{}</b> &lt;{}&gt;'.format(html.escape(commit.authorName),
                                                          html.escape(commit.authorEmail)),
                            html.escape(formatTime(commit.authorTime))]
        if (commit.committerEmail != commit.authorEmail or commit.committerName != commit.authorName):
            lines.append(html.escape(tr('committed by {0}').format(commit.committerName)))
        lines.append('<code>{}</code>'.format(commit.sha))
        if (commit.parents):
            lines.append(html.escape(tr('Parents: {0}').format(', '.join(p[:7] for p in commit.parents))))
        self.header.setText('<br>'.join(lines))
        self.message.setPlainText(details.message)
        self.files.clear()
        for change in details.files:
            shown: str = change.path if (not change.oldPath) else '{}  ←  {}'.format(change.path, change.oldPath)
            item: QtWidgets.QTreeWidgetItem = QtWidgets.QTreeWidgetItem([change.status, shown])
            item.setForeground(0, QtGui.QBrush(QtGui.QColor(STATUS_COLORS.get(change.status, '#888888'))))
            font: QtGui.QFont = item.font(0)
            font.setBold(True)
            item.setFont(0, font)
            item.setToolTip(0, tr(STATUS_NAMES.get(change.status, change.status)))
            item.setData(0, PATH_ROLE, change.path)
            self.files.addTopLevelItem(item)
        self.files.resizeColumnToContents(0)

    def _activated(self, item: QtWidgets.QTreeWidgetItem, _column: int) -> None:
        if (self.sha): self.fileActivated.emit(self.sha, item.data(0, PATH_ROLE))
