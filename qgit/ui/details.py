'''Details of the selected commit: author, date, SHA, parents, full message, changed files.'''

import html

from ..core import avatarSource
from ..core.i18n import tr
from ..core.log import Commit
from ..core.log import CommitDetails as CommitInfo
from .avatars import AvatarProvider
from .historyView import formatTime
from .qt import QAction, Qt, QtCore, QtGui, QtWidgets

STATUS_COLORS: dict[str, str] = {'A': '#2ea56b', 'M': '#e8711c', 'D': '#d9434f', 'R': '#1a85ff', 'C': '#1a85ff',
                                 'T': '#8a5fd1'}
STATUS_NAMES: dict[str, str] = {'A': 'Added', 'M': 'Modified', 'D': 'Deleted', 'R': 'Renamed', 'C': 'Copied',
                                'T': 'Type changed'}
PATH_ROLE: int = Qt.ItemDataRole.UserRole + 1
AVATAR_SIZE: int = 40


class CommitDetails(QtWidgets.QWidget):
    '''``fileActivated(sha, path)`` on a double click on a file.'''

    fileActivated: QtCore.pyqtSignal = QtCore.pyqtSignal(str, str)

    def __init__(self, avatars: AvatarProvider | None = None, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.avatars: AvatarProvider | None = avatars
        self.sha: str | None = None
        self.commit: Commit | None = None
        layout: QtWidgets.QVBoxLayout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        top: QtWidgets.QHBoxLayout = QtWidgets.QHBoxLayout()
        self.avatar: QtWidgets.QLabel = QtWidgets.QLabel(self)
        self.avatar.setFixedSize(AVATAR_SIZE, AVATAR_SIZE)
        self.avatar.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.avatar.customContextMenuRequested.connect(self._avatarMenu)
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
        if (avatars is not None): avatars.changed.connect(self._showAvatar)
        self.clear()

    def clear(self) -> None:
        self.sha = None
        self.commit = None
        self.avatar.clear()
        self.avatar.setToolTip('')
        self.header.setText('')
        self.message.clear()
        self.files.clear()

    def showCommit(self, commit: Commit, details: CommitInfo) -> None:
        self.sha = commit.sha
        self.commit = commit
        self._showAvatar()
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

    def _showAvatar(self) -> None:
        '''The author's avatar in a circle (again when the provider got a better picture).'''
        commit: Commit | None = self.commit
        if (self.avatars is None or commit is None): return
        picture: QtGui.QPixmap = self.avatars.pixmap(commit.authorEmail, commit.authorName, AVATAR_SIZE,
                                                     self.devicePixelRatioF())
        rounded: QtGui.QPixmap = QtGui.QPixmap(picture.size())
        rounded.setDevicePixelRatio(picture.devicePixelRatio())
        rounded.fill(Qt.GlobalColor.transparent)
        painter: QtGui.QPainter = QtGui.QPainter(rounded)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        clip: QtGui.QPainterPath = QtGui.QPainterPath()
        clip.addEllipse(QtCore.QRectF(0, 0, AVATAR_SIZE, AVATAR_SIZE))
        painter.setClipPath(clip)
        painter.drawPixmap(0, 0, picture)
        painter.end()
        self.avatar.setPixmap(rounded)
        self.avatar.setToolTip(tr('Right-click to change the avatar of {0}').format(commit.authorEmail))

    # ------------------------------------------------------------------ #
    #  Changing the avatar of an address
    # ------------------------------------------------------------------ #
    def _avatarMenu(self, position: QtCore.QPoint) -> None:
        if (self.avatars is None or self.commit is None): return
        email: str = self.commit.authorEmail
        menu: QtWidgets.QMenu = QtWidgets.QMenu(self)
        menu.addAction(tr('Choose a Picture for {0}…').format(email), self.choosePicture)
        menu.addAction(tr('Use a Picture from the Web…'), self.choosePictureUrl)
        menu.addAction(tr('Use the Avatar of Another Address…'), self.chooseOtherAddress)
        menu.addSeparator()
        reset: QAction = menu.addAction(tr('Reset the Avatar'), self.resetAvatar)
        reset.setEnabled(self.avatars.overrideOf(email) is not None)
        menu.exec(self.avatar.mapToGlobal(position))

    def choosePicture(self) -> None:
        if (self.avatars is None or self.commit is None): return
        email: str = self.commit.authorEmail
        path: str = QtWidgets.QFileDialog.getOpenFileName(self, tr('Avatar of {0}').format(email), '',
                                                          tr('Pictures (*.png *.jpg *.jpeg *.gif *.bmp *.webp)'))[0]
        if (path and not self.avatars.setPicture(email, path)):
            QtWidgets.QMessageBox.warning(self, 'QGit', tr('Could not read the picture {0}.').format(path))

    def choosePictureUrl(self) -> None:
        if (self.avatars is None or self.commit is None): return
        email: str = self.commit.authorEmail
        current: str = self.avatars.overrideOf(email) or ''
        text: str
        ok: bool
        text, ok = QtWidgets.QInputDialog.getText(self, tr('Avatar of {0}').format(email),
                                                  tr('Web address of the picture:'), text = current)
        if (ok and text.strip()):
            if (avatarSource.parseOverride(text) == avatarSource.Override(avatarSource.SOURCE_URL, text.strip())):
                self.avatars.setOverride(email, text)
            else: QtWidgets.QMessageBox.warning(self, 'QGit', tr('{0} is not a web address.').format(text.strip()))

    def chooseOtherAddress(self) -> None:
        if (self.avatars is None or self.commit is None): return
        email: str = self.commit.authorEmail
        text: str
        ok: bool
        text, ok = QtWidgets.QInputDialog.getText(self, tr('Avatar of {0}').format(email),
                                                  tr('Show the avatar of this address:'))
        if (ok and text.strip()):
            override: avatarSource.Override | None = avatarSource.parseOverride(text)
            if (override is not None and override.kind == avatarSource.SOURCE_EMAIL):
                self.avatars.setOverride(email, text)
            else: QtWidgets.QMessageBox.warning(self, 'QGit', tr('{0} is not an email address.').format(text.strip()))

    def resetAvatar(self) -> None:
        if (self.avatars is None or self.commit is None): return
        self.avatars.setOverride(self.commit.authorEmail, None)

    def _activated(self, item: QtWidgets.QTreeWidgetItem, _column: int) -> None:
        if (self.sha): self.fileActivated.emit(self.sha, item.data(0, PATH_ROLE))
