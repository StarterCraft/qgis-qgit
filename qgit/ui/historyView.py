'''The history list: a model of the laid-out commits and a view with two layouts.

* Wide (like GitKraken): columns Branch / Tag | Graph | Message | Author | Date | SHA,
  avatars in the nodes, badges on the left joined to their commit by a line.
* Compact (like the graph of VS Code), for a narrow dock: the graph, then the message
  with the author in grey and the badges at the right end.

The view switches by itself with its width.
'''

import math
from typing import Any

from ..core.graph import CENTER, GraphLayout, Row
from ..core.i18n import tr
from ..core.log import Commit
from ..core.repo import Repo
from . import painting
from .avatars import AvatarProvider
from .qt import Qt, QtCore, QtGui, QtWidgets

COL_REFS: int = 0
COL_GRAPH: int = 1
COL_MESSAGE: int = 2
COL_AUTHOR: int = 3
COL_DATE: int = 4
COL_SHA: int = 5
ROW_ROLE: int = Qt.ItemDataRole.UserRole + 1
PAGE_SIZE: int = 500
COMPACT_BELOW: int = 620            # px: narrower than this, the compact layout
# at most this part of the width for the graph; more lanes are squeezed. Compact rows put their text right
# after their own lanes, so only the rows with most lanes reach this width: it can be larger there.
GRAPH_SHARE: float = 0.4
GRAPH_SHARE_COMPACT: float = 0.6
TEXT_GAP: int = 6                   # px between the node (or the last line across) and the text
BACKDROP_ALPHA: int = 165           # the lines passing under the text show through, softened
FADE: float = 10.0                  # px: the softening fades in and out at the ends of the text


def formatTime(seconds: int, locale: QtCore.QLocale | None = None) -> str:
    locale = locale or QtCore.QLocale()
    moment: QtCore.QDateTime = QtCore.QDateTime.fromSecsSinceEpoch(int(seconds))
    sameYear: bool = moment.date().year() == QtCore.QDate.currentDate().year()
    return locale.toString(moment, 'd MMM, HH:mm' if (sameYear) else 'd MMM yyyy, HH:mm')


class HistoryModel(QtCore.QAbstractTableModel):
    '''Rows of core.graph for one repository, loaded page by page as the view scrolls.'''

    HEADERS: tuple[str, ...] = ('Branch / Tag', 'Graph', 'Commit Message', 'Author', 'Date', 'SHA')

    def __init__(self, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self.repo: Repo | None = None
        self.rows: list[Row] = []
        self.headSha: str | None = None
        self.lanes: int = 1
        self._layout: GraphLayout | None = None
        self._more: bool = False
        self.error: str | None = None

    # ------------------------------------------------------------------ #
    def setRepo(self, repo: Repo | None) -> None:
        self.beginResetModel()
        self.repo = repo
        self.rows = []
        self.lanes = 1
        self.error = None
        self.headSha = None
        self._more = False
        self._layout = None
        if (repo is not None):
            try:
                self.headSha = repo.headSha()
                self._layout = GraphLayout(self.headSha)
                self._add(self._nextPage())
            except Exception as error:  # noqa: BLE001 - shown in the panel instead of the history
                self.error = str(error)
                self.rows = []
        self.endResetModel()

    def _nextPage(self) -> list[Row]:
        assert self.repo is not None and self._layout is not None
        commits: list[Commit] = self.repo.log(maxCount = PAGE_SIZE, skip = len(self.rows))
        self._more = len(commits) == PAGE_SIZE
        return self._layout.add(commits)

    def _add(self, rows: list[Row]) -> None:
        self.rows.extend(rows)
        self.lanes = max([self.lanes] + [row.width for row in rows])

    def canFetchMore(self, parent: QtCore.QModelIndex = QtCore.QModelIndex()) -> bool:
        return not parent.isValid() and self._more

    def fetchMore(self, parent: QtCore.QModelIndex = QtCore.QModelIndex()) -> None:
        if (parent.isValid() or not self._more): return
        rows: list[Row]
        try: rows = self._nextPage()
        except Exception as error:      # noqa: BLE001 - the repository went away: stop loading
            self._more = False
            self.error = str(error)
            return
        if (rows):
            start: int = len(self.rows)
            self.beginInsertRows(QtCore.QModelIndex(), start, start + len(rows) - 1)
            self._add(rows)
            self.endInsertRows()

    # ------------------------------------------------------------------ #
    def rowCount(self, parent: QtCore.QModelIndex = QtCore.QModelIndex()) -> int:
        return 0 if (parent.isValid()) else len(self.rows)

    def columnCount(self, parent: QtCore.QModelIndex = QtCore.QModelIndex()) -> int:
        return 0 if (parent.isValid()) else len(self.HEADERS)

    def headerData(self, section: int, orientation: Qt.Orientation,
                   role: int = Qt.ItemDataRole.DisplayRole) -> str | None:
        if (orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole):
            return tr(self.HEADERS[section])
        return None

    def rowAt(self, index: QtCore.QModelIndex) -> Row | None:
        return self.rows[index.row()] if (index.isValid() and index.row() < len(self.rows)) else None

    def indexOf(self, sha: str) -> QtCore.QModelIndex:
        for number, row in enumerate(self.rows):
            if (row.commit.sha == sha): return self.index(number, COL_MESSAGE)
        return QtCore.QModelIndex()

    def data(self, index: QtCore.QModelIndex,
             role: int = Qt.ItemDataRole.DisplayRole) -> Any:  # noqa: ANN401 - a QVariant: any type
        row: Row | None = self.rowAt(index)
        if (row is None): return None
        commit: Commit = row.commit
        column: int = index.column()
        if (role == ROW_ROLE): return row
        if (role == Qt.ItemDataRole.DisplayRole):
            if (column == COL_REFS): return ', '.join(ref.name for ref in commit.refs)
            if (column == COL_MESSAGE): return commit.subject
            if (column == COL_AUTHOR): return commit.authorName
            if (column == COL_DATE): return formatTime(commit.authorTime)
            if (column == COL_SHA): return commit.short
            return None
        if (role == Qt.ItemDataRole.ToolTipRole):
            return '{}\n{} <{}>\n{}\n{}'.format(commit.subject, commit.authorName, commit.authorEmail,
                                                formatTime(commit.authorTime), commit.sha)
        return None


# --------------------------------------------------------------------------- #
#  Delegates
# --------------------------------------------------------------------------- #
class _Delegate(QtWidgets.QStyledItemDelegate):
    '''Common part: the item background (selection, hover) and the tint of the HEAD row.'''

    def __init__(self, view: 'HistoryView') -> None:
        super().__init__(view)
        self.view: HistoryView = view

    def sizeHint(self, option: QtWidgets.QStyleOptionViewItem, index: QtCore.QModelIndex) -> QtCore.QSize:
        return QtCore.QSize(10, self.view.rowHeight())

    def background(self, painter: QtGui.QPainter, option: QtWidgets.QStyleOptionViewItem,
                   index: QtCore.QModelIndex) -> Row | None:
        opt: QtWidgets.QStyleOptionViewItem = QtWidgets.QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ''
        opt.icon = QtGui.QIcon()
        style: QtWidgets.QStyle = opt.widget.style() if (opt.widget is not None) else QtWidgets.QApplication.style()
        style.drawControl(QtWidgets.QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        row: Row | None = index.data(ROW_ROLE)
        if (row is not None and self.isHead(row) and not self.selected(option)):
            tint: QtGui.QColor = painting.laneColor(row.color)
            tint.setAlpha(34)
            painter.fillRect(option.rect, tint)
        return row

    def isHead(self, row: Row) -> bool: return row.commit.sha == self.view.model().headSha

    def paintGraph(self, painter: QtGui.QPainter, rect: QtCore.QRect, option: QtWidgets.QStyleOptionViewItem,
                   row: Row) -> None:
        '''Lines and node of ``row`` in ``rect`` (its left edge is lane 0).'''
        metrics: painting.Metrics = self.view.metrics()
        painting.drawEdges(painter, rect, metrics, row)
        commit: Commit = row.commit
        avatar: QtGui.QPixmap | None = None
        if (self.view.avatars is not None and not commit.isMerge and metrics.avatars):
            avatar = self.view.avatars.pixmap(commit.authorEmail, commit.authorName, int(metrics.nodeRadius * 2),
                                              self.view.devicePixelRatioF())
        base: QtGui.QColor = option.palette.color(QtGui.QPalette.ColorRole.Base)
        painting.drawNode(painter, rect, metrics, row, avatar, base, self.isHead(row))

    @staticmethod
    def selected(option: QtWidgets.QStyleOptionViewItem) -> bool:
        return bool(option.state & QtWidgets.QStyle.StateFlag.State_Selected)

    def textColor(self, option: QtWidgets.QStyleOptionViewItem, secondary: bool = False) -> QtGui.QColor:
        palette: QtGui.QPalette = option.palette
        if (self.selected(option)): return palette.color(QtGui.QPalette.ColorRole.HighlightedText)
        if (secondary): return palette.color(QtGui.QPalette.ColorRole.PlaceholderText)
        return palette.color(QtGui.QPalette.ColorRole.Text)


class GraphDelegate(_Delegate):

    def paint(self, painter: QtGui.QPainter, option: QtWidgets.QStyleOptionViewItem,
              index: QtCore.QModelIndex) -> None:
        row: Row | None = self.background(painter, option, index)
        if (row is None): return
        metrics: painting.Metrics = self.view.metrics()
        rect: QtCore.QRect = option.rect
        painter.save()
        painter.setClipRect(rect)
        wide: bool = not self.view.compact
        center: QtCore.QPointF = painting.nodeCenter(rect, metrics, row)
        color: QtGui.QColor = painting.laneColor(row.color)
        if (wide and not self.selected(option)):
            band: QtGui.QColor = QtGui.QColor(color)
            band.setAlpha(26)
            painter.fillRect(QtCore.QRectF(center.x(), rect.top() + 3, rect.right() - center.x() + 1,
                                           rect.height() - 6), band)
        if (wide and painting.badges(row.commit.refs)):     # the line from the badge to the node
            painter.setPen(QtGui.QPen(color, 1.0))
            painter.drawLine(QtCore.QPointF(rect.left(), center.y()), center)
        self.paintGraph(painter, rect, option, row)
        painter.restore()


class MessageDelegate(_Delegate):
    '''The message. Compact layout: the graph first, in the same cell, and the text right after the node
    of this row and the lines that reach it across: the lanes that only pass by run under the text, softened
    by a veil of the row's colour that fades in and out, and a row does not stand far from its node.'''

    def textLeft(self, rect: QtCore.QRect, row: Row) -> int:
        '''Compact layout: where the text of ``row`` starts in the cell ``rect``.'''
        metrics: painting.Metrics = self.view.metrics()
        lane: int = row.lane
        reach: float = metrics.mergeRadius if (row.commit.isMerge) else metrics.nodeRadius
        for edge in row.edges:                      # lines across the middle of the row: into or out of the node
            if (edge.fromLane != edge.toLane and CENTER in (edge.fromPos, edge.toPos)):
                far: int = max(edge.fromLane, edge.toLane)
                if (far > lane):
                    lane = far
                    reach = metrics.lineWidth / 2.0
        return int(math.ceil(metrics.laneX(rect.left(), lane) + reach)) + TEXT_GAP

    def backdropColor(self, option: QtWidgets.QStyleOptionViewItem, row: Row) -> QtGui.QColor:
        '''The colour of the row under its text: lines passing under the text fade into it.'''
        if (self.selected(option)): return option.palette.color(QtGui.QPalette.ColorRole.Highlight)
        color: QtGui.QColor = option.palette.color(QtGui.QPalette.ColorRole.Base)
        if (self.isHead(row)):                      # the tint of the HEAD row, as background() draws it
            tint: QtGui.QColor = painting.laneColor(row.color)
            share: float = 34 / 255.0
            color = QtGui.QColor.fromRgbF(color.redF() + (tint.redF() - color.redF()) * share,
                                          color.greenF() + (tint.greenF() - color.greenF()) * share,
                                          color.blueF() + (tint.blueF() - color.blueF()) * share)
        color.setAlpha(BACKDROP_ALPHA)
        return color

    def paint(self, painter: QtGui.QPainter, option: QtWidgets.QStyleOptionViewItem,
              index: QtCore.QModelIndex) -> None:
        row: Row | None = self.background(painter, option, index)
        if (row is None): return
        rect: QtCore.QRect = QtCore.QRect(option.rect)
        commit: Commit = row.commit
        color: QtGui.QColor = painting.laneColor(row.color)
        painter.save()
        painter.setClipRect(rect)
        font: QtGui.QFont = QtGui.QFont(option.font)
        font.setBold(self.isHead(row))
        if (not self.view.compact):
            if (not self.selected(option)):
                band: QtGui.QColor = QtGui.QColor(color)
                band.setAlpha(26)
                painter.fillRect(QtCore.QRect(rect.left(), rect.top() + 3, rect.width(), rect.height() - 6), band)
            painter.fillRect(QtCore.QRect(rect.left(), rect.top() + 3, 3, rect.height() - 6), color)
        left: int
        if (self.view.compact):
            graphWidth: int = self.view.metrics().width(row.width)
            self.paintGraph(painter, QtCore.QRect(rect.left(), rect.top(), graphWidth, rect.height()), option, row)
            left = self.textLeft(rect, row)
        else: left = rect.left() + 10
        right: int = rect.right() - 4
        fm: QtGui.QFontMetrics
        if (self.view.compact):                     # badges at the right end
            height: int = min(rect.height() - 4, 18)
            fm = QtGui.QFontMetrics(option.font)
            keep: int = max(60, int((right - left) * 0.45))     # the message keeps this much
            for badge in reversed(painting.badges(commit.refs)):
                width: int = painting.badgeWidth(fm, badge, height)
                if (right - width < left + keep): break
                badgeRect: QtCore.QRectF = QtCore.QRectF(right - width, rect.top() + (rect.height() - height) / 2.0,
                                                         width, height)
                painting.drawBadge(painter, badgeRect, badge, color, option.font, True, self.textColor(option))
                right -= width + 4
        painter.setFont(font)
        fm = QtGui.QFontMetrics(font)
        textRect: QtCore.QRect = QtCore.QRect(left, rect.top(), max(0, right - left), rect.height())
        subject: str = fm.elidedText(commit.subject, Qt.TextElideMode.ElideRight, textRect.width())
        used: int = fm.horizontalAdvance(subject) + 10
        author: str = ''
        authorRect: QtCore.QRect = textRect.adjusted(used, 0, 0, 0)
        if (self.view.compact and used < textRect.width() - 20):    # the author after the message, in grey
            author = QtGui.QFontMetrics(option.font).elidedText(commit.authorName, Qt.TextElideMode.ElideRight,
                                                                authorRect.width())
        if (self.view.compact):                     # the lines passing under the text fade out softly
            textWidth: int = used - 10 + ((QtGui.QFontMetrics(option.font).horizontalAdvance(author) + 10)
                                          if (author) else 0)
            start: float = left - TEXT_GAP / 2.0
            end: float = left + min(textWidth, textRect.width()) + TEXT_GAP / 2.0
            veil: QtGui.QColor = self.backdropColor(option, row)
            clear: QtGui.QColor = QtGui.QColor(veil)
            clear.setAlpha(0)
            gradient: QtGui.QLinearGradient = QtGui.QLinearGradient(start - FADE, 0, end + FADE, 0)
            edge: float = FADE / max(1.0, end - start + 2 * FADE)
            gradient.setColorAt(0.0, clear)
            gradient.setColorAt(edge, veil)
            gradient.setColorAt(1.0 - edge, veil)
            gradient.setColorAt(1.0, clear)
            painter.fillRect(QtCore.QRectF(start - FADE, rect.top(), end - start + 2 * FADE, rect.height()),
                             QtGui.QBrush(gradient))
        painter.setPen(self.textColor(option))
        painter.drawText(textRect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), subject)
        if (author):
            painter.setFont(option.font)
            painter.setPen(self.textColor(option, secondary = True))
            painter.drawText(authorRect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), author)
        painter.restore()


class RefsDelegate(_Delegate):
    '''Wide layout: the badges of the commit, from the left, joined to the graph by a line.'''

    def paint(self, painter: QtGui.QPainter, option: QtWidgets.QStyleOptionViewItem,
              index: QtCore.QModelIndex) -> None:
        row: Row | None = self.background(painter, option, index)
        if (row is None): return
        found: list[painting.Badge] = painting.badges(row.commit.refs)
        if (not found): return
        rect: QtCore.QRect = option.rect
        color: QtGui.QColor = painting.laneColor(row.color)
        height: int = min(rect.height() - 8, 20)
        top: float = rect.top() + (rect.height() - height) / 2.0
        fm: QtGui.QFontMetrics = QtGui.QFontMetrics(option.font)
        painter.save()
        painter.setClipRect(rect)
        x: int = rect.left() + 6
        for badge in found:
            width: int = painting.badgeWidth(fm, badge, height)
            if (x + width > rect.right() - 6 and x > rect.left() + 6): break
            painting.drawBadge(painter, QtCore.QRectF(x, top, width, height), badge, color, option.font, False,
                               self.textColor(option))
            x += width + 4
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setPen(QtGui.QPen(color, 1.0))
        y: float = rect.top() + rect.height() / 2.0
        if (x - 4 < rect.right()): painter.drawLine(QtCore.QPointF(x - 4, y), QtCore.QPointF(rect.right() + 1, y))
        painter.restore()


class TextDelegate(_Delegate):
    '''Author, date, SHA: plain text, secondary colour; SHA in a fixed-width font.'''

    def __init__(self, view: 'HistoryView', monospace: bool = False) -> None:
        super().__init__(view)
        self.monospace: bool = monospace

    def paint(self, painter: QtGui.QPainter, option: QtWidgets.QStyleOptionViewItem,
              index: QtCore.QModelIndex) -> None:
        row: Row | None = self.background(painter, option, index)
        if (row is None): return
        font: QtGui.QFont = QtGui.QFont(option.font)
        if (self.monospace):
            font = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont)
            font.setPointSizeF(option.font.pointSizeF())
        painter.save()
        painter.setFont(font)
        painter.setPen(self.textColor(option, secondary = index.column() != COL_DATE))
        rect: QtCore.QRect = option.rect.adjusted(6, 0, -6, 0)
        text: str = QtGui.QFontMetrics(font).elidedText(str(index.data() or ''), Qt.TextElideMode.ElideRight,
                                                        rect.width())
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), text)
        painter.restore()


# --------------------------------------------------------------------------- #
class HistoryView(QtWidgets.QTreeView):
    '''The history with its two layouts; ``commitSelected(sha)``, ``commitMenuRequested(sha, global pos)``.'''

    commitSelected: QtCore.pyqtSignal = QtCore.pyqtSignal(str)
    commitMenuRequested: QtCore.pyqtSignal = QtCore.pyqtSignal(str, QtCore.QPoint)

    def __init__(self, avatars: AvatarProvider | None = None, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.avatars: AvatarProvider | None = avatars
        self.compact: bool | None = None
        self._metrics: painting.Metrics = painting.WIDE
        self.setModel(HistoryModel(self))
        self.setRootIsDecorated(False)
        self.setItemsExpandable(False)
        self.setUniformRowHeights(True)
        self.setAllColumnsShowFocus(True)
        self.setMouseTracking(True)
        self.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        self.setItemDelegateForColumn(COL_REFS, RefsDelegate(self))
        self.setItemDelegateForColumn(COL_GRAPH, GraphDelegate(self))
        self.setItemDelegateForColumn(COL_MESSAGE, MessageDelegate(self))
        self.setItemDelegateForColumn(COL_AUTHOR, TextDelegate(self))
        self.setItemDelegateForColumn(COL_DATE, TextDelegate(self))
        self.setItemDelegateForColumn(COL_SHA, TextDelegate(self, monospace = True))
        header: QtWidgets.QHeaderView = self.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(COL_MESSAGE, QtWidgets.QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(COL_GRAPH, QtWidgets.QHeaderView.ResizeMode.Fixed)
        header.resizeSection(COL_REFS, 150)
        header.resizeSection(COL_AUTHOR, 150)
        header.resizeSection(COL_DATE, 130)
        header.resizeSection(COL_SHA, 72)
        self.selectionModel().currentRowChanged.connect(self._currentChanged)
        self.model().modelReset.connect(self._fitGraph)
        self.model().rowsInserted.connect(self._fitGraph)
        if (avatars is not None): avatars.changed.connect(self.viewport().update)
        self._applyLayout(False)

    # ------------------------------------------------------------------ #
    def model(self) -> HistoryModel: return super().model()

    def metrics(self) -> painting.Metrics: return self._metrics

    def rowHeight(self) -> int: return 26 if (self.compact) else 32

    def setRepo(self, repo: Repo | None) -> None:
        current: str | None = self.currentSha()
        self.model().setRepo(repo)
        if (current): self.selectSha(current)

    def currentSha(self) -> str | None:
        row: Row | None = self.model().rowAt(self.currentIndex())
        return row.commit.sha if (row is not None) else None

    def selectSha(self, sha: str) -> bool:
        index: QtCore.QModelIndex = self.model().indexOf(sha)
        if (index.isValid()):
            self.setCurrentIndex(index)
            self.scrollTo(index)
        return index.isValid()

    def _applyLayout(self, compact: bool) -> None:
        if (compact == self.compact): return
        self.compact = compact
        for column in (COL_REFS, COL_GRAPH, COL_AUTHOR, COL_DATE, COL_SHA):
            self.setColumnHidden(column, compact)       # compact: the message cell draws the graph
        self.setHeaderHidden(compact)
        self._fitGraph()
        self.doItemsLayout()                # rows change height
        self.viewport().update()

    def _fitGraph(self, *_args: object) -> None:
        '''The graph for the lanes of the loaded history, squeezed to a share of the width.'''
        base: painting.Metrics = painting.COMPACT if (self.compact) else painting.WIDE
        lanes: int = self.model().lanes
        share: float = GRAPH_SHARE_COMPACT if (self.compact) else GRAPH_SHARE
        self._metrics = painting.fit(base, lanes, self.viewport().width() * share)
        width: int = self._metrics.width(lanes)
        if (not self.compact and self.header().sectionSize(COL_GRAPH) != width):
            self.header().resizeSection(COL_GRAPH, width)
        self.viewport().update()

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        super().resizeEvent(event)
        compact: bool = self.viewport().width() < COMPACT_BELOW
        if (compact != self.compact): self._applyLayout(compact)
        else: self._fitGraph()

    def _currentChanged(self, current: QtCore.QModelIndex, _previous: QtCore.QModelIndex) -> None:
        row: Row | None = self.model().rowAt(current)
        if (row is not None): self.commitSelected.emit(row.commit.sha)

    def _menu(self, pos: QtCore.QPoint) -> None:
        row: Row | None = self.model().rowAt(self.indexAt(pos))
        if (row is not None): self.commitMenuRequested.emit(row.commit.sha, self.viewport().mapToGlobal(pos))
