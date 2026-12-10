"""`prune.py`: `flow.py prune` sorts a scratch repository's worktrees into REMOVE (merged, clean, not live), LIST
(stale, or merged but dirty) and KEEP; `--yes` removes the REMOVE ones only and deletes only merged branches. Fakes
for the sessions, the gates and the remover: no real worktree, session or gate is touched.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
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

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import prune  # noqa: E402

NOW = float(int(time.time()))
OLD = int(NOW - prune.STALE_S - 86400)  # a commit a day past the stale line


def git(repo, *args, at=None):
    env = {**os.environ, **({"GIT_AUTHOR_DATE": f"@{at} +0000", "GIT_COMMITTER_DATE": f"@{at} +0000"} if at else {})}
    done = subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "-c",
                           "core.hooksPath=", *args], capture_output=True, text=True, timeout=60, env=env)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def tree(repo, name, branch=None, base="main", commit_at=None):
    path = repo.parent / name
    git(repo, "worktree", "add", "-q", *(["-b", branch] if branch else ["--detach"]), str(path), base)
    if commit_at:
        (path / f"{name}.txt").write_text(name)
        git(path, "add", ".")
        git(path, "commit", "-q", "-m", name, at=commit_at)
    return path


def session(sid, title, quiet_min, busy=False):
    ms = NOW * 1000
    return {"id": sid, "title": title, "time": {"updated": ms - quiet_min * 60_000, "idle": ms - quiet_min * 60_000,
                                                "busy": ms - (quiet_min - 1 if busy else quiet_min + 5) * 60_000}}


class Fake:
    def __init__(self, repo, blind=False, code=0):
        self.repo, self.blind, self.code, self.removed = repo, blind, code, []
        self.gated = {git(repo, "rev-parse", "gated")}

    def sessions(self):
        return None if self.blind else [session("ses_busy", "Lane: busy", 0, busy=True),
                                        session("ses_done", "Lane: done", 600)]  # merged, quiet 10 h: DONE

    def jobs(self):
        return {}

    def gate_live(self, sha):
        return sha in self.gated

    def remove(self, path):
        self.removed.append(path.name)
        if self.code:
            return self.code, f"remove: exit {self.code}"
        return prune.Real(self.repo).remove(path)


WANT = {"proj": "KEEP", "wt-cut": "REMOVE", "wt-det": "REMOVE", "wt-merged": "REMOVE", "wt-dirty": "LIST",
        "wt-live": "KEEP", "wt-kept": "KEEP", "wt-gated": "KEEP", "wt-stale": "LIST", "wt-fresh": "KEEP",
        "wt-stale-dirty": "LIST"}


class Prune(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, tmp, True)
        self.repo = main = tmp / "proj"
        main.mkdir()
        git(main, "init", "-q", "-b", "main")
        for key, value in (("user.name", "t"), ("user.email", "t@t"), ("core.hooksPath", "")):
            git(main, "config", key, value)
        (main / "a.txt").write_text("a\n")
        git(main, "add", ".")
        git(main, "commit", "-q", "-m", "a", at=OLD)
        git(main, "branch", "old-main")
        tree(main, "wt-cut", "cut")                          # cut from main long ago, nothing of its own: in main, old
        tree(main, "wt-det", None, "old-main")               # detached at an old main commit
        for name, branch in (("wt-merged", "done"), ("wt-dirty", "dirtydone"), ("wt-live", "busy"),
                             ("wt-kept", "kept-one"), ("wt-gated", "gated")):
            tree(main, name, branch, commit_at=int(NOW))
            git(main, "merge", "-q", "--no-ff", "--no-edit", branch)
        (tmp / "wt-dirty" / "scratch.log").write_text("untracked\n")
        tree(main, "wt-stale", "old", "old-main", commit_at=OLD)  # unmerged, no commit for over STALE_S
        tree(main, "wt-fresh", "fresh", commit_at=int(NOW))       # unmerged, a commit now
        tree(main, "wt-stale-dirty", "olddirty", "old-main", commit_at=OLD)
        (tmp / "wt-stale-dirty" / "a.txt").write_text("changed\n")

    def run_yes(self, fake):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = prune.main(["--yes", "--keep", "wt-kept"], real=fake, repo=self.repo, work=self.repo / ".work",
                              now=NOW)
        return code, out.getvalue()

    def branches(self):
        return set(git(self.repo, "branch", "--format=%(refname:short)").split())

    def test_survey_sorts_merged_stale_dirty_live_and_kept_trees(self):
        rows = prune.survey(self.repo, Fake(self.repo), keep={"wt-kept"}, now=NOW)
        self.assertEqual({r["name"]: r["kind"] for r in rows}, WANT)
        why = {r["name"]: r["why"] for r in rows}
        self.assertTrue(why["proj"].startswith("protected") and why["wt-live"].startswith("live: ses_busy"), why)
        self.assertTrue(why["wt-gated"].startswith("live: a gate") and why["wt-kept"] == "--keep", why)
        self.assertTrue(why["wt-dirty"].startswith("merged but dirty: ?? scratch.log"), why)
        self.assertTrue(why["wt-stale-dirty"].startswith("stale") and "dirty: M a.txt" in why["wt-stale-dirty"], why)

    def test_yes_removes_only_the_merged_and_deletes_only_merged_branches(self):
        fake = Fake(self.repo)
        code, out = self.run_yes(fake)
        self.assertEqual((code, sorted(fake.removed)), (0, ["wt-cut", "wt-det", "wt-merged"]), out)
        left = {p.name for p in self.repo.parent.iterdir()}
        self.assertLessEqual({"wt-dirty", "wt-live", "wt-kept", "wt-gated", "wt-stale", "wt-fresh", "wt-stale-dirty"},
                             left)
        self.assertFalse({"wt-cut", "wt-det", "wt-merged"} & left)
        self.assertTrue((self.repo.parent / "wt-dirty" / "scratch.log").exists())
        self.assertFalse({"done", "cut"} & self.branches())
        self.assertLessEqual({"old", "fresh", "olddirty", "dirtydone"}, self.branches())
        self.assertIn("worktrees: 11 before, 8 after", out)
        self.assertTrue((self.repo / ".work" / "flow" / "prune.log").is_file())

    def test_unreadable_sessions_refuse_and_a_refused_tree_is_skipped(self):
        for fake, tried, said in (
                (dict(blind=True), [], "refused: nothing removed"),  # a live lane would not be seen
                (dict(code=1), ["wt-cut", "wt-det", "wt-merged"], "FAILED wt-cut: remove: exit 1")):  # next one tried
            with self.subTest(fake=fake):
                fake = Fake(self.repo, **fake)
                code, out = self.run_yes(fake)
                self.assertEqual((code, sorted(fake.removed)), (1, tried))
                self.assertIn(said, out)
                self.assertEqual(len(git(self.repo, "worktree", "list").splitlines()), 11)
                self.assertLessEqual({"done", "cut"}, self.branches())  # no branch of a kept tree is deleted
                if tried:
                    log = (self.repo / ".work" / "flow" / "prune.log").read_text(encoding="utf-8")
                    self.assertIn("FAILED", log)

    def test_a_tree_git_cannot_read_is_listed_never_removed(self):
        dot = self.repo.parent / "wt-merged" / ".git"
        dot.unlink()  # a hidden file takes no write over it on some systems
        dot.write_text("gitdir: nowhere\n")  # `git status` fails: dirt, not clean
        row = next(r for r in prune.survey(self.repo, Fake(self.repo), keep=set(), now=NOW) if r["name"] == "wt-merged")
        self.assertEqual((row["kind"], row["why"].split(":")[0]), ("LIST", "merged but dirty"))

    def test_usage(self):
        for argv in (["--keep"], ["--keep", "--yes"], ["--bogus"], ["--yes", "--yes"]):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(prune.main(argv, real=Fake(self.repo), repo=self.repo), 2)


if __name__ == "__main__":
    unittest.main()
