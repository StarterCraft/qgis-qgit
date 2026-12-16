'''Graph layout on hand-made histories (no git needed).'''
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from qgit.core.graph import BOTTOM, CENTER, TOP, Edge, GraphLayout, Row, layout  # noqa: E402
from qgit.core.log import Commit  # noqa: E402


def history(spec: str) -> list[Commit]:
    '''``"M:B,F2 F2:F1 F1:A B:A A:"`` -> commits in that order (sha:parents).'''
    commits: list[Commit] = []
    sha: str
    parents: str
    for item in spec.split():
        sha, _, parents = item.partition(':')
        commits.append(Commit(sha, tuple(p for p in parents.split(',') if (p)), '', '', 0, '', '', 0, sha))
    return commits


def lanes(rows: list[Row]) -> dict[str, int]: return {row.commit.sha: row.lane for row in rows}


class GraphTest(unittest.TestCase):

    def testLinear(self) -> None:
        rows: list[Row] = layout(history('C:B B:A A:'), 'C')
        self.assertEqual(lanes(rows), {'C': 0, 'B': 0, 'A': 0})
        self.assertEqual(rows[0].edges, [Edge(0, CENTER, 0, BOTTOM, 0)])
        self.assertEqual(rows[1].edges, [Edge(0, TOP, 0, CENTER, 0), Edge(0, CENTER, 0, BOTTOM, 0)])
        self.assertEqual(rows[2].edges, [Edge(0, TOP, 0, CENTER, 0)])
        self.assertTrue(all(row.onHeadLine for row in rows))
        self.assertTrue(all(row.width == 1 for row in rows))

    def testBranchAndMerge(self) -> None:
        rows: list[Row] = layout(history('M:B,F2 F2:F1 F1:A B:A A:'), 'M')
        self.assertEqual(lanes(rows), {'M': 0, 'F2': 1, 'F1': 1, 'B': 0, 'A': 0})
        merge: Row = rows[0]
        self.assertIn(Edge(0, CENTER, 1, BOTTOM, merge.edges[-1].color), merge.edges)
        self.assertNotEqual(merge.edges[-1].color, 0)
        fork: Row = rows[-1]                # A: the feature line comes back into lane 0
        self.assertIn(Edge(1, TOP, 0, CENTER, rows[1].color), fork.edges)
        self.assertEqual(rows[3].edges.count(Edge(1, TOP, 1, BOTTOM, rows[1].color)), 1)   # B: feature passes by

    def testHeadLineStaysLeftWhenAnotherTipComesFirst(self) -> None:
        # the feature tip is newer and comes first, but HEAD (master) keeps lane 0
        rows: list[Row] = layout(history('F:A M:A A:'), 'M')
        self.assertEqual(lanes(rows), {'F': 1, 'M': 0, 'A': 0})
        self.assertFalse(rows[0].onHeadLine)
        self.assertTrue(rows[1].onHeadLine)
        self.assertIn(Edge(1, TOP, 0, CENTER, rows[0].color), rows[2].edges)

    def testBranchAheadOfHead(self) -> None:
        # HEAD is an ancestor of a branch: that branch comes down into HEAD's node
        rows: list[Row] = layout(history('F2:F1 F1:H H:A A:'), 'H')
        self.assertEqual(lanes(rows), {'F2': 1, 'F1': 1, 'H': 0, 'A': 0})
        self.assertIn(Edge(1, TOP, 0, CENTER, rows[0].color), rows[2].edges)

    def testFreedLaneIsReusedButNotInTheSameRow(self) -> None:
        rows: list[Row] = layout(history('M:B,X X:A B:A A:R2,Y Y:R R2:R R:'), 'M')
        bySha: dict[str, Row] = {row.commit.sha: row for row in rows}
        # A frees lane 1 (X came back) and opens a lane for Y: not lane 1 in the same row
        self.assertEqual(bySha['X'].lane, 1)
        self.assertEqual(bySha['Y'].lane, 2)
        # in the next rows lane 1 is free again and nothing is drawn there
        self.assertTrue(all(edge.fromLane != 1 and edge.toLane != 1 for edge in bySha['Y'].edges))

    def testOctopusMerge(self) -> None:
        rows: list[Row] = layout(history('O:A,B,C C:R B:R A:R R:'), 'O')
        octopus: Row = rows[0]
        targets: list[int] = sorted(edge.toLane for edge in octopus.edges if (edge.fromPos == CENTER))
        self.assertEqual(targets, [0, 1, 2])
        self.assertEqual(lanes(rows)['R'], 0)
        self.assertEqual(rows[-1].width, 3)

    def testMergeIntoAnExistingLane(self) -> None:
        # the second parent of M is already awaited by another branch line: no new lane
        rows: list[Row] = layout(history('T:P M:B,P B:R P:R R:'), 'M')
        merge: Row = next(row for row in rows if (row.commit.sha == 'M'))
        self.assertIn(Edge(0, CENTER, 1, BOTTOM, rows[0].color), merge.edges)
        self.assertEqual(max(row.width for row in rows), 2)

    def testTwoRoots(self) -> None:
        rows: list[Row] = layout(history('M:A,X X: A:'), 'M')
        self.assertEqual(lanes(rows), {'M': 0, 'X': 1, 'A': 0})
        self.assertEqual(rows[1].edges, [Edge(0, TOP, 0, BOTTOM, 0), Edge(1, TOP, 1, CENTER, rows[1].color)])

    def testLaneZeroFreedAfterTheHeadRoot(self) -> None:
        rows: list[Row] = layout(history('H: Z:Y Y:'), 'H')
        self.assertEqual(lanes(rows), {'H': 0, 'Z': 0, 'Y': 0})

    def testWithoutHead(self) -> None:
        rows: list[Row] = layout(history('B:A A:'))
        self.assertEqual(lanes(rows), {'B': 0, 'A': 0})

    def testPagesGiveTheSameLayout(self) -> None:
        commits: list[Commit] = history('M:B,F2 F2:F1 T:F1 F1:A B:A A:R2,Y Y:R R2:R R:')
        whole: list[Row] = layout(commits, 'M')
        builder: GraphLayout = GraphLayout('M')
        paged: list[Row] = builder.add(commits[:3]) + builder.add(commits[3:5]) + builder.add(commits[5:])
        self.assertEqual([(r.lane, r.color, r.edges, r.width) for r in whole],
                         [(r.lane, r.color, r.edges, r.width) for r in paged])

    def testEveryEdgeIsContinued(self) -> None:
        '''A line leaving a row at the bottom of lane L enters the next row at the top of lane L.'''
        rows: list[Row] = layout(history('M:B,F2 F2:F1 T:F1 F1:A B:A A:R2,Y Y:R R2:R R:'), 'M')
        for upper, lower in zip(rows, rows[1:]):
            out: set[tuple[int, int]] = {(e.toLane, e.color) for e in upper.edges if (e.toPos == BOTTOM)}
            into: set[tuple[int, int]] = {(e.fromLane, e.color) for e in lower.edges if (e.fromPos == TOP)}
            self.assertEqual(out, into, 'between {} and {}'.format(upper.commit.sha, lower.commit.sha))


if (__name__ == '__main__'): unittest.main()
