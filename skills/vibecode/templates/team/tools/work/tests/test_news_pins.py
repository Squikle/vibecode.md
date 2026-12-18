"""news_pins.py (`flow.py pins`, `WATCH[pins-stale]`) and tree_watch.py (`WATCH[main-dirty]`), on a scratch
repository, its `.work/coordinator-log.md` and a news store beside it.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import importlib.util
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import kit_tree

WORK = kit_tree.WORK
T0 = time.mktime(time.strptime("2026-01-02 19:00", "%Y-%m-%d %H:%M"))  # local, as the log's stamps
NOW = T0 + 3 * 3600
LOG = """2026-01-02 18:50 ASKED the owner about box-ip and old-pin
2026-01-02 19:09 DONE box-ip: the box answers on its new address
- 2026-01-02 19:2x second-box settled by their word
an unstamped line naming row-422: under the 19:2x one
2026-01-02 ~20 READY row-422; box-ipx is another tag
"""


def module(name):
    spec = importlib.util.spec_from_file_location(name, WORK / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def keys(lines):
    return [p[6:p.index("]")] for p in lines]


def rmtree(path):
    """Git's object files are read-only: some systems remove them only after a chmod."""
    for f in Path(path).rglob("*"):
        if f.is_file():
            os.chmod(f, stat.S_IWRITE)
    shutil.rmtree(path, True)


def git(repo, *args):
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}
    return subprocess.run(["git", "-C", str(repo), "-c", "core.autocrlf=false", *args], check=True, env=env,
                          capture_output=True, text=True).stdout.strip()


def item(tag, kind, minutes, directory, text="x"):
    at = (T0 + minutes * 60) * 1000
    return {"tag": tag, "kind": kind, "text": text, "created": at, "updated": at, "directory": str(directory)}


class Repo(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(rmtree, self.tmp)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / ".gitignore").write_text(".work/\n", encoding="utf-8")
        (self.repo / "docs").mkdir()
        (self.repo / "docs" / "a.md").write_text("a\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "base")
        self.work = self.repo / ".work"
        self.work.mkdir()


class Pins(Repo):
    def setUp(self):
        super().setUp()
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "Log the feat-a merge.")
        r, sub = self.repo, self.repo / "docs"
        items = [item("box-ip", "waits on you", 0, r), item("old-pin", "waits on you", 30, r),
                 item("second-box", "bug", 0, r), item("row-422", "waits on you", 0, sub),  # a folder inside it
                 item("feat-a", "bug", 0, r), item("never-named", "bug", 0, r),
                 item("news-one", "news", 0, r, text="box-ip"), item("box-ip-news", "news", 0, r),
                 item("checked", "waits on you", 0, r, text="y"), item("rechecked", "bug", 0, r, text="new"),
                 item("other", "waits on you", 0, self.tmp / "else"), item("repo2", "bug", 0, self.tmp / "repo2"),
                 item("nowhere", "bug", 0, ""), item("key-needed", "blocks", 0, r)]
        checks = {"checked": {"at": 1, "kind": "waits on you", "text": "y"},
                  "rechecked": {"at": 1, "kind": "bug", "text": "old"}}  # its text changed after the check: open again
        self.store = self.tmp / "news"
        self.store.mkdir()
        (self.store / "items.json").write_text(json.dumps({"v": 1, "items": {i["tag"]: i for i in items}}),
                                               encoding="utf-8")
        (self.store / "checks.json").write_text(json.dumps({"v": 1, "checks": checks}), encoding="utf-8")
        (self.work / "coordinator-log.md").write_text(LOG, encoding="utf-8")
        self.pins = module("news_pins")
        self.pins.STORE = self.store

    def test_each_open_pin_with_its_newest_hit_and_a_flag(self):
        got = {p.tag: (p.flag, p.hit_line) for p in self.pins.sweep(self.work)}
        self.assertEqual(got, {
            "box-ip": ("newer", 2),           # 19:09 after its 19:00 pin; `box-ipx` is no hit
            "old-pin": ("", 1),                # its one hit, 18:50, before the 19:30 pin
            "second-box": ("newer", 3),        # `19:2x`: 19:20
            "row-422": ("newer", 5),           # `~20`: 20:00, after the unstamped line under 19:2x
            "feat-a": ("merged", 0),           # main's log: `Log the feat-a merge.`
            "never-named": ("", 0),
            "news-one": ("", 0), "box-ip-news": ("", 0),  # a tag is a whole word: `box-ip` is not `box-ip-news`
            "rechecked": ("", 0), "key-needed": ("", 0)})            # `other`, `repo2` (a sibling folder's name) and `nowhere`: not this repo's

    def test_a_review_or_round_branchs_merge_merges_its_batch(self):
        """A review's fix branch or a round's (`<id>-rev`, `<id>-r2`) merges its batch's id too: else that pin is never
        `merged`."""
        for s in ("Merge feat-b-rev: the review's fixes.", "Merge feat-c-r2, feat-d: two rounds."):
            git(self.repo, "commit", "-q", "--allow-empty", "-m", s)
        got = self.pins.merged_ids(self.repo)
        self.assertLessEqual({"feat-a", "feat-b", "feat-b-rev", "feat-c", "feat-d"}, got)
        self.assertNotIn("feat-bx", got)

    def test_a_done_line_since_its_update_closes_a_bug_or_news_never_a_wait(self):
        """pin-done-close: the plugin checks a pin only for a done of the session that pinned it; any session's done
        line (`dones.json`) after the pin's update closes a bug or a news, a wait only the owner's check."""
        dones = [{"tag": t, "sessionID": "other", "at": (T0 + 10 * 60) * 1000} for t in ("never-named", "news-one",
                                                                                     "box-ip", "key-needed")]
        dones.append({"tag": "feat-a", "sessionID": "other", "at": (T0 - 60) * 1000})  # before its update: open
        (self.store / "dones.json").write_text(json.dumps({"v": 1, "dones": dones}), encoding="utf-8")
        got = {p.tag for p in self.pins.sweep(self.work)}
        self.assertEqual({"never-named", "news-one"} & got, set())
        self.assertLessEqual({"box-ip", "key-needed", "feat-a", "second-box"}, got)  # a block: like a wait

    def test_the_command_lists_waits_and_bugs_flagged_first(self):
        def run(*args):
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = self.pins.main(list(args))
            return code, buf.getvalue().splitlines()
        code, out = run("--work", str(self.work))
        self.assertEqual(code, 0)
        self.assertTrue(out[0].startswith(f"pins 8 open of {self.repo} (1 blocks, 3 waits, 4 bug; 2 news: --all): 4 flagged"), out)
        self.assertEqual([line.split()[:2] for line in out[1:]], [
            ["blocks", "key-needed"], ["!", "waits"], ["!", "waits"], ["waits", "old-pin"], ["!", "bug"], ["!", "bug"], ["bug", "never-named"],
            ["bug", "rechecked"]], out)
        self.assertIn("L2: 2026-01-02 19:09 DONE box-ip", out[2])
        self.assertIn("merged into main", "\n".join(out))
        self.assertEqual(len(run("--work", str(self.work), "--all")[1]), 1 + 10)
        with mock.patch("sys.stderr", io.StringIO()):
            self.assertEqual(self.pins.main(["--days"]), 2)
        flow = subprocess.run([sys.executable, "-I", "-X", "utf8", str(WORK / "flow.py"), "pins", "--work",
                               str(self.work), "--store", str(self.store)], capture_output=True, text=True,
                              encoding="utf-8")
        self.assertEqual((flow.returncode, flow.stdout.splitlines()), (0, out), flow.stderr)

    def test_the_watchdog_counts_the_flagged_waits_and_bugs(self):
        """News pins are FYI and never counted; no log or no store: nothing to say."""
        got = self.pins.watch(self.work, NOW)
        self.assertEqual(keys(got), ["pins-stale"], got)
        self.assertTrue(got[0].startswith("WATCH[pins-stale]: 4 open"), got)
        self.assertIn("flow.py pins", got[0])
        self.assertIn("box-ip", got[0])
        with mock.patch.dict(os.environ, {"NEWS_DATA": str(self.store)}):  # tree_watch loads its own news_pins
            self.assertEqual(keys(module("tree_watch").watch(self.work, NOW)), ["pins-stale"])
        (self.store / "items.json").unlink()
        self.assertEqual(self.pins.watch(self.work, NOW), [])
        (self.work / "coordinator-log.md").unlink()
        self.assertEqual(self.pins.watch(self.work, NOW), [])


class MainDirty(Repo):
    def aged(self, rel, minutes):
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("lane\n", encoding="utf-8")
        os.utime(path, (NOW - minutes * 60,) * 2)

    def test_main_s_tree_with_a_change_no_merge_made(self):
        """The tree on branch `main` (`git worktree list`; here the repository itself), from the main tree's `.work`."""
        for change, minutes, merging, want in (
                (None, 30, False, []),
                ("edit", 30, False, ["main-dirty"]),   # a tracked file changed 30 min ago, no merge running
                ("new", 30, False, ["main-dirty"]),    # a file no commit has
                ("gone", 30, False, ["main-dirty"]),   # a deleted file: no mtime, so as old as it gets
                ("mcp", 30, False, []),                # `.playwright-mcp/`: the browser tool's own, never a lane's
                ("edit", 2, False, []),                # under SETTLE_MIN: integrate.py edits docs between commits
                ("edit", 30, True, [])):               # a merge in progress (MERGE_HEAD)
            with self.subTest(change=change, minutes=minutes, merging=merging):
                git(self.repo, "checkout", "-q", "--", ".")
                git(self.repo, "clean", "-q", "-f", "-d")
                (self.repo / ".git" / "MERGE_HEAD").unlink(missing_ok=True)
                if change in ("edit", "new", "mcp"):
                    self.aged({"edit": "docs/a.md", "new": "docs/b.md", "mcp": ".playwright-mcp/page.yml"}[change],
                              minutes)
                if change == "gone":
                    (self.repo / "docs" / "a.md").unlink()
                if merging:
                    (self.repo / ".git" / "MERGE_HEAD").write_text(git(self.repo, "rev-parse", "HEAD") + "\n",
                                                                   encoding="utf-8")
                got = module("tree_watch").dirty(self.work, NOW)
                self.assertEqual(keys(got), want, got)
                if want:
                    self.assertIn(str(self.repo), got[0])
                    self.assertIn("git -C", got[0])

    def test_no_main_tree_or_no_git_says_nothing(self):
        """`inside`: a test's temp `.work` in a plain folder of a dirty checkout on `main`: git walks up to that
        checkout, which is not this `.work`'s. `fake_git`: a bare `.git/worktrees` folder is no checkout."""
        self.aged("stray.txt", 30)
        for inside, fake_git in ((False, False), (True, False), (True, True)):
            with self.subTest(inside=inside, fake_git=fake_git):
                root = Path(tempfile.mkdtemp(dir=self.repo if inside else self.tmp))
                (root / ".work").mkdir()
                if fake_git:
                    (root / ".git" / "worktrees" / "wt0").mkdir(parents=True)
                self.assertEqual(module("tree_watch").dirty(root / ".work", NOW), [])


if __name__ == "__main__":
    unittest.main()
