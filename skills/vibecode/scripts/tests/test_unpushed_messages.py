"""A commit message goes public with its push: one of the kit's named the source project in `v3.0.0-beta.2`. So no
message not pushed yet (`git log @{upstream}..HEAD`, subject and body, merges too) names the source project or the
owner, by the same words and exceptions as `test_no_source_names.py` (its `hits`). Skipped, with why, where there is
no git, no checkout or no upstream. Pushed messages stay as they are (the owner's call): the whole history is never
read, so a pushed name cannot keep this red. A hit: reword it before the push, `git commit --amend` for the last
commit, `git rebase -i @{upstream}` for an older one (run: python3 -X utf8 -m unittest discover -s scripts/tests)."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_no_source_names import HANDLE, OWNER, SOURCE, hits  # noqa: E402
from test_portable import REPO  # noqa: E402


def git(root, *args) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8",
                          errors="replace")


def unpushed(root: Path) -> list[str]:
    """Each hit in a message of `@{upstream}..HEAD`, as `commit <sha>:<line>: <text>` (line 1 is the subject)."""
    if shutil.which("git") is None:
        raise unittest.SkipTest("no git on PATH: the check reads `git log`")
    up = git(root, "rev-parse", "--abbrev-ref", "@{upstream}")
    if up.returncode:  # not a checkout, a detached HEAD, a branch never pushed with -u
        why = (up.stderr.strip().splitlines() or ["?"])[-1]
        raise unittest.SkipTest(f"no upstream to compare with ({why}): only messages not pushed yet are read")
    log = git(root, "log", "-z", "--format=%h%n%B", "@{upstream}..HEAD")
    if log.returncode:
        return [f"git log @{{upstream}}..HEAD failed: {log.stderr.strip()[:200]}"]
    found = []
    for entry in filter(None, log.stdout.split("\0")):
        sha, _, message = entry.lstrip("\n").partition("\n")
        found += hits(f"commit {sha}", message)
    return found


class UnpushedMessages(unittest.TestCase):
    maxDiff = None

    def test_no_unpushed_commit_message_names_the_source_project_or_the_owner(self):
        self.assertEqual(unpushed(REPO), [], 'say "the source project" or "the owner"; reword before the push: '
                                             "`git commit --amend`, or `git rebase -i @{upstream}`")

    def test_only_messages_not_pushed_yet_are_read_with_the_same_words_and_exceptions(self):
        def must(root, *args):
            done = git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
                       *args)
            self.assertEqual(done.returncode, 0, done.stderr)

        def commit(root, subject, body=""):
            must(root, "commit", "-q", "--allow-empty", "-m", subject, *(["-m", body] if body else []))

        with tempfile.TemporaryDirectory() as tmp:
            up, seed, work = Path(tmp, "up.git"), Path(tmp, "seed"), Path(tmp, "work")
            must(tmp, "init", "-q", "--bare", str(up))
            must(tmp, "clone", "-q", str(up), str(seed))
            commit(seed, f"Board of {SOURCE.title()}", f"As {OWNER.title()} asked.")  # pushed: out of reach
            must(seed, "push", "-q", "origin", "HEAD")
            must(tmp, "init", "-q", str(Path(tmp, "solo")))
            commit(Path(tmp, "solo"), f"Board of {SOURCE.title()}")
            with self.assertRaisesRegex(unittest.SkipTest, "no upstream"):  # a branch with no remote
                unpushed(Path(tmp, "solo"))
            must(tmp, "clone", "-q", str(up), str(work))
            self.assertEqual(unpushed(work), [])  # nothing past the upstream
            for subject, body in (("Add the guard", ""),
                                  ("Fix a mishap", "Selenide and gallium arsenide; two mishaps."),
                                  ("Link the clone line", f"https://github.com/{HANDLE.title()}le/vibecode.md")):
                commit(work, subject, body)
            self.assertEqual(unpushed(work), [])
            commit(work, f"Port the {SOURCE} watch")
            commit(work, "Port the pacer", f"First line.\n\nAs {OWNER} asked.")
            commit(work, "Fix the path", f"It read /Users/{HANDLE.title()}/x.")
            got = unpushed(work)
            self.assertEqual([h.split(":")[1] for h in got], ["3", "5", "1"], got)  # newest first
            self.assertTrue(all(h.startswith("commit ") for h in got), got)
            must(work, "push", "-q")
            self.assertEqual(unpushed(work), [])  # pushed now: out of reach
            with self.assertRaisesRegex(unittest.SkipTest, "no upstream"):
                unpushed(Path(tmp))  # not a checkout
        with mock.patch("shutil.which", return_value=None), self.assertRaisesRegex(unittest.SkipTest, "no git"):
            unpushed(REPO)


if __name__ == "__main__":
    unittest.main()
