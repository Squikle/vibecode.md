"""`flow.py backlog-stale` (`backlog_stale.py`): each `docs/BACKLOG.md` row `needs grooming` now and `DAYS` days ago
(`git blame`, never a file time), and the watchdog's `WATCH[backlog-stale-<N>]` line while one is. Each commit's dates
are set by `GIT_AUTHOR_DATE` and `GIT_COMMITTER_DATE`. `python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

WORK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORK))
import backlog_stale  # noqa: E402

ENV = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
NOW = float(int(time.time()))
DAY = 86400
HEAD = "# Backlog\n\n| # | Batch | What | Status | Waits on | Same files as | Spec |\n|---|---|---|---|---|---|---|\n"
LONG = "`motion-inventory` Every motion of `web/src` in one list, complete by a count against a code search"
CUT = "motion-inventory Every motion of web/src in one list, com..."  # 60 characters, backticks dropped
ROWS = {10: ("`old-a` First old row", "needs grooming"), 11: (LONG, "needs grooming with `x`, after the pilot"),
        12: ("`ready-c` A groomed row", "ready"), 13: ("`edited-d` Reworded since", "needs grooming"),
        14: ("`tree-e` Edited, not committed", "Needs grooming")}
STALE_7 = [("10", 20, "old-a First old row"), ("11", 20, CUT), ("13", 20, "edited-d Reworded since, split"),
           ("14", 20, "tree-e Edited in the tree")]


def row(n, batch, status):
    return f"| {n} | {batch} | upkeep | {status} | nothing | nothing | `docs/specs/x.md` |\n"


def day(days_ago):
    return time.strftime("%Y-%m-%d", time.localtime(NOW - days_ago * DAY))


def table(order):
    return HEAD + "".join(row(n, *ROWS[n]) for n in order)


@unittest.skipIf(shutil.which("git") is None, "git is not installed")
class BacklogStale(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.repo, True)
        self.git("init", "-q", "-b", "main")
        (self.repo / "docs").mkdir()

    def git(self, *args, env=None):
        subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                       env=env or ENV, check=True, capture_output=True)

    def write(self, text):
        (self.repo / "docs" / "BACKLOG.md").write_text(text, encoding="utf-8")

    def commit(self, text, days_ago):
        """`text` None deletes the file."""
        (self.repo / "docs" / "BACKLOG.md").unlink() if text is None else self.write(text)
        stamp = f"{int(NOW - days_ago * DAY)} +0000"
        env = {**ENV, "GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp}
        self.git("add", "-A", env=env)
        self.git("commit", "-q", "-m", f"{days_ago} days ago", env=env)

    def backlog(self):
        """Rows 10-14 committed 20 days ago; a stray commit deleting the file and its restore 5 days ago; 2 days ago
        the rows reordered, 11 stamped as a reorder stamps a row it moves, 13 reworded and 15 added; 14 edited in the
        tree, not committed."""
        old = table(ROWS)
        self.commit(old, 20)
        self.commit(None, 5)
        self.commit(old, 5)
        new = table([12, 11, 13, 14, 10]).replace("Reworded since", "Reworded since, split").replace(
            "after the pilot", "after the pilot (owner 2026-12-07)") + row(15, "`new-f` Added 2 days ago",
                                                                           "needs grooming")
        self.commit(new, 2)
        self.write(new.replace("Edited, not committed", "Edited in the tree"))

    def test_a_row_needing_grooming_now_and_days_ago_is_stale(self):
        """A move, a reorder stamp, a reword or a tree edit never restarts the clock; a row not `needs grooming`
        never is. The date: the line's last touch by then, through a move and the restore."""
        self.backlog()
        for days, want in (
                (7, STALE_7),  # the default
                (1, [("10", 20, "old-a First old row"), ("14", 20, "tree-e Edited in the tree"), ("11", 2, CUT),
                     ("13", 2, "edited-d Reworded since, split"), ("15", 2, "new-f Added 2 days ago")]),
                (30, [])):
            with self.subTest(days=days):
                self.assertEqual(backlog_stale.stale(self.repo, NOW, days),
                                 [(n, day(ago), title) for n, ago, title in want])

    def test_the_command_lists_them_and_exits_0(self):
        self.backlog()
        for argv, code, first, rest in ((["--days", "7"], 0, "backlog-stale 4: ", STALE_7),
                                        (["--days", "30"], 0, "backlog-stale 0: ", []), (["--days", "x"], 2, "", [])):
            with self.subTest(argv=argv):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    self.assertEqual(backlog_stale.main(argv, self.repo, NOW), code)
                lines = out.getvalue().splitlines()
                if code:
                    self.assertEqual((lines, err.getvalue().strip()), ([], backlog_stale.USAGE))
                    continue
                self.assertTrue(lines[0].startswith(first), lines)
                self.assertEqual(lines[1:], [f"  {n:>4}  {day(ago)}  {title}" for n, ago, title in rest])

    def test_no_backlog_table_refuses_with_the_fix(self):
        for text in (None, "# Backlog\n\n| Id | Title |\n|---|---|\n"):
            with self.subTest(text=text):
                if text:
                    (self.repo / backlog_stale.FILE).parent.mkdir(parents=True, exist_ok=True)
                    (self.repo / backlog_stale.FILE).write_text(text, encoding="utf-8")
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    self.assertEqual(backlog_stale.main([], self.repo, NOW), 2)
                self.assertEqual(out.getvalue(), "")
                self.assertIn("table in docs/BACKLOG.md: set FILE and STATUS in tools/work/backlog_stale.py",
                              err.getvalue())

    def test_the_watch_line_counts_the_rows_in_its_key(self):
        """The count is in the key, so an ack of `backlog-stale-1` never hides a second stale row."""
        for days_ago, want in ((2, []), (20, ["WATCH[backlog-stale-1]"])):  # the second commit is older: HEAD
            with self.subTest(days_ago=days_ago):
                self.commit(HEAD + row(10, f"`old-{days_ago}` First old row", "needs grooming"), days_ago)
                got = backlog_stale.watch(self.repo, NOW)
                self.assertEqual([line.split(":")[0] for line in got], want)
                self.assertTrue(all("backlog-stale 1:" in line and "flow.py backlog-stale" in line for line in got))


if __name__ == "__main__":
    unittest.main()
