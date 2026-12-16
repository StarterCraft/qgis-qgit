"""Graph layout on hand-made histories (no git needed)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from qgit.core.graph import BOTTOM, CENTER, TOP, Edge, GraphLayout, layout  # noqa: E402
from qgit.core.log import Commit  # noqa: E402


def history(spec):
    """``"M:B,F2 F2:F1 F1:A B:A A:"`` -> commits in that order (sha:parents)."""
    commits = []
    for item in spec.split():
        sha, _, parents = item.partition(":")
        commits.append(Commit(sha, tuple(p for p in parents.split(",") if p), "", "", 0, "", "", 0, sha))
    return commits


def lanes(rows):
    return {row.commit.sha: row.lane for row in rows}


class GraphTest(unittest.TestCase):

    def test_linear(self):
        rows = layout(history("C:B B:A A:"), "C")
        self.assertEqual(lanes(rows), {"C": 0, "B": 0, "A": 0})
        self.assertEqual(rows[0].edges, [Edge(0, CENTER, 0, BOTTOM, 0)])
        self.assertEqual(rows[1].edges, [Edge(0, TOP, 0, CENTER, 0), Edge(0, CENTER, 0, BOTTOM, 0)])
        self.assertEqual(rows[2].edges, [Edge(0, TOP, 0, CENTER, 0)])
        self.assertTrue(all(row.on_head_line for row in rows))
        self.assertTrue(all(row.width == 1 for row in rows))

    def test_branch_and_merge(self):
        rows = layout(history("M:B,F2 F2:F1 F1:A B:A A:"), "M")
        self.assertEqual(lanes(rows), {"M": 0, "F2": 1, "F1": 1, "B": 0, "A": 0})
        merge = rows[0]
        self.assertIn(Edge(0, CENTER, 1, BOTTOM, merge.edges[-1].color), merge.edges)
        self.assertNotEqual(merge.edges[-1].color, 0)
        fork = rows[-1]                     # A: the feature line comes back into lane 0
        self.assertIn(Edge(1, TOP, 0, CENTER, rows[1].color), fork.edges)
        self.assertEqual(rows[3].edges.count(Edge(1, TOP, 1, BOTTOM, rows[1].color)), 1)   # B: feature passes by

    def test_head_line_stays_left_when_another_tip_comes_first(self):
        # the feature tip is newer and comes first, but HEAD (master) keeps lane 0
        rows = layout(history("F:A M:A A:"), "M")
        self.assertEqual(lanes(rows), {"F": 1, "M": 0, "A": 0})
        self.assertFalse(rows[0].on_head_line)
        self.assertTrue(rows[1].on_head_line)
        self.assertIn(Edge(1, TOP, 0, CENTER, rows[0].color), rows[2].edges)

    def test_branch_ahead_of_head(self):
        # HEAD is an ancestor of a branch: that branch comes down into HEAD's node
        rows = layout(history("F2:F1 F1:H H:A A:"), "H")
        self.assertEqual(lanes(rows), {"F2": 1, "F1": 1, "H": 0, "A": 0})
        self.assertIn(Edge(1, TOP, 0, CENTER, rows[0].color), rows[2].edges)

    def test_freed_lane_is_reused_but_not_in_the_same_row(self):
        rows = layout(history("M:B,X X:A B:A A:R2,Y Y:R R2:R R:"), "M")
        by_sha = {row.commit.sha: row for row in rows}
        # A frees lane 1 (X came back) and opens a lane for Y: not lane 1 in the same row
        self.assertEqual(by_sha["X"].lane, 1)
        self.assertEqual(by_sha["Y"].lane, 2)
        # in the next rows lane 1 is free again and nothing is drawn there
        self.assertTrue(all(edge.from_lane != 1 and edge.to_lane != 1 for edge in by_sha["Y"].edges))

    def test_octopus_merge(self):
        rows = layout(history("O:A,B,C C:R B:R A:R R:"), "O")
        octopus = rows[0]
        targets = sorted(edge.to_lane for edge in octopus.edges if edge.from_pos == CENTER)
        self.assertEqual(targets, [0, 1, 2])
        self.assertEqual(lanes(rows)["R"], 0)
        self.assertEqual(rows[-1].width, 3)

    def test_merge_into_an_existing_lane(self):
        # the second parent of M is already awaited by another branch line: no new lane
        rows = layout(history("T:P M:B,P B:R P:R R:"), "M")
        merge = next(row for row in rows if row.commit.sha == "M")
        self.assertIn(Edge(0, CENTER, 1, BOTTOM, rows[0].color), merge.edges)
        self.assertEqual(max(row.width for row in rows), 2)

    def test_two_roots(self):
        rows = layout(history("M:A,X X: A:"), "M")
        self.assertEqual(lanes(rows), {"M": 0, "X": 1, "A": 0})
        self.assertEqual(rows[1].edges, [Edge(0, TOP, 0, BOTTOM, 0), Edge(1, TOP, 1, CENTER, rows[1].color)])

    def test_lane_zero_freed_after_the_head_root(self):
        rows = layout(history("H: Z:Y Y:"), "H")
        self.assertEqual(lanes(rows), {"H": 0, "Z": 0, "Y": 0})

    def test_without_head(self):
        rows = layout(history("B:A A:"))
        self.assertEqual(lanes(rows), {"B": 0, "A": 0})

    def test_pages_give_the_same_layout(self):
        commits = history("M:B,F2 F2:F1 T:F1 F1:A B:A A:R2,Y Y:R R2:R R:")
        whole = layout(commits, "M")
        builder = GraphLayout("M")
        paged = builder.add(commits[:3]) + builder.add(commits[3:5]) + builder.add(commits[5:])
        self.assertEqual([(r.lane, r.color, r.edges, r.width) for r in whole],
                         [(r.lane, r.color, r.edges, r.width) for r in paged])

    def test_every_edge_is_continued(self):
        """A line leaving a row at the bottom of lane L enters the next row at the top of lane L."""
        rows = layout(history("M:B,F2 F2:F1 T:F1 F1:A B:A A:R2,Y Y:R R2:R R:"), "M")
        for upper, lower in zip(rows, rows[1:]):
            out = {(e.to_lane, e.color) for e in upper.edges if e.to_pos == BOTTOM}
            into = {(e.from_lane, e.color) for e in lower.edges if e.from_pos == TOP}
            self.assertEqual(out, into, "between {} and {}".format(upper.commit.sha, lower.commit.sha))


if __name__ == "__main__":
    unittest.main()
