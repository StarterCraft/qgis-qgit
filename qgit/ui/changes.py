'''The "Changes" part of the panel: the commit message editor, the staged and the other changed files.

The message editor (the code editor of QGIS) marks the shape of a commit message without ever changing the text:
the characters of the subject past the limit get a warm background, and so does a second
line that holds text (it must be empty, between the subject and the description). A
counter in the corner shows the length of the subject. Enter at the end of the subject
skips to the description, over an empty line.
'''

import os

from qgis.core import QgsSettings
from qgis.gui import QgsCodeEditor
from qgis.PyQt.Qsci import QsciScintilla

from ..core import operations
from ..core.commitMessage import SUBJECT_LIMIT, MessageCheck, checkMessage
from ..core.git import GitError
from ..core.i18n import tr
from ..core.operations import Result
from ..core.repo import FileStatus, Repo, Status
from .details import STATUS_COLORS, STATUS_NAMES
from .qt import QAction, Qt, QtCore, QtGui, QtWidgets, icon

PATH_ROLE: int = Qt.ItemDataRole.UserRole + 1
STAGED_ROLE: int = Qt.ItemDataRole.UserRole + 2
WARM: str = '#f6c177'               # past the limit: the background of the characters
WARM_INDICATOR: int = 8             # the Scintilla indicator that draws it
COUNTER_OVER: str = '#d9434f'
UNTRACKED_COLOR: str = '#2ea56b'
CONFLICT_COLOR: str = '#d9434f'


def subjectLimit() -> int:
    value: object = QgsSettings().value('QGit/commit/subjectLimit', SUBJECT_LIMIT)
    try: return max(10, int(str(value)))
    except ValueError: return SUBJECT_LIMIT


def blockTooLong() -> bool: return str(QgsSettings().value('QGit/commit/blockTooLong', False)).lower() in ('true', '1')


class CommitEditor(QgsCodeEditor):
    '''The commit message, in the code editor of QGIS (its font, colours and undo).

    Scintilla indicators mark the subject past the limit and a second line that holds text;
    the text itself is never changed. ``commitRequested`` on Ctrl+Enter.
    '''

    commitRequested: QtCore.pyqtSignal = QtCore.pyqtSignal()

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent, '', False, False, QgsCodeEditor.Flags())
        self.limit: int = subjectLimit()
        self.setLineNumbersVisible(False)
        self.setFoldingVisible(False)
        self.setWrapMode(QsciScintilla.WrapMode.WrapWord)
        self.setEolMode(QsciScintilla.EolMode.EolUnix)
        self.setCaretLineVisible(False)
        self.indicatorDefine(QsciScintilla.IndicatorStyle.FullBoxIndicator, WARM_INDICATOR)
        self.setIndicatorForegroundColor(QtGui.QColor(WARM), WARM_INDICATOR)
        self.SendScintilla(QsciScintilla.SCI_INDICSETALPHA, WARM_INDICATOR, 110)
        self.SendScintilla(QsciScintilla.SCI_INDICSETOUTLINEALPHA, WARM_INDICATOR, 200)
        self.placeholder: QtWidgets.QLabel = QtWidgets.QLabel(self.viewport())
        self.placeholder.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.placeholder.setContentsMargins(4, 2, 4, 2)
        self.placeholder.setStyleSheet('color: gray;')
        self.placeholder.setFont(QtWidgets.QApplication.font())
        self.counter: QtWidgets.QLabel = QtWidgets.QLabel(self)
        self.counter.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.counter.setContentsMargins(4, 1, 4, 1)
        self.textChanged.connect(self._update)
        self.setLimit(self.limit)

    def setLimit(self, limit: int) -> None:
        self.limit = limit
        self.placeholder.setText(tr('Subject: what changed, up to {0} characters\n\nDescription: why, '
                                    'and anything worth knowing').format(limit))
        self.placeholder.adjustSize()
        self._update()

    def toPlainText(self) -> str: return self.text()

    def setPlainText(self, text: str) -> None: self.setText(text)

    def check(self) -> MessageCheck: return checkMessage(self.text(), self.limit)

    def _lineText(self, line: int) -> str: return self.text(line).rstrip('\r\n') if (line < self.lines()) else ''

    def _update(self) -> None:
        self.clearIndicatorRange(0, 0, max(0, self.lines() - 1), len(self._lineText(self.lines() - 1)), WARM_INDICATOR)
        subject: str = self._lineText(0)
        if (len(subject.rstrip()) > self.limit): self.fillIndicatorRange(0, self.limit, 0, len(subject), WARM_INDICATOR)
        second: str = self._lineText(1)
        if (second.strip()): self.fillIndicatorRange(1, 0, 1, len(second), WARM_INDICATOR)
        check: MessageCheck = self.check()
        self.placeholder.setVisible(not self.text())
        self.counter.setText('{}/{}'.format(check.subjectLength, self.limit))
        color: str = COUNTER_OVER if (check.tooLong) else 'gray'
        self.counter.setStyleSheet('color: {}; font-weight: {};'.format(color, 'bold' if (check.tooLong) else 'normal'))
        tips: list[str] = []
        if (check.tooLong): tips.append(tr('The subject is longer than {0} characters.').format(self.limit))
        if (check.secondLineUsed): tips.append(tr('Leave the second line empty: it separates the subject from the '
                                                  'description.'))
        self.counter.setToolTip('\n'.join(tips))
        self.counter.adjustSize()
        self._placeCounter()

    def _placeCounter(self) -> None:
        viewport: QtCore.QRect = self.viewport().geometry()
        self.counter.move(viewport.right() - self.counter.width() - 2, viewport.bottom() - self.counter.height() - 1)

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        super().resizeEvent(event)
        self._placeCounter()

    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        enter: bool = event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        if (enter and event.modifiers() & Qt.KeyboardModifier.ControlModifier):
            self.commitRequested.emit()
            return
        line: int
        index: int
        line, index = self.getCursorPosition()
        if (enter and not event.modifiers() and not self.hasSelectedText() and line == 0
                and index == len(self._lineText(0))):
            self._skipToDescription()
            return
        super().keyPressEvent(event)

    def _skipToDescription(self) -> None:
        '''Enter at the end of the subject: to the description, over the empty second line.'''
        if (self.lines() < 2 or self._lineText(1).strip()): self.insertAt('\n\n', 0, len(self._lineText(0)))
        elif (self.lines() < 3): self.insertAt('\n', 1, 0)
        self.setCursorPosition(2, 0)


class ChangesView(QtWidgets.QWidget):
    '''The message, the Commit button and the changed files (staged first).

    Staging is done here (it is quick and local); ``commitRequested(message)`` goes to the
    plugin, which saves the project first if needed; ``changed`` after staging.
    '''

    commitRequested: QtCore.pyqtSignal = QtCore.pyqtSignal(str)
    changed: QtCore.pyqtSignal = QtCore.pyqtSignal()
    errorRaised: QtCore.pyqtSignal = QtCore.pyqtSignal(str)

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.repo: Repo | None = None
        self.status: Status | None = None
        self.state: str | None = None
        layout: QtWidgets.QVBoxLayout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 2)
        layout.setSpacing(4)

        self.editor: CommitEditor = CommitEditor(self)
        self.editor.setFixedHeight(self.editor.fontMetrics().lineSpacing() * 4 + 12)
        self.editor.textChanged.connect(self._updateButton)
        self.editor.commitRequested.connect(self._commit)
        layout.addWidget(self.editor)

        row: QtWidgets.QHBoxLayout = QtWidgets.QHBoxLayout()
        row.setSpacing(4)
        self.commitButton: QtWidgets.QPushButton = QtWidgets.QPushButton(icon('git_commit'), tr('Commit'), self)
        self.commitButton.setToolTip(tr('Commit the staged changes (Ctrl+Enter)'))
        self.commitButton.clicked.connect(self._commit)
        row.addWidget(self.commitButton, 1)
        self.stageAllButton: QtWidgets.QToolButton = self._toolButton('+', tr('Stage all changes'), self.stageAll)
        self.unstageAllButton: QtWidgets.QToolButton = self._toolButton('−', tr('Unstage all changes'),
                                                                        self.unstageAll)
        row.addWidget(self.stageAllButton)
        row.addWidget(self.unstageAllButton)
        layout.addLayout(row)

        self.files: QtWidgets.QTreeWidget = QtWidgets.QTreeWidget(self)
        self.files.setHeaderHidden(True)
        self.files.setColumnCount(2)
        self.files.setRootIsDecorated(True)
        self.files.setIndentation(12)
        self.files.setUniformRowHeights(True)
        self.files.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.files.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.files.customContextMenuRequested.connect(self._menu)
        self.files.itemDoubleClicked.connect(self._toggle)
        self.files.header().setStretchLastSection(False)
        self.files.header().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.files.header().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.files, 1)
        self._updateButton()

    def _toolButton(self, text: str, tip: str, slot: object) -> QtWidgets.QToolButton:
        button: QtWidgets.QToolButton = QtWidgets.QToolButton(self)
        button.setText(text)
        button.setToolTip(tip)
        button.setAutoRaise(True)
        button.clicked.connect(slot)
        return button

    # ------------------------------------------------------------------ #
    def setStatus(self, repo: Repo | None, status: Status | None, state: str | None) -> None:
        '''Show the changed files of ``status``; the message of a merge in progress fills an empty editor.'''
        self.repo = repo
        self.status = status
        merging: bool = state == operations.STATE_MERGE and state != self.state
        if (merging and repo is not None and not self.editor.toPlainText().strip()):
            self.editor.setPlainText(self._mergeMessage(repo))
        self.state = state
        selected: set[tuple[str, bool]] = {(item.data(0, PATH_ROLE), bool(item.data(0, STAGED_ROLE)))
                                           for item in self.files.selectedItems()}
        self.files.clear()
        files: list[FileStatus] = status.files if (status is not None) else []
        staged: list[FileStatus] = [item for item in files if (item.staged)]
        unstaged: list[FileStatus] = [item for item in files if (item.unstaged)]
        if (not files):
            empty: QtWidgets.QTreeWidgetItem = QtWidgets.QTreeWidgetItem([tr('No changes')])
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            self.files.addTopLevelItem(empty)
        for title, group, isStaged in ((tr('Staged Changes'), staged, True), (tr('Changes'), unstaged, False)):
            if (not group): continue
            section: QtWidgets.QTreeWidgetItem = QtWidgets.QTreeWidgetItem(['{} ({})'.format(title, len(group))])
            section.setData(0, STAGED_ROLE, isStaged)
            font: QtGui.QFont = section.font(0)
            font.setBold(True)
            section.setFont(0, font)
            section.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.files.addTopLevelItem(section)
            for change in group:
                letter: str
                color: str
                name: str
                letter, color, name = self._letter(change, isStaged)
                item: QtWidgets.QTreeWidgetItem = QtWidgets.QTreeWidgetItem([self._label(change.path), letter])
                item.setToolTip(0, change.path + ('\n← ' + change.oldPath if (change.oldPath) else ''))
                item.setToolTip(1, name)
                item.setForeground(1, QtGui.QBrush(QtGui.QColor(color)))
                letterFont: QtGui.QFont = item.font(1)
                letterFont.setBold(True)
                item.setFont(1, letterFont)
                item.setData(0, PATH_ROLE, change.path)
                item.setData(0, STAGED_ROLE, isStaged)
                section.addChild(item)
                if ((change.path, isStaged) in selected): item.setSelected(True)
            section.setExpanded(True)
        self.stageAllButton.setEnabled(bool(unstaged))
        self.unstageAllButton.setEnabled(bool(staged))
        self._updateButton()

    @staticmethod
    def _mergeMessage(repo: Repo) -> str:
        try: path: str = os.path.join(operations.gitDir(repo.git), 'MERGE_MSG')
        except GitError: return ''
        try:
            with open(path, encoding = 'utf-8', errors = 'replace') as handle:
                return '\n'.join(line for line in handle.read().splitlines() if (not line.startswith('#'))).strip()
        except OSError: return ''

    @staticmethod
    def _label(path: str) -> str:
        folder: str
        name: str
        folder, name = os.path.split(path)
        return '{}  —  {}'.format(name, folder) if (folder) else name

    @staticmethod
    def _letter(change: FileStatus, staged: bool) -> tuple[str, str, str]:
        if (change.conflicted): return '!', CONFLICT_COLOR, tr('Conflict')
        if (change.untracked): return 'U', UNTRACKED_COLOR, tr('New, not tracked yet')
        letter: str = change.index if (staged) else change.worktree
        return letter, STATUS_COLORS.get(letter, '#888888'), tr(STATUS_NAMES.get(letter, letter))

    def _updateButton(self) -> None:
        check: MessageCheck = self.editor.check()
        blocked: bool = check.tooLong and blockTooLong()
        anything: bool = (self.status is not None and not self.status.clean) or self.state == operations.STATE_MERGE
        self.commitButton.setEnabled(self.repo is not None and not check.empty and not blocked and anything)
        if (check.empty): self.commitButton.setToolTip(tr('Write the subject of the commit first'))
        elif (blocked): self.commitButton.setToolTip(tr('The subject is longer than {0} characters.')
                                                     .format(self.editor.limit))
        else: self.commitButton.setToolTip(tr('Commit the staged changes (Ctrl+Enter)'))

    def _commit(self) -> None:
        if (self.commitButton.isEnabled()): self.commitRequested.emit(self.editor.toPlainText())

    def clearMessage(self) -> None: self.editor.clear()

    def focusMessage(self) -> None:
        self.editor.setFocus(Qt.FocusReason.OtherFocusReason)
        self.editor.setCursorPosition(self.editor.lines() - 1, len(self.editor.text(self.editor.lines() - 1)))

    # ------------------------------------------------------------------ #
    def _paths(self, items: list[QtWidgets.QTreeWidgetItem]) -> list[str]:
        return [item.data(0, PATH_ROLE) for item in items if (item.data(0, PATH_ROLE))]

    def _apply(self, result: Result) -> None:
        if (not result.ok): self.errorRaised.emit(result.output)
        self.changed.emit()

    def stage(self, paths: list[str]) -> None:
        if (self.repo is not None and paths): self._apply(operations.stage(self.repo.git, paths))

    def unstage(self, paths: list[str]) -> None:
        if (self.repo is not None and paths): self._apply(operations.unstage(self.repo.git, paths))

    def stageAll(self) -> None:
        if (self.repo is not None): self._apply(operations.stageAll(self.repo.git))

    def unstageAll(self) -> None:
        if (self.repo is None or self.status is None): return
        self.unstage([item.path for item in self.status.files if (item.staged)])

    def _toggle(self, item: QtWidgets.QTreeWidgetItem, _column: int) -> None:
        path: str | None = item.data(0, PATH_ROLE)
        if (not path): return
        if (item.data(0, STAGED_ROLE)): self.unstage([path])
        else: self.stage([path])

    def _menu(self, position: QtCore.QPoint) -> None:
        items: list[QtWidgets.QTreeWidgetItem] = self.files.selectedItems()
        clicked: QtWidgets.QTreeWidgetItem | None = self.files.itemAt(position)
        if (clicked is not None and clicked not in items): items = [clicked]
        toStage: list[str] = self._paths([item for item in items if (not item.data(0, STAGED_ROLE))])
        toUnstage: list[str] = self._paths([item for item in items if (item.data(0, STAGED_ROLE))])
        menu: QtWidgets.QMenu = QtWidgets.QMenu(self)
        if (toStage):
            stage: QAction = menu.addAction(tr('Stage'))
            stage.triggered.connect(lambda: self.stage(toStage))
        if (toUnstage):
            unstage: QAction = menu.addAction(tr('Unstage'))
            unstage.triggered.connect(lambda: self.unstage(toUnstage))
        paths: list[str] = toStage + toUnstage
        if (paths and self.repo is not None):
            menu.addSeparator()
            root: str = self.repo.root
            copy: QAction = menu.addAction(tr('Copy Path'))
            copy.triggered.connect(lambda: QtWidgets.QApplication.clipboard().setText(
                '\n'.join(os.path.normpath(os.path.join(root, path)) for path in paths)))
            folder: QAction = menu.addAction(tr('Open Containing Folder'))
            folder.triggered.connect(lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(
                os.path.dirname(os.path.join(root, paths[0])))))
        menu.addSeparator()
        menu.addAction(tr('Stage All'), self.stageAll).setEnabled(self.stageAllButton.isEnabled())
        menu.addAction(tr('Unstage All'), self.unstageAll).setEnabled(self.unstageAllButton.isEnabled())
        menu.exec(self.files.viewport().mapToGlobal(position))
