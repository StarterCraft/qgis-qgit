'''Choosing a branch to switch to: the local branches first, then the remote ones without a local branch.'''

from dataclasses import dataclass

from ..core.i18n import tr
from ..core.repo import Branch
from .historyView import formatTime
from .qt import Qt, QtGui, QtWidgets, icon

BRANCH_ROLE: int = Qt.ItemDataRole.UserRole + 1


@dataclass
class SwitchChoice:
    name: str                       # a local branch, a remote branch ("origin/x") or the new branch
    remote: bool = False
    create: bool = False            # a new branch, started at HEAD


class SwitchDialog(QtWidgets.QDialog):

    def __init__(self, branches: list[Branch], parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr('Switch Branch'))
        self.setWindowIcon(icon('git_switch'))
        self.resize(460, 420)
        self.choice: SwitchChoice | None = None
        localNames: set[str] = {branch.name for branch in branches if (not branch.remote)}
        layout: QtWidgets.QVBoxLayout = QtWidgets.QVBoxLayout(self)

        self.filter: QtWidgets.QLineEdit = QtWidgets.QLineEdit(self)
        self.filter.setPlaceholderText(tr('Filter, or the name of a new branch'))
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self._filter)
        layout.addWidget(self.filter)

        self.list: QtWidgets.QTreeWidget = QtWidgets.QTreeWidget(self)
        self.list.setRootIsDecorated(False)
        self.list.setHeaderLabels([tr('Branch'), tr('Last commit')])
        self.list.setUniformRowHeights(True)
        self.list.itemDoubleClicked.connect(lambda _item, _column: self._accept())
        self.list.currentItemChanged.connect(lambda _current, _previous: self._updateButtons())
        ordered: list[Branch] = sorted(branches, key = lambda branch: (branch.remote, not branch.current,
                                                                         -branch.date))
        for branch in ordered:
            if (branch.remote and branch.name.split('/', 1)[-1] in localNames): continue    # listed as local
            text: str = branch.name
            if (branch.current): text += '  ' + tr('(current)')
            if (branch.gone): text += '  ' + tr('(gone on the remote)')
            item: QtWidgets.QTreeWidgetItem = QtWidgets.QTreeWidgetItem([text, '{}  {}'.format(
                formatTime(branch.date), branch.subject)])
            item.setIcon(0, icon('git_pull' if (branch.remote) else 'git_switch'))
            item.setToolTip(0, tr('A branch of the remote: switching creates a local branch that tracks it')
                            if (branch.remote) else branch.name)
            item.setData(0, BRANCH_ROLE, branch)
            if (branch.current): item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            self.list.addTopLevelItem(item)
        self.list.resizeColumnToContents(0)
        layout.addWidget(self.list, 1)

        buttons: QtWidgets.QDialogButtonBox = QtWidgets.QDialogButtonBox(self)
        self.switchButton: QtWidgets.QPushButton = buttons.addButton(tr('Switch'),
                                                                    QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        self.createButton: QtWidgets.QPushButton = buttons.addButton(tr('Create Branch'),
                                                                    QtWidgets.QDialogButtonBox.ButtonRole.ActionRole)
        self.createButton.setToolTip(tr('A new branch at the current commit, with the name typed above'))
        buttons.addButton(QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        self.switchButton.clicked.connect(self._accept)
        self.createButton.clicked.connect(self._create)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._updateButtons()

    def _filter(self, text: str) -> None:
        needle: str = text.strip().lower()
        first: QtWidgets.QTreeWidgetItem | None = None
        for number in range(self.list.topLevelItemCount()):
            item: QtWidgets.QTreeWidgetItem = self.list.topLevelItem(number)
            branch: Branch = item.data(0, BRANCH_ROLE)
            shown: bool = needle in branch.name.lower()
            item.setHidden(not shown)
            if (shown and first is None and not branch.current): first = item
        self.list.setCurrentItem(first)
        self._updateButtons()

    def _selected(self) -> Branch | None:
        item: QtWidgets.QTreeWidgetItem | None = self.list.currentItem()
        if (item is None or item.isHidden()): return None
        branch: Branch = item.data(0, BRANCH_ROLE)
        return None if (branch.current) else branch

    def _updateButtons(self) -> None:
        self.switchButton.setEnabled(self._selected() is not None)
        name: str = self.filter.text().strip()
        taken: bool = any(self.list.topLevelItem(number).data(0, BRANCH_ROLE).name == name
                          for number in range(self.list.topLevelItemCount()))
        self.createButton.setEnabled(bool(name) and not taken and ' ' not in name)

    def _accept(self) -> None:
        branch: Branch | None = self._selected()
        if (branch is None): return
        self.choice = SwitchChoice(branch.name, branch.remote)
        self.accept()

    def _create(self) -> None:
        self.choice = SwitchChoice(self.filter.text().strip(), create = True)
        self.accept()

    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        if (event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up) and self.filter.hasFocus()):
            self.list.setFocus()
            QtWidgets.QApplication.sendEvent(self.list, event)
            return
        super().keyPressEvent(event)
