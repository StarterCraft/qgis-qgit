'''Layout of the history graph: which lane (column) every commit sits in and the lines of each row.

Commits come in topological order (children before parents). A lane waits for one
commit: the parent its line leads to. For each row the layout gives the node's lane
and the edges to draw inside that row, each from the top edge or the node to the
node or the bottom edge:

* a lane passing by: top to bottom of the same lane;
* a lane reaching its commit: top to the node (a curve when it comes from another
  lane: two branches started at this commit);
* the first parent: node to the bottom of the node's lane;
* every other parent of a merge: node to the bottom of the parent's lane (a curve).

Lanes keep their column for their whole length, so lines are straight; a freed column
is reused, but never in the row that freed it. Lane 0 belongs to HEAD and its first
parents, so the current branch is a straight line on the left. Colours are numbers:
the view takes ``color % len(palette)``; 0 is the colour of the HEAD line.
'''

from collections.abc import Collection, Iterable
from dataclasses import dataclass, field

from .log import Commit

TOP: int = 0
CENTER: int = 1
BOTTOM: int = 2


@dataclass(frozen = True)
class Edge:
    fromLane: int
    fromPos: int            # TOP or CENTER (the node)
    toLane: int
    toPos: int              # CENTER (the node) or BOTTOM
    color: int


@dataclass
class Row:
    commit: Commit
    lane: int
    color: int
    edges: list[Edge] = field(default_factory = list)
    width: int = 1          # columns this row draws in
    onHeadLine: bool = False


class Slot:
    '''A busy lane: the commit it waits for and its colour.'''

    __slots__ = ('sha', 'color')

    def __init__(self, sha: str, color: int) -> None:
        self.sha: str = sha
        self.color: int = color


class GraphLayout:
    '''Incremental layout: ``add()`` the commits page by page, the lanes go on across pages.'''

    def __init__(self, headSha: str | None = None) -> None:
        self.lanes: list[Slot | None] = []      # per column: the commit awaited, or None for a free column
        self.nextColor: int = 1
        self.headNext: str | None = headSha     # the next commit of the HEAD line still to come
        self.reserved: bool = bool(headSha)     # lane 0 kept for the HEAD line
        self.rows: list[Row] = []

    # ------------------------------------------------------------------ #
    def _newColor(self) -> int:
        color: int = self.nextColor
        self.nextColor += 1
        return color

    def _freeLane(self, start: int, skip: Collection[int]) -> int:
        index: int = max(start, 1 if (self.reserved) else 0)
        while (index < len(self.lanes) and (self.lanes[index] is not None or index in skip)): index += 1
        if (index >= len(self.lanes)): self.lanes.extend([None] * (index + 1 - len(self.lanes)))
        return index

    def _laneOf(self, sha: str) -> int | None:
        for index, slot in enumerate(self.lanes):
            if (slot is not None and slot.sha == sha): return index
        return None

    # ------------------------------------------------------------------ #
    def add(self, commits: Iterable[Commit]) -> list[Row]:
        '''Lay out the next commits; returns their rows (also appended to ``self.rows``).'''
        rows: list[Row] = [self._add(commit) for commit in commits]
        self.rows.extend(rows)
        return rows

    def _add(self, commit: Commit) -> Row:
        sha: str = commit.sha
        onHeadLine: bool = self.headNext is not None and sha == self.headNext
        if (onHeadLine): self.headNext = commit.parents[0] if (commit.parents) else None

        incoming: list[int] = [index for index, slot in enumerate(self.lanes) if (slot is not None and slot.sha == sha)]
        lane0Ok: bool = not self.lanes or self.lanes[0] is None or self.lanes[0].sha == sha
        node: int
        if (onHeadLine and self.reserved and lane0Ok):
            node = 0
            if (not self.lanes): self.lanes.append(None)
        elif (incoming): node = incoming[0]
        else: node = self._freeLane(0, ())
        current: Slot | None = self.lanes[node]
        color: int
        if (current is not None and current.sha == sha): color = current.color
        else: color = 0 if (onHeadLine and node == 0) else self._newColor()

        edges: list[Edge] = []
        for index, slot in enumerate(self.lanes):
            if (slot is None): continue
            if (slot.sha == sha): edges.append(Edge(index, TOP, node, CENTER, slot.color))
            else: edges.append(Edge(index, TOP, index, BOTTOM, slot.color))

        freed: set[int] = set()
        for index in incoming:
            self.lanes[index] = None
            freed.add(index)
        freed.discard(node)

        if (commit.parents):
            first: str = commit.parents[0]
            self.lanes[node] = Slot(first, color)
            edges.append(Edge(node, CENTER, node, BOTTOM, color))
            for parent in commit.parents[1:]:
                if (parent == first): continue
                target: int | None = self._laneOf(parent)
                if (target is None):
                    target = self._freeLane(node + 1, freed | {node})
                    self.lanes[target] = Slot(parent, self._newColor())
                targetSlot: Slot | None = self.lanes[target]
                assert targetSlot is not None
                edges.append(Edge(node, CENTER, target, BOTTOM, targetSlot.color))
        else: self.lanes[node] = None

        if (onHeadLine and self.headNext is None): self.reserved = False    # the HEAD line ended at a root
        while (self.lanes and self.lanes[-1] is None): self.lanes.pop()

        width: int = max([node] + [max(edge.fromLane, edge.toLane) for edge in edges]) + 1
        return Row(commit, node, color, edges, width, onHeadLine)


def layout(commits: Iterable[Commit], headSha: str | None = None) -> list[Row]:
    '''Rows of ``commits`` in one go.'''
    return GraphLayout(headSha).add(commits)
