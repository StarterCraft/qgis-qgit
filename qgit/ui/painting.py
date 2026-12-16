'''Drawing the history graph: lane colours, lines, nodes, branch and tag badges.

The layout (core.graph) gives lanes and edges per row; this module turns them into
pixels. Lines that change lane are drawn as an elbow with a round corner: straight
down the lane, a quarter circle, straight across to the node (and the mirror image
for the lines leaving a merge), the way the history looks in GitKraken.
'''

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from ..core.graph import BOTTOM, CENTER, TOP, Edge, Row
from ..core.log import REF_HEAD, REF_LOCAL, REF_REMOTE, REF_TAG, Ref
from .qt import Qt, QtCore, QtGui

# Lane colours: readable on light and dark themes. 0 is the HEAD line.
LANE_COLORS: tuple[str, ...] = ('#1a85ff', '#e8711c', '#2ea56b', '#c2399e', '#c99a14', '#11a0b2', '#8a5fd1',
                                '#d9434f', '#6c9f22', '#a26a3a')


def laneColor(index: int) -> QtGui.QColor: return QtGui.QColor(LANE_COLORS[index % len(LANE_COLORS)])


@dataclass
class Metrics:
    '''Sizes of the graph of one layout (compact or wide).'''
    laneWidth: float
    nodeRadius: float           # a commit with its avatar
    mergeRadius: float          # a merge commit (no avatar)
    lineWidth: float
    margin: int = 4

    @property
    def avatars(self) -> bool:
        '''Room for a picture in the node; else the node is a plain dot.'''
        return self.nodeRadius >= AVATAR_MIN_RADIUS

    def laneX(self, rectLeft: float, lane: int) -> float:
        return rectLeft + self.margin + lane * self.laneWidth + self.laneWidth / 2.0

    def width(self, lanes: int) -> int: return int(math.ceil(self.margin * 2 + max(lanes, 1) * self.laneWidth))


COMPACT: Metrics = Metrics(laneWidth = 19, nodeRadius = 8.5, mergeRadius = 4.0, lineWidth = 2.0)
WIDE: Metrics = Metrics(laneWidth = 26, nodeRadius = 11.5, mergeRadius = 5.0, lineWidth = 2.4)
MIN_LANE_WIDTH: float = 7.0
AVATAR_MIN_RADIUS: float = 6.0


def fit(base: Metrics, lanes: int, available: float) -> Metrics:
    '''``base`` squeezed so that ``lanes`` lanes fit in ``available`` px (never below MIN_LANE_WIDTH a lane).

    Many parallel branches would otherwise push the messages out of a narrow panel.
    '''
    lanes = max(lanes, 1)
    lane: float = (available - base.margin * 2) / float(lanes)
    if (lane >= base.laneWidth): return base
    lane = max(MIN_LANE_WIDTH, lane)
    scale: float = lane / base.laneWidth
    return Metrics(laneWidth = lane,
                   nodeRadius = min(base.nodeRadius, lane / 2.0 - 0.5),
                   mergeRadius = min(base.mergeRadius, max(2.5, lane / 2.0 - 1.0)),
                   lineWidth = max(1.2, base.lineWidth * max(scale, 0.6)),
                   margin = base.margin)


def _y(rect: QtCore.QRect, pos: int) -> float:
    if (pos == TOP): return float(rect.top())
    if (pos == BOTTOM): return float(rect.bottom() + 1)
    return rect.top() + rect.height() / 2.0


def edgePath(rect: QtCore.QRect, metrics: Metrics, edge: Edge) -> QtGui.QPainterPath:
    '''The path of one edge inside the row ``rect``.'''
    x1: float = metrics.laneX(rect.left(), edge.fromLane)
    y1: float = _y(rect, edge.fromPos)
    x2: float = metrics.laneX(rect.left(), edge.toLane)
    y2: float = _y(rect, edge.toPos)
    path: QtGui.QPainterPath = QtGui.QPainterPath(QtCore.QPointF(x1, y1))
    if (edge.fromLane == edge.toLane):
        path.lineTo(x2, y2)
        return path
    radius: float = min(abs(x2 - x1), abs(y2 - y1), metrics.laneWidth * 0.6)
    direction: int = 1 if (x2 > x1) else -1
    if (edge.fromPos == TOP):
        # down the lane it comes from, then across into the node
        path.lineTo(x1, y2 - radius)
        path.quadTo(x1, y2, x1 + direction * radius, y2)
        path.lineTo(x2, y2)
    else:
        # across from the node, then down the lane it goes to
        path.lineTo(x2 - direction * radius, y1)
        path.quadTo(x2, y1, x2, y1 + radius)
        path.lineTo(x2, y2)
    return path


def drawEdges(painter: QtGui.QPainter, rect: QtCore.QRect, metrics: Metrics, row: Row) -> None:
    painter.save()
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    # straight lines first, curves over them
    for edge in sorted(row.edges, key = lambda e: e.fromLane != e.toLane):
        pen: QtGui.QPen = QtGui.QPen(laneColor(edge.color), metrics.lineWidth)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(edgePath(rect, metrics, edge))
    painter.restore()


def nodeCenter(rect: QtCore.QRect, metrics: Metrics, row: Row) -> QtCore.QPointF:
    return QtCore.QPointF(metrics.laneX(rect.left(), row.lane), _y(rect, CENTER))


def drawNode(painter: QtGui.QPainter, rect: QtCore.QRect, metrics: Metrics, row: Row,
             avatar: QtGui.QPixmap | None, background: QtGui.QColor, head: bool) -> None:
    '''The commit: its avatar in a ring of the lane colour; a merge as a small ring; HEAD marked.'''
    painter.save()
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)
    color: QtGui.QColor = laneColor(row.color)
    center: QtCore.QPointF = nodeCenter(rect, metrics, row)
    radius: float
    if (row.commit.isMerge):
        radius = metrics.mergeRadius
        painter.setPen(QtGui.QPen(color, metrics.lineWidth))
        painter.setBrush(background)
        painter.drawEllipse(center, radius, radius)
        if (head):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(center, radius - 2.2, radius - 2.2)
        painter.restore()
        return
    radius = metrics.nodeRadius
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    painter.drawEllipse(center, radius, radius)
    inner: float = radius - (2.0 if (radius > 8) else 1.5)
    if (not metrics.avatars): pass              # a squeezed graph: the plain dot drawn above
    elif (avatar is not None and not avatar.isNull()):
        target: QtCore.QRectF = QtCore.QRectF(center.x() - inner, center.y() - inner, inner * 2, inner * 2)
        clip: QtGui.QPainterPath = QtGui.QPainterPath()
        clip.addEllipse(target)
        painter.setClipPath(clip)
        painter.drawPixmap(target, avatar, QtCore.QRectF(avatar.rect()))
        painter.setClipping(False)
    else:
        painter.setBrush(background)
        painter.drawEllipse(center, inner - 1, inner - 1)
        painter.setBrush(color)
        painter.drawEllipse(center, inner - 3, inner - 3)
    if (head):                                  # HEAD: a second ring around the node
        painter.setPen(QtGui.QPen(color, 1.4))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(center, radius + 2.6, radius + 2.6)
    painter.restore()


# --------------------------------------------------------------------------- #
#  Branch and tag badges
# --------------------------------------------------------------------------- #
@dataclass
class Badge:
    text: str
    local: bool = False
    remote: bool = False
    tag: bool = False
    current: bool = False       # the branch HEAD is on, or the detached HEAD


def badges(refs: Sequence[Ref]) -> list[Badge]:
    '''One badge per name: a local branch and its remote with the same name share one (local + cloud).'''
    result: list[Badge] = []
    localNames: set[str] = {ref.name for ref in refs if (ref.kind == REF_LOCAL)}
    usedRemotes: set[str] = set()
    for ref in refs:
        if (ref.kind == REF_HEAD): result.append(Badge('HEAD', current = True))
        elif (ref.kind == REF_LOCAL):
            badge: Badge = Badge(ref.name, local = True, current = ref.current)
            for other in refs:
                if (other.kind == REF_REMOTE and other.name.split('/', 1)[-1] == ref.name):
                    badge.remote = True
                    usedRemotes.add(other.name)
            result.append(badge)
    for ref in refs:
        if (ref.kind == REF_REMOTE and ref.name not in usedRemotes and ref.name not in localNames):
            result.append(Badge(ref.name, remote = True))
    result += [Badge(ref.name, tag = True) for ref in refs if (ref.kind == REF_TAG)]
    return result


def _laptop(painter: QtGui.QPainter, rect: QtCore.QRectF, color: QtGui.QColor) -> None:
    painter.setPen(QtGui.QPen(color, 1.2))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    w: float = rect.width()
    h: float = rect.height()
    screen: QtCore.QRectF = QtCore.QRectF(rect.left() + w * 0.18, rect.top() + h * 0.2, w * 0.64, h * 0.45)
    painter.drawRoundedRect(screen, 1.2, 1.2)
    painter.drawLine(QtCore.QPointF(rect.left() + w * 0.05, rect.top() + h * 0.8),
                     QtCore.QPointF(rect.right() - w * 0.05, rect.top() + h * 0.8))


def _cloud(painter: QtGui.QPainter, rect: QtCore.QRectF, color: QtGui.QColor) -> None:
    painter.setPen(QtGui.QPen(color, 1.2))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    w: float = rect.width()
    h: float = rect.height()
    x: float = rect.left()
    y: float = rect.top()
    path: QtGui.QPainterPath = QtGui.QPainterPath()
    path.addEllipse(QtCore.QRectF(x + w * 0.08, y + h * 0.42, w * 0.36, h * 0.36))
    path.addEllipse(QtCore.QRectF(x + w * 0.26, y + h * 0.2, w * 0.46, h * 0.5))
    path.addEllipse(QtCore.QRectF(x + w * 0.54, y + h * 0.4, w * 0.38, h * 0.38))
    path.addRect(QtCore.QRectF(x + w * 0.26, y + h * 0.55, w * 0.48, h * 0.23))
    painter.drawPath(path.simplified())


def _tag(painter: QtGui.QPainter, rect: QtCore.QRectF, color: QtGui.QColor) -> None:
    painter.setPen(QtGui.QPen(color, 1.2))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    w: float = rect.width()
    h: float = rect.height()
    x: float = rect.left()
    y: float = rect.top()
    polygon: QtGui.QPolygonF = QtGui.QPolygonF([
        QtCore.QPointF(x + w * 0.1, y + h * 0.25), QtCore.QPointF(x + w * 0.6, y + h * 0.25),
        QtCore.QPointF(x + w * 0.92, y + h * 0.5), QtCore.QPointF(x + w * 0.6, y + h * 0.75),
        QtCore.QPointF(x + w * 0.1, y + h * 0.75)])
    painter.drawPolygon(polygon)
    painter.drawEllipse(QtCore.QPointF(x + w * 0.58, y + h * 0.5), w * 0.06, w * 0.06)


def badgeWidth(fontMetrics: QtGui.QFontMetrics, badge: Badge, height: int) -> int:
    icons: int = int(badge.local) + int(badge.remote) + int(badge.tag)
    return fontMetrics.horizontalAdvance(badge.text) + 12 + icons * (height - 2)


def drawBadge(painter: QtGui.QPainter, rect: QtCore.QRectF, badge: Badge, color: QtGui.QColor, font: QtGui.QFont,
              solid: bool, textColor: QtGui.QColor) -> None:
    '''A rounded label. ``solid``: filled with ``color``, white text (compact layout);
    else tinted with ``color``, its outline in ``color`` and ``textColor`` text (wide layout).'''
    painter.save()
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    radius: float = rect.height() / 2.0
    fill: QtGui.QColor = QtGui.QColor(color)
    foreground: QtGui.QColor
    if (solid):
        painter.setPen(Qt.PenStyle.NoPen)
        foreground = QtGui.QColor('#ffffff')
    else:
        fill.setAlpha(70 if (badge.current) else 40)
        painter.setPen(QtGui.QPen(QtGui.QColor(color), 1.0))
        foreground = QtGui.QColor(textColor)
    painter.setBrush(fill)
    painter.drawRoundedRect(rect, radius, radius)
    bold: QtGui.QFont = QtGui.QFont(font)
    bold.setBold(badge.current)
    painter.setFont(bold)
    painter.setPen(foreground)
    textRect: QtCore.QRectF = QtCore.QRectF(rect.left() + 6, rect.top(), rect.width() - 12, rect.height())
    painter.drawText(textRect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), badge.text)
    x: float = textRect.left() + QtGui.QFontMetricsF(bold).horizontalAdvance(badge.text) + 2
    size: float = rect.height() - 2
    glyphs: tuple[tuple[bool, Callable[[QtGui.QPainter, QtCore.QRectF, QtGui.QColor], None]], ...] = (
        (badge.local, _laptop), (badge.remote, _cloud), (badge.tag, _tag))
    for flag, draw in glyphs:
        if (flag):
            draw(painter, QtCore.QRectF(x, rect.top() + 1, size, size), foreground)
            x += size
    painter.restore()
