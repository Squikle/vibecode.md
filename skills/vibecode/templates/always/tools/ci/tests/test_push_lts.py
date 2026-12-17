"""`push_lts.py`: main's tip pushed fast-forward only to each mirror the machine names; a refused or unreachable mirror
is one word in the log, never a force; no setting refuses `run` with the entry to add. Scratch repos only."""
import no_ssh  # noqa: F401  (no test reaches another machine)
import contextlib
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_gate  # noqa: F401  (puts tools/ci on the path)
import push_lts


def git(cwd, *args) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


class Setting(unittest.TestCase):
    def test_off_on_and_a_setting_it_would_misread(self):
        self.assertIsNone(push_lts.setting({}))
        self.assertEqual(push_lts.setting({"lts": {"to": ["origin"]}}), {"to": ["origin"], "branch": "lts"})
        for name, given, want in (("a word, not a list", {"to": "origin"}, "lts: `to` 'origin' is no list"),
                                  ("empty", {"to": []}, "lts: `to` [] is no list"),
                                  ("an option", {"to": ["--mirror"]}, "is no list of mirrors: add `\"lts\""),
                                  ("a branch option", {"to": ["origin"], "branch": "-f"}, "lts: `branch` '-f'")):
            with self.subTest(name), self.assertRaises(SystemExit) as e:
                push_lts.setting({"lts": given})
            self.assertIn(want, str(e.exception))

    def test_run_with_no_setting_refuses_with_its_fix(self):
        old = push_lts.core.load
        push_lts.core.load = lambda path: {"main": "."}
        try:
            for argv, code, want in ((["run"], 2, "lts: off on this machine: add `\"lts\": {\"to\": [\"origin\"]}`"),
                                     (["run", "--dry"], 2, "to .work/ci/machine.json"),
                                     (["lag"], 0, ""), (["run", "--now"], 2, "python3 -I tools/ci/push_lts.py kick")):
                err, out = io.StringIO(), io.StringIO()
                with self.subTest(argv), contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
                    self.assertEqual(push_lts.main(argv), code)
                    self.assertIn(want, err.getvalue())
                    self.assertEqual(out.getvalue(), "")
        finally:
            push_lts.core.load = old


class Mirror(unittest.TestCase):
    """A main tree and a bare mirror; each run pushes main's tip to the mirror's `lts`."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.tree, self.bare = root / "main", root / "mirror.git"
        self.tree.mkdir()
        git(self.tree, "init", "-q", "-b", "main")
        git(self.tree, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "one")
        git(root, "init", "-q", "--bare", str(self.bare))
        self.config = {"main": str(self.tree), "lts": {"to": [self.bare.as_posix()]}}

    def tearDown(self):
        self.tmp.cleanup()

    def commit(self, msg: str) -> str:
        git(self.tree, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", msg)
        return git(self.tree, "rev-parse", "HEAD")

    def push(self, **runner) -> int:
        push_lts.mark(self.config)
        slept = []
        code = push_lts.run(self.config, self.tree, sleep=slept.append, wait=push_lts.DEBOUNCE_S, **runner)
        self.assertEqual(slept, [push_lts.DEBOUNCE_S])
        return code

    def test_main_follows_then_a_moved_lts_is_refused_never_forced(self):
        spawned = []
        self.assertEqual(push_lts.kick(self.config, spawn=spawned.append), "lts: kicked")
        self.assertEqual(spawned[0][-1], "run-marked")
        self.assertEqual(push_lts.kick({"main": str(self.tree)}, spawn=spawned.append), "lts: off on this machine")
        self.assertEqual(self.push(), 0)
        sha = git(self.tree, "rev-parse", "HEAD")
        self.assertEqual(git(self.bare, "rev-parse", "refs/heads/lts"), sha)
        self.assertEqual(self.push(), 0)  # a second push of the same tip: nothing to move
        mirror = self.bare.as_posix()
        self.assertEqual(push_lts.status(self.config)[0][0][:len(mirror) + 16], f"lts {mirror} ok {sha[:8]}")
        side = self.commit("side")
        git(self.tree, "push", "-q", mirror, f"{side}:refs/heads/lts")  # lts moved on its own
        git(self.tree, "reset", "-q", "--hard", sha)
        moved = self.commit("two")
        self.assertEqual(self.push(), 1)
        self.assertEqual(git(self.bare, "rev-parse", "refs/heads/lts"), side)  # never forced
        word = push_lts.read_state(self.config)["mirrors"][mirror]["word"]
        self.assertTrue(word.startswith("refused("), word)
        self.assertEqual(push_lts.status(self.config)[1], True)
        log = (self.tree / ".work" / "lts" / "push.log").read_text(encoding="utf-8").splitlines()
        self.assertEqual((len(log), log[-1].split()[2], log[-1].split()[3].startswith(f"{mirror}=refused(")),
                         (3, moved[:8], True))
        self.assertIn("push_lts.py run", push_lts.lag(self.config, self.tree, now=10 ** 11)[0])

    def test_an_unreachable_mirror_is_down_and_the_lag_names_it(self):
        gone = (Path(self.tmp.name) / "gone.git").as_posix()
        self.config["lts"]["to"] = [self.bare.as_posix(), gone]
        lock, seen = push_lts.files(self.config)["lock"], []

        def runner(cmd, **kw):  # each push ages the lock past autodeploy.STALE_S, as a slow mirror would
            seen.append(lock.stat().st_mtime)
            os.utime(lock, (1, 1))
            return push_lts.core.run(cmd, **kw)

        self.assertEqual(self.push(runner=runner), 1)
        self.assertEqual(len(seen), 2)
        self.assertTrue(all(t > 1 for t in seen), seen)  # renewed before each mirror: never taken as stale
        state = push_lts.read_state(self.config)
        self.assertEqual(state["mirrors"][self.bare.as_posix()]["word"], "ok")
        self.assertTrue(state["mirrors"][gone]["word"].startswith("down("), state["mirrors"][gone]["word"])
        self.assertEqual(push_lts.lag(self.config, self.tree, now=state["moved"] + 60), [])  # under LAG_MIN
        late = push_lts.lag(self.config, self.tree, now=state["moved"] + 16 * 60)
        self.assertEqual(len(late), 1)
        self.assertTrue(late[0].startswith(f"WATCH[lts-lag] {gone} lts is not main's {state['main'][:8]} for 16 min "
                                           "(last: down("), late[0])
        self.assertEqual(push_lts.dry(self.config, self.tree)[1],
                         f"  git push --no-follow-tags {self.bare.as_posix()} {state['main']}:refs/heads/lts")

    def test_a_refused_delete_of_the_run_lock_is_tried_again(self):
        """A reader with the lock open can make its delete refused: each background `run` still ends with its exit
        code and frees the lock, never a traceback with the lock left until `autodeploy.STALE_S`."""
        real, deploy = Path.unlink, push_lts.autodeploy
        runs = {"autodeploy": (deploy, lambda: deploy.run(self.config, self.tree, deploy=lambda c, t: (0, []),
                                                           check=lambda c: True)),
                "push_lts": (push_lts, lambda: push_lts.run(self.config, self.tree))}
        for name, (tool, run) in runs.items():
            with self.subTest(name):
                held, count = tool.files(self.config)["lock"], [0]

                def unlink(p, missing_ok=False):
                    if p == held and count[0] < 2:
                        count[0] += 1
                        raise PermissionError(13, "in use by another process", str(p))
                    return real(p, missing_ok=missing_ok)

                tool.mark(self.config)
                with mock.patch.object(Path, "unlink", unlink):
                    self.assertEqual(run(), 0)
                self.assertEqual((count[0], held.exists()), (2, False))


if __name__ == "__main__":
    unittest.main()
