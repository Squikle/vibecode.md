"""remote-run.py with a stand-in ssh and a local far clone: `python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve()
RUN_PY = HERE.parents[1] / "remote-run.py"
LOCK_PY = next(p for p in (HERE.parents[2] / "ci" / "lock.py", HERE.parents[4] / "always" / "tools" / "ci" / "lock.py")
               if p.exists())  # a deployed project's, else the kit's
SPEC = importlib.util.spec_from_file_location("remote_run", RUN_PY)
rr = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(rr)
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
WHERE = ("plain", "with space")


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "core.autocrlf=false", "-C", str(root), *args], check=True, capture_output=True,
                   env={**os.environ, **GIT_ENV})


def repo(base: Path) -> Path:
    base.mkdir(parents=True)
    (base / "tools" / "ci").mkdir(parents=True)
    shutil.copy(LOCK_PY, base / "tools" / "ci" / "lock.py")
    (base / ".gitignore").write_text(".work/\ndeps/\n", encoding="utf-8")
    git(base, "init", "-q")
    git(base, "add", "-A")
    git(base, "commit", "-q", "-m", "start")
    return base


class Probe(unittest.TestCase):
    def test_only_a_far_side_with_uname_takes_the_run(self):
        for code, out, said in ((0, "Linux\n", None), (0, "Darwin\n", None), (255, "", "FAILED: ssh"),
                                (1, "", "no `uname`"), (0, "", "no `uname`")):
            with self.subTest(code=code, out=out):
                why = rr.not_posix(code, out)
                self.assertTrue(why is None if said is None else said in why, why)

    def test_a_probe_with_no_answer_is_an_ssh_failure_not_a_traceback(self):
        with mock.patch.object(rr.subprocess, "run", side_effect=subprocess.TimeoutExpired("ssh", 120)):
            code, out = rr.probe("ssh", "far")
        self.assertIn("no answer in 120 s", rr.not_posix(code, out))

    def test_main_exits_1_on_an_ssh_failure_and_2_on_a_far_side_with_no_uname(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        for code, out, rc in ((None, "", 1), (255, "", 1), (1, "", 2), (0, "", 2)):
            with self.subTest(code=code, out=out):
                log = tmp / f"remote-{code}.log"
                with mock.patch.object(rr, "probe", return_value=(code, out)):
                    got = rr.main(["--id", "r1", "--cmd", "true", "--host", "far", "--path", "/srv/p", "--log", str(log)])
                self.assertEqual(got, rc)
                self.assertNotIn("done ", log.read_text(encoding="utf-8"))


class Run(unittest.TestCase):
    """The tool's own steps, with a stand-in `ssh` first on PATH and `GIT_SSH_COMMAND=false`: no network."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        bin_ = self.tmp / "bin"
        bin_.mkdir()
        if os.name == "nt":
            (bin_ / "ssh.bat").write_text("@echo Linux\r\n@exit /b %FAKE_SSH_CODE%\r\n", encoding="utf-8")
        else:
            (bin_ / "ssh").write_text('#!/bin/sh\necho Linux\nexit "${FAKE_SSH_CODE:-0}"\n', encoding="utf-8")
            (bin_ / "ssh").chmod(0o755)
        self.path = f"{bin_}{os.pathsep}{os.environ.get('PATH', '')}"

    def run_it(self, root: Path, code: str) -> subprocess.CompletedProcess:
        env = {**os.environ, **GIT_ENV, "PATH": self.path, "FAKE_SSH_CODE": code, "GIT_SSH_COMMAND": "false"}
        return subprocess.run([sys.executable, "-I", str(RUN_PY), "--id", "r1", "--cmd", "true", "--host", "far",
                               "--path", "/srv/p"], cwd=root, capture_output=True, text=True, env=env, timeout=60)

    def test_a_failed_push_or_a_far_side_with_no_uname_stops_before_the_run(self):
        for where in WHERE:
            root = repo(self.tmp / where / "p")
            (root / "dirty.txt").write_text("x", encoding="utf-8")
            for code, rc, said in (("0", 1, "FAILED: push to far"), ("1", 2, "no `uname`")):
                with self.subTest(where=where, ssh_code=code):
                    done = self.run_it(root, code)
                    self.assertEqual(done.returncode, rc, done.stderr)
                    log = (root / ".work" / "remote-r1.log").read_text(encoding="utf-8")
                    self.assertTrue(log.startswith("start "), log)
                    self.assertIn(said, log)
                    self.assertIn("WARN: uncommitted changes are NOT tested", log)
                    self.assertNotIn("done ", log)


@unittest.skipIf(os.name == "nt", "the far side is macOS or Linux: its script runs on the POSIX hosts")
class FarScript(unittest.TestCase):
    """The script `bash -s` reads on the second machine, run here by bash against a local far clone."""

    def test_the_far_script_runs_the_command_under_the_lock_in_the_heads_worktree(self):
        cmd = "printf '%s' \"it's here\" > marker && test -f deps/x/pkg.txt && exit $CODE"
        for where in WHERE:
            for code in (0, 4):
                with self.subTest(where=where, code=code):
                    tmp = Path(tempfile.mkdtemp())
                    self.addCleanup(shutil.rmtree, tmp, True)
                    far = repo(tmp / where / "clone")
                    (far / "deps" / "x").mkdir(parents=True)
                    (far / "deps" / "x" / "pkg.txt").write_text("shared", encoding="utf-8")
                    git(far, "branch", "remote/r1")
                    sha = subprocess.run(["git", "-C", str(far), "rev-parse", "HEAD"], capture_output=True,
                                         text=True).stdout.strip()
                    script = rr.far_script("r1", cmd, str(far), ["deps/x"], sha)
                    done = subprocess.run(["bash", "-s"], input=script.encode(), capture_output=True, timeout=120,
                                          env={**os.environ, "CODE": str(code)})
                    out = done.stdout.decode() + done.stderr.decode()
                    self.assertEqual(done.returncode, code, out)
                    wt = Path(f"{far}-wt-remote-r1")
                    self.assertIn(f"testing {sha} in {wt}", out)
                    self.assertEqual((wt / "marker").read_text(encoding="utf-8"), "it's here")
                    self.assertFalse((far / ".work" / "e2e.lock").exists())


if __name__ == "__main__":
    unittest.main()
