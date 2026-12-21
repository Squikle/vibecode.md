"""`tools/work/gate_coord.py`: the coordinator's own two spawn-gate rules (`spawn-line`, `start-read`); their gate
cases with the other rules' are test_role_gate.py's `CASES`. Here `brief_read` on a session database.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests -p test_gate_coord.py`."""
import contextlib
import json
import math
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gate_coord  # noqa: E402

LINES = 125  # the team brief's length when a read of line 1 alone passed (kit-sync r2 #3)


def tool(name, status="completed", result=None, **inp):
    """A tool part; `result`: what its state stores of the result (`output`, `content`, `metadata`), none by default."""
    return json.dumps({"type": "tool", "name": name, "state": {"status": status, "input": inp, **(result or {})}})


def lines(first, last, tail=""):
    """The read tool's returned text of lines `first` to `last` (`<n>: <text>`), then `tail`."""
    return "\n".join(f"{n}: line {n}" for n in range(first, last + 1)) + tail


def brief_read(parts, comps, total=LINES):
    """`gate_coord.brief_read` of the session `top` in `/p/x`, whose brief has `total` lines: `parts` (time, the tool
    part, its session when not `top`), `comps` its compactions' times."""
    with contextlib.closing(sqlite3.connect(":memory:")) as db:
        db.executescript("create table session_message (session_id text, type text, time_created integer);"
                         "create table session_part (session_id text, type text, time_created integer, data text);"
                         "create table session_v2 (id text, directory text);"
                         "insert into session_v2 values ('top', '/p/x');")
        db.executemany("insert into session_message values ('top', 'compaction', ?)", [(t,) for t in comps])
        db.executemany("insert into session_part values (?, 'tool', ?, ?)",
                       [(p[2] if p[2:] else "top", p[0], p[1]) for p in parts])
        return gate_coord.brief_read(db, "top", Path("/p/x"), total)


MINE = "docs/workflow/coordinator.md"
BRIEF, THEIRS = f"/p/x/{MINE}", f"/q/y/{MINE}"  # the session's checkout `/p/x`, another one's


class BriefRead(unittest.TestCase):
    """The last compaction (0: none) and the newest read of `docs/workflow/coordinator.md` after it, by the read tool;
    a shell read (a silent one proves nothing), another file, a failed read, an older read, another session's or
    another checkout's copy never counts (kit-spawn-guards r2 #5, r3 #2): a relative path reads from the session's
    folder (`session_v2.directory`)."""

    def test_only_a_read_of_the_brief_after_the_last_compaction_counts(self):
        for name, parts, comps, want in (
                ("no compaction, a read", [(100, tool("read", path=BRIEF))], [], [0, 100]),
                ("no compaction, no read", [], [], [0, None]),
                ("a read before the compaction", [(100, tool("read", path=BRIEF))], [200], [200, None]),
                ("a read after the last one", [(100, tool("read", path=BRIEF)), (300, tool("read", filePath=BRIEF))],
                 [50, 200], [200, 300]),
                ("a shell read", [(300, tool("shell", command=f"sed -n 1,80p {MINE}"))], [200], [200, None]),
                ("a silent shell read", [(300, tool("shell", command=f"head -n 0 {BRIEF}"))], [], [0, None]),
                ("a sibling file", [(300, tool("read", path="/p/x/docs/workflow/coordinator-more.md"))], [200],
                 [200, None]),
                ("a failed read", [(300, tool("read", status="error", path=BRIEF))], [200], [200, None]),
                ("a shell line that only names it",
                 [(300, tool("shell", command="git log -- docs/workflow/coordinator.md"))],
                 [200], [200, None]),
                ("another session's read", [(300, tool("read", path=BRIEF), "other")], [200], [200, None]),
                ("another checkout's copy", [(300, tool("read", path=THEIRS))], [], [0, None]),
                ("a relative read in its folder", [(300, tool("read", path=MINE))], [], [0, 300]),
                ("a relative read from elsewhere", [(300, tool("read", path=f"../y/{MINE}"))], [], [0, None])):
            with self.subTest(name):
                self.assertEqual(brief_read(parts, comps)[:2], want)

    def test_only_reads_that_cover_every_line_count(self):
        """kit-sync r2 #3: a read of line 1 alone passed. The reads since the last compaction must cover READ_SHARE of
        its LINES lines: no `offset`/`limit` (the read tool's default READ_LIMIT lines), or ranges that leave few out."""
        for name, parts, comps, want in (
                ("line 1 alone", [(100, tool("read", filePath=BRIEF, offset=1, limit=1))], [], [0, None, 1]),
                ("the first 80 lines", [(100, tool("read", filePath=BRIEF, limit=80))], [], [0, None, 80]),
                ("no offset or limit", [(100, tool("read", filePath=BRIEF))], [], [0, 100, LINES]),
                ("two ranges that cover it", [(100, tool("read", filePath=BRIEF, limit=80)),
                                              (300, tool("read", filePath=BRIEF, offset=81, limit=45))],
                 [], [0, 300, LINES]),
                ("two ranges with a gap", [(100, tool("read", filePath=BRIEF, limit=80)),
                                           (300, tool("read", filePath=BRIEF, offset=82))], [], [0, 300, LINES - 1]),
                ("offset 0 reads from line 1", [(100, tool("read", filePath=BRIEF, offset=0, limit=LINES))], [],
                 [0, 100, LINES]),
                ("a whole read before the compaction, line 1 after",
                 [(100, tool("read", filePath=BRIEF)), (300, tool("read", filePath=BRIEF, limit=1))], [200],
                 [200, None, 1])):
            with self.subTest(name):
                self.assertEqual(brief_read(parts, comps), want + [LINES])

    def test_a_read_of_most_of_the_brief_counts(self):
        """A one-line edit to the brief after its whole read refused the next spawn (`123 of 124 lines`): reads that
        cover READ_SHARE of its lines now pass; one line fewer is refused."""
        need = math.ceil(LINES * gate_coord.READ_SHARE)
        for name, parts, total, want in (
                ("a whole read, then a line added", [(100, tool("read", filePath=BRIEF, limit=LINES))], LINES + 1,
                 [0, 100, LINES]),
                ("its share exactly", [(100, tool("read", filePath=BRIEF, limit=need))], LINES, [0, 100, need]),
                ("a line under its share", [(100, tool("read", filePath=BRIEF, limit=need - 1))], LINES,
                 [0, None, need - 1])):
            with self.subTest(name):
                self.assertEqual(brief_read(parts, [], total), want + [total])

    def test_a_read_cut_short_counts_only_the_lines_it_returned(self):
        """kit-sync r3 #2: a read with no `limit` that stopped early (a byte cap) was credited with every line. The
        lines it returned count: `metadata.display`'s span, else the `N: ` lines of its `output` or stored `content`."""
        capped = {"output": "<path>x</path>\n<type>file</type>\n<content>\n" + lines(1, 100, "\n\n(Output capped "
                  "at 50 KB. Showing lines 1-100. Use offset=101 to continue.)\n</content>")}
        rest = {"output": "<content>\n" + lines(101, LINES, f"\n\n(End of file - total {LINES} lines)\n</content>")}
        stored = {"content": [{"type": "text", "text": "Read file x, lines 1-60\n" + lines(1, 60, "\n[Output "
                                                       "truncated. Continue reading with offset: 61]")}]}
        shown = {"metadata": {"display": {"type": "file", "lineStart": 1, "lineEnd": 90, "truncated": True}}}
        for name, parts, want in (
                ("cut short at line 100", [(100, tool("read", filePath=BRIEF, result=capped))], [0, None, 100]),
                ("then the missing range", [(100, tool("read", filePath=BRIEF, result=capped)),
                                            (300, tool("read", filePath=BRIEF, offset=101, result=rest))],
                 [0, 300, LINES]),
                ("stored content cut at 60", [(100, tool("read", path=BRIEF, result=stored))], [0, None, 60]),
                ("its display span", [(100, tool("read", filePath=BRIEF, result=shown))], [0, None, 90])):
            with self.subTest(name):
                self.assertEqual(brief_read(parts, []), want + [LINES])

    def test_a_partial_read_is_refused_with_how_much_was_read(self):
        for got, want in (([200, None, 1, LINES], f"only 1 of the {LINES} lines of {MINE} read since its last "
                                                  "compaction"),
                          ([0, None, 0, LINES], f"no read of {MINE} since its start"),
                          ([200, 300, LINES, LINES], None)):
            with self.subTest(got=got):
                hit = gate_coord.start_read(got, {})
                self.assertEqual(hit and hit[0].split(" (")[0], want)
                if got[2] and hit:
                    self.assertIn("whole with the read tool (no offset or limit)", hit[1])

    def test_start_read_owner_waiver_passes_and_logs_words(self):
        got = [200, None, 0, LINES]
        for label, prompt, waived in (
            ("no waiver", "fresh: new batch", None),
            ("empty waiver", 'Waive start-read: ""', None),
            ("placeholder waiver", 'Waive start-read: "<their words>"', None),
            ("owner waiver", 'fresh: new batch\nWaive start-read: "waive, go ahead"', 'Waive start-read: "waive, go ahead"'),
        ):
            with self.subTest(label):
                seen = {}
                hit = gate_coord.start_read(got, seen, prompt)
                self.assertEqual(seen.get("waive"), waived)
                self.assertEqual(hit is None, waived is not None)
                self.assertIs(gate_coord.JUDGES["start-read"]("builder", "fresh", seen), waived is None)
                if hit:
                    self.assertIn("Waive start-read:", hit[1])


if __name__ == "__main__":
    unittest.main()
