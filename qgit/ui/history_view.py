"""The history list: a model of the laid-out commits and a view with two layouts.

* Wide (like GitKraken): columns Branch / Tag | Graph | Message | Author | Date | SHA,
  avatars in the nodes, badges on the left joined to their commit by a line.
* Compact (like the graph of VS Code), for a narrow dock: the graph, then the message
  with the author in grey and the badges at the right end.

The view switches by itself with its width.
"""

from ..core.graph import GraphLayout
from ..core.i18n import tr
from . import painting
from .qt import QtCore, QtGui, QtWidgets, Qt

COL_REFS, COL_GRAPH, COL_MESSAGE, COL_AUTHOR, COL_DATE, COL_SHA = range(6)
ROW_ROLE = Qt.ItemDataRole.UserRole + 1
PAGE_SIZE = 500
COMPACT_BELOW = 620                 # px: narrower than this, the compact layout
# at most this part of the width for the graph; more lanes are squeezed. Compact rows put their text right
# after their own lanes, so only the rows with most lanes reach this width: it can be larger there.
GRAPH_SHARE = 0.4
GRAPH_SHARE_COMPACT = 0.6


def format_time(seconds, locale=None):
    locale = locale or QtCore.QLocale()
    moment = QtCore.QDateTime.fromSecsSinceEpoch(int(seconds))
    same_year = moment.date().year() == QtCore.QDate.currentDate().year()
    return locale.toString(moment, "d MMM, HH:mm" if same_year else "d MMM yyyy, HH:mm")


class HistoryModel(QtCore.QAbstractTableModel):
    """Rows of core.graph for one repository, loaded page by page as the view scrolls."""

    HEADERS = ("Branch / Tag", "Graph", "Commit Message", "Author", "Date", "SHA")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.repo = None
        self.rows = []
        self.head_sha = None
        self.lanes = 1
        self._layout = None
        self._more = False
        self.error = None

    # ------------------------------------------------------------------ #
    def set_repo(self, repo):
        self.beginResetModel()
        self.repo = repo
        self.rows = []
        self.lanes = 1
        self.error = None
        self.head_sha = None
        self._more = False
        self._layout = None
        if repo is not None:
            try:
                self.head_sha = repo.head_sha()
                self._layout = GraphLayout(self.head_sha)
                self._add(self._next_page())
            except Exception as error:  # noqa: BLE001 - shown in the panel instead of the history
                self.error = str(error)
                self.rows = []
        self.endResetModel()

    def _next_page(self):
        commits = self.repo.log(max_count=PAGE_SIZE, skip=len(self.rows))
        self._more = len(commits) == PAGE_SIZE
        return self._layout.add(commits)

    def _add(self, rows):
        self.rows.extend(rows)
        self.lanes = max([self.lanes] + [row.width for row in rows])

    def canFetchMore(self, parent=QtCore.QModelIndex()):
        return not parent.isValid() and self._more

    def fetchMore(self, parent=QtCore.QModelIndex()):
        if parent.isValid() or not self._more:
            return
        try:
            rows = self._next_page()
        except Exception as error:  # noqa: BLE001 - the repository went away: stop loading
            self._more = False
            self.error = str(error)
            return
        if rows:
            start = len(self.rows)
            self.beginInsertRows(QtCore.QModelIndex(), start, start + len(rows) - 1)
            self._add(rows)
            self.endInsertRows()

    # ------------------------------------------------------------------ #
    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return tr(self.HEADERS[section])
        return None

    def row_at(self, index):
        return self.rows[index.row()] if index.isValid() and index.row() < len(self.rows) else None

    def index_of(self, sha):
        for number, row in enumerate(self.rows):
            if row.commit.sha == sha:
                return self.index(number, COL_MESSAGE)
        return QtCore.QModelIndex()

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        row = self.row_at(index)
        if row is None:
            return None
        commit = row.commit
        column = index.column()
        if role == ROW_ROLE:
            return row
        if role == Qt.ItemDataRole.DisplayRole:
            if column == COL_REFS:
                return ", ".join(ref.name for ref in commit.refs)
            if column == COL_MESSAGE:
                return commit.subject
            if column == COL_AUTHOR:
                return commit.author_name
            if column == COL_DATE:
                return format_time(commit.author_time)
            if column == COL_SHA:
                return commit.short
            return None
        if role == Qt.ItemDataRole.ToolTipRole:
            return "{}\n{} <{}>\n{}\n{}".format(commit.subject, commit.author_name, commit.author_email,
                                                format_time(commit.author_time), commit.sha)
        return None


# --------------------------------------------------------------------------- #
#  Delegates
# --------------------------------------------------------------------------- #
class _Delegate(QtWidgets.QStyledItemDelegate):
    """Common part: the item background (selection, hover) and the tint of the HEAD row."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view

    def sizeHint(self, option, index):
        return QtCore.QSize(10, self.view.row_height())

    def background(self, painter, option, index):
        opt = QtWidgets.QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        opt.icon = QtGui.QIcon()
        style = opt.widget.style() if opt.widget is not None else QtWidgets.QApplication.style()
        style.drawControl(QtWidgets.QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        row = index.data(ROW_ROLE)
        if row is not None and self.is_head(row) and not self.selected(option):
            tint = painting.lane_color(row.color)
            tint.setAlpha(34)
            painter.fillRect(option.rect, tint)
        return row

    def is_head(self, row):
        return row.commit.sha == self.view.model().head_sha

    def paint_graph(self, painter, rect, option, row):
        """Lines and node of ``row`` in ``rect`` (its left edge is lane 0)."""
        metrics = self.view.metrics()
        painting.draw_edges(painter, rect, metrics, row)
        commit = row.commit
        avatar = None
        if self.view.avatars is not None and not commit.is_merge and metrics.avatars:
            avatar = self.view.avatars.pixmap(commit.author_email, commit.author_name, int(metrics.node_radius * 2),
                                              self.view.devicePixelRatioF())
        base = option.palette.color(QtGui.QPalette.ColorRole.Base)
        painting.draw_node(painter, rect, metrics, row, avatar, base, self.is_head(row))

    @staticmethod
    def selected(option):
        return bool(option.state & QtWidgets.QStyle.StateFlag.State_Selected)

    def text_color(self, option, secondary=False):
        palette = option.palette
        if self.selected(option):
            return palette.color(QtGui.QPalette.ColorRole.HighlightedText)
        if secondary:
            return palette.color(QtGui.QPalette.ColorRole.PlaceholderText)
        return palette.color(QtGui.QPalette.ColorRole.Text)


class GraphDelegate(_Delegate):

    def paint(self, painter, option, index):
        row = self.background(painter, option, index)
        if row is None:
            return
        metrics = self.view.metrics()
        rect = option.rect
        painter.save()
        painter.setClipRect(rect)
        wide = not self.view.compact
        center = painting.node_center(rect, metrics, row)
        color = painting.lane_color(row.color)
        if wide and not self.selected(option):
            band = QtGui.QColor(color)
            band.setAlpha(26)
            painter.fillRect(QtCore.QRectF(center.x(), rect.top() + 3, rect.right() - center.x() + 1,
                                           rect.height() - 6), band)
        if wide and painting.badges(row.commit.refs):       # the line from the badge to the node
            painter.setPen(QtGui.QPen(color, 1.0))
            painter.drawLine(QtCore.QPointF(rect.left(), center.y()), center)
        self.paint_graph(painter, rect, option, row)
        painter.restore()


class MessageDelegate(_Delegate):
    """The message. Compact layout: the graph first, in the same cell, and the text right after the lanes
    of this row (like VS Code), so a row on one lane does not stand far from its node."""

    def paint(self, painter, option, index):
        row = self.background(painter, option, index)
        if row is None:
            return
        rect = QtCore.QRect(option.rect)
        commit = row.commit
        color = painting.lane_color(row.color)
        painter.save()
        painter.setClipRect(rect)
        font = QtGui.QFont(option.font)
        font.setBold(self.is_head(row))
        if not self.view.compact:
            if not self.selected(option):
                band = QtGui.QColor(color)
                band.setAlpha(26)
                painter.fillRect(QtCore.QRect(rect.left(), rect.top() + 3, rect.width(), rect.height() - 6), band)
            painter.fillRect(QtCore.QRect(rect.left(), rect.top() + 3, 3, rect.height() - 6), color)
        if self.view.compact:
            graph_width = self.view.metrics().width(row.width)
            self.paint_graph(painter, QtCore.QRect(rect.left(), rect.top(), graph_width, rect.height()), option, row)
            left = rect.left() + graph_width + 2
        else:
            left = rect.left() + 10
        right = rect.right() - 4
        if self.view.compact:                       # badges at the right end
            height = min(rect.height() - 4, 18)
            fm = QtGui.QFontMetrics(option.font)
            keep = max(60, int((right - left) * 0.45))      # the message keeps this much
            for badge in reversed(painting.badges(commit.refs)):
                width = painting.badge_width(fm, badge, height)
                if right - width < left + keep:
                    break
                badge_rect = QtCore.QRectF(right - width, rect.top() + (rect.height() - height) / 2.0, width, height)
                painting.draw_badge(painter, badge_rect, badge, color, option.font, True, self.text_color(option))
                right -= width + 4
        painter.setFont(font)
        fm = QtGui.QFontMetrics(font)
        text_rect = QtCore.QRect(left, rect.top(), max(0, right - left), rect.height())
        subject = fm.elidedText(commit.subject, Qt.TextElideMode.ElideRight, text_rect.width())
        painter.setPen(self.text_color(option))
        painter.drawText(text_rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), subject)
        if self.view.compact:                       # the author after the message, in grey
            used = fm.horizontalAdvance(subject) + 10
            if used < text_rect.width() - 20:
                painter.setFont(option.font)
                author_rect = text_rect.adjusted(used, 0, 0, 0)
                author = QtGui.QFontMetrics(option.font).elidedText(commit.author_name, Qt.TextElideMode.ElideRight,
                                                                    author_rect.width())
                painter.setPen(self.text_color(option, secondary=True))
                painter.drawText(author_rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), author)
        painter.restore()


class RefsDelegate(_Delegate):
    """Wide layout: the badges of the commit, from the left, joined to the graph by a line."""

    def paint(self, painter, option, index):
        row = self.background(painter, option, index)
        if row is None:
            return
        found = painting.badges(row.commit.refs)
        if not found:
            return
        rect = option.rect
        color = painting.lane_color(row.color)
        height = min(rect.height() - 8, 20)
        top = rect.top() + (rect.height() - height) / 2.0
        fm = QtGui.QFontMetrics(option.font)
        painter.save()
        painter.setClipRect(rect)
        x = rect.left() + 6
        for badge in found:
            width = painting.badge_width(fm, badge, height)
            if x + width > rect.right() - 6 and x > rect.left() + 6:
                break
            painting.draw_badge(painter, QtCore.QRectF(x, top, width, height), badge, color, option.font, False,
                                self.text_color(option))
            x += width + 4
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setPen(QtGui.QPen(color, 1.0))
        y = rect.top() + rect.height() / 2.0
        if x - 4 < rect.right():
            painter.drawLine(QtCore.QPointF(x - 4, y), QtCore.QPointF(rect.right() + 1, y))
        painter.restore()


class TextDelegate(_Delegate):
    """Author, date, SHA: plain text, secondary colour; SHA in a fixed-width font."""

    def __init__(self, view, monospace=False):
        super().__init__(view)
        self.monospace = monospace

    def paint(self, painter, option, index):
        row = self.background(painter, option, index)
        if row is None:
            return
        font = QtGui.QFont(option.font)
        if self.monospace:
            font = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont)
            font.setPointSizeF(option.font.pointSizeF())
        painter.save()
        painter.setFont(font)
        painter.setPen(self.text_color(option, secondary=index.column() != COL_DATE))
        rect = option.rect.adjusted(6, 0, -6, 0)
        text = QtGui.QFontMetrics(font).elidedText(str(index.data() or ""), Qt.TextElideMode.ElideRight, rect.width())
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), text)
        painter.restore()


# --------------------------------------------------------------------------- #
class HistoryView(QtWidgets.QTreeView):
    """The history with its two layouts; ``commitSelected(sha)``, ``contextMenuRequested(sha, global pos)``."""

    commitSelected = QtCore.pyqtSignal(str)
    commitMenuRequested = QtCore.pyqtSignal(str, QtCore.QPoint)

    def __init__(self, avatars=None, parent=None):
        super().__init__(parent)
        self.avatars = avatars
        self.compact = None
        self._metrics = painting.WIDE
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
        self.setItemDelegateForColumn(COL_SHA, TextDelegate(self, monospace=True))
        header = self.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(COL_MESSAGE, QtWidgets.QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(COL_GRAPH, QtWidgets.QHeaderView.ResizeMode.Fixed)
        header.resizeSection(COL_REFS, 150)
        header.resizeSection(COL_AUTHOR, 150)
        header.resizeSection(COL_DATE, 130)
        header.resizeSection(COL_SHA, 72)
        self.selectionModel().currentRowChanged.connect(self._current_changed)
        self.model().modelReset.connect(self._fit_graph)
        self.model().rowsInserted.connect(self._fit_graph)
        if avatars is not None:
            avatars.changed.connect(self.viewport().update)
        self._apply_layout(False)

    # ------------------------------------------------------------------ #
    def metrics(self):
        return self._metrics

    def row_height(self):
        return 26 if self.compact else 32

    def set_repo(self, repo):
        current = self.current_sha()
        self.model().set_repo(repo)
        if current:
            self.select_sha(current)

    def current_sha(self):
        row = self.model().row_at(self.currentIndex())
        return row.commit.sha if row is not None else None

    def select_sha(self, sha):
        index = self.model().index_of(sha)
        if index.isValid():
            self.setCurrentIndex(index)
            self.scrollTo(index)
        return index.isValid()

    def _apply_layout(self, compact):
        if compact == self.compact:
            return
        self.compact = compact
        for column in (COL_REFS, COL_GRAPH, COL_AUTHOR, COL_DATE, COL_SHA):
            self.setColumnHidden(column, compact)       # compact: the message cell draws the graph
        self.setHeaderHidden(compact)
        self._fit_graph()
        self.doItemsLayout()                # rows change height
        self.viewport().update()

    def _fit_graph(self, *_args):
        """The graph for the lanes of the loaded history, squeezed to a share of the width."""
        base = painting.COMPACT if self.compact else painting.WIDE
        lanes = self.model().lanes
        share = GRAPH_SHARE_COMPACT if self.compact else GRAPH_SHARE
        self._metrics = painting.fit(base, lanes, self.viewport().width() * share)
        width = self._metrics.width(lanes)
        if not self.compact and self.header().sectionSize(COL_GRAPH) != width:
            self.header().resizeSection(COL_GRAPH, width)
        self.viewport().update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        compact = self.viewport().width() < COMPACT_BELOW
        if compact != self.compact:
            self._apply_layout(compact)
        else:
            self._fit_graph()

    def _current_changed(self, current, _previous):
        row = self.model().row_at(current)
        if row is not None:
            self.commitSelected.emit(row.commit.sha)

    def _menu(self, pos):
        row = self.model().row_at(self.indexAt(pos))
        if row is not None:
            self.commitMenuRequested.emit(row.commit.sha, self.viewport().mapToGlobal(pos))
