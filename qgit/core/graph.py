"""Layout of the history graph: which lane (column) every commit sits in and the lines of each row.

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
"""

from dataclasses import dataclass, field

TOP, CENTER, BOTTOM = 0, 1, 2


@dataclass(frozen=True)
class Edge:
    from_lane: int
    from_pos: int           # TOP or CENTER (the node)
    to_lane: int
    to_pos: int             # CENTER (the node) or BOTTOM
    color: int


@dataclass
class Row:
    commit: object          # log.Commit
    lane: int
    color: int
    edges: list = field(default_factory=list)
    width: int = 1          # columns this row draws in
    on_head_line: bool = False


class GraphLayout:
    """Incremental layout: ``add()`` the commits page by page, the lanes go on across pages."""

    def __init__(self, head_sha=None):
        self.lanes = []                 # per column: [sha awaited, colour] or None
        self.next_color = 1
        self.head_next = head_sha       # the next commit of the HEAD line still to come
        self.reserved = bool(head_sha)  # lane 0 kept for the HEAD line
        self.rows = []

    # ------------------------------------------------------------------ #
    def _new_color(self):
        color = self.next_color
        self.next_color += 1
        return color

    def _free_lane(self, start, skip):
        index = max(start, 1 if self.reserved else 0)
        while index < len(self.lanes) and (self.lanes[index] is not None or index in skip):
            index += 1
        if index >= len(self.lanes):
            self.lanes.extend([None] * (index + 1 - len(self.lanes)))
        return index

    def _lane_of(self, sha):
        for index, slot in enumerate(self.lanes):
            if slot is not None and slot[0] == sha:
                return index
        return None

    # ------------------------------------------------------------------ #
    def add(self, commits):
        """Lay out the next commits; returns their rows (also appended to ``self.rows``)."""
        rows = []
        for commit in commits:
            rows.append(self._add(commit))
        self.rows.extend(rows)
        return rows

    def _add(self, commit):
        sha = commit.sha
        on_head_line = self.head_next is not None and sha == self.head_next
        if on_head_line:
            self.head_next = commit.parents[0] if commit.parents else None

        incoming = [index for index, slot in enumerate(self.lanes) if slot is not None and slot[0] == sha]
        lane0_ok = not self.lanes or self.lanes[0] is None or self.lanes[0][0] == sha
        if on_head_line and self.reserved and lane0_ok:
            node = 0
            if not self.lanes:
                self.lanes.append(None)
        elif incoming:
            node = incoming[0]
        else:
            node = self._free_lane(0, ())
        slot = self.lanes[node]
        if slot is not None and slot[0] == sha:
            color = slot[1]
        else:
            color = 0 if on_head_line and node == 0 else self._new_color()

        edges = []
        for index, slot in enumerate(self.lanes):
            if slot is None:
                continue
            if slot[0] == sha:
                edges.append(Edge(index, TOP, node, CENTER, slot[1]))
            else:
                edges.append(Edge(index, TOP, index, BOTTOM, slot[1]))

        freed = set()
        for index in incoming:
            self.lanes[index] = None
            freed.add(index)
        freed.discard(node)

        if commit.parents:
            first = commit.parents[0]
            self.lanes[node] = [first, color]
            edges.append(Edge(node, CENTER, node, BOTTOM, color))
            for parent in commit.parents[1:]:
                if parent == first:
                    continue
                target = self._lane_of(parent)
                if target is None:
                    target = self._free_lane(node + 1, freed | {node})
                    self.lanes[target] = [parent, self._new_color()]
                edges.append(Edge(node, CENTER, target, BOTTOM, self.lanes[target][1]))
        else:
            self.lanes[node] = None

        if on_head_line and self.head_next is None:
            self.reserved = False           # the HEAD line ended at a root: lane 0 is free for the rest
        while self.lanes and self.lanes[-1] is None:
            self.lanes.pop()

        width = max([node] + [max(edge.from_lane, edge.to_lane) for edge in edges]) + 1
        return Row(commit, node, color, edges, width, on_head_line)


def layout(commits, head_sha=None):
    """Rows of ``commits`` in one go."""
    return GraphLayout(head_sha).add(commits)
