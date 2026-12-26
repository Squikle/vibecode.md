"""A commit message goes public with its push: one of the kit's named the source project in `v3.0.0-beta.2`. So no
message not pushed yet (`git log @{upstream}..HEAD`, subject and body, merges too) names the source project or the
owner, by the same words and exceptions as `test_no_source_names.py` (its `hits`). Skipped, with why, where there is
no git, no checkout or no upstream; a checkout with no branch, as a gate makes one, reads what `origin/main` lacks: any other
branch of `origin` may be deleted there and still stand in the clone. Pushed messages stay as they are (the owner's call): the whole history is never
read, so a pushed name cannot keep this red. A hit: reword it before the push, `git commit --amend` for the last
commit, `git rebase -i @{upstream}` for an older one. The author's and the committer's e-mail of the same commits, merges
too, is a GitHub no-reply address (`NOREPLY`), named by its field, never printed (`AMEND`: how to fix one).
(run: python3 -X utf8 -m unittest discover -s scripts/tests)"""
import os
import re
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

# the one e-mail a commit not pushed yet may hold, at the address's end: GitHub's no-reply host, or its own sender
NOREPLY = re.compile(r"(@users\.noreply\.github\.com|^noreply@github\.com)$", re.I)
AMEND = ("set a GitHub no-reply e-mail (`git config user.email <id>+<user>@users.noreply.github.com`), then "
         "`git commit --amend --reset-author --no-edit` for the last commit, or `git rebase -i @{upstream}` with "
         "`--exec 'git commit --amend --reset-author --no-edit'` for older ones")
NO_REPLY = "1+t@users.noreply.github.com"
# (author, committer, the fields read as a mailbox); every address made up
MAILS = [
    (NO_REPLY, NO_REPLY, []),
    ("2+T@Users.NoReply.GitHub.com", "noreply@github.com", []),
    ("someone@example.com", NO_REPLY, ["author"]),
    (NO_REPLY, "someone@example.com", ["committer"]),
    ("someone@example.com", "someone@example.com", ["author", "committer"]),
    ("noreply.me@example.com", NO_REPLY, ["author"]),  # the word, not the host
    ("t@example.invalid", "x@localhost", ["author", "committer"]),  # placeholders: a test's commit that got out
    ("1+t@users.noreply.github.com.example.com", "x.noreply@github.com", ["author", "committer"]),  # at the end only
]


def git(root, *args) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8",
                          errors="replace")


def readable(root: Path) -> list[str]:
    """`git log`'s range of the commits not pushed yet. Skips, with why, where there is no git, no checkout, or neither an
    upstream nor `origin/main`."""
    if shutil.which("git") is None:
        raise unittest.SkipTest("no git on PATH: the check reads `git log`")
    up = git(root, "rev-parse", "--abbrev-ref", "@{upstream}")
    if not up.returncode:
        return ["@{upstream}..HEAD"]
    if git(root, "rev-parse", "--verify", "--quiet", main := "refs/remotes/origin/main").returncode:
        why = (up.stderr.strip().splitlines() or ["?"])[-1]
        raise unittest.SkipTest(f"no upstream to compare with ({why}): only commits not pushed yet are read")
    return [f"{main}..HEAD"]  # a detached HEAD, a branch never pushed with -u


def unpushed(root: Path) -> list[str]:
    """Each hit in a message not pushed yet, as `commit <sha>:<line>: <text>` (line 1 is the subject)."""
    log = git(root, "log", "-z", "--format=%h%n%B", *readable(root))
    if log.returncode:
        return [f"git log of the commits not pushed yet failed: {log.stderr.strip()[:200]}"]
    found = []
    for entry in filter(None, log.stdout.split("\0")):
        sha, _, message = entry.lstrip("\n").partition("\n")
        found += hits(f"commit {sha}", message)
    return found


def mailboxes(root: Path) -> list[str]:
    """Each author or committer e-mail not pushed yet that is no GitHub no-reply address (`NOREPLY`), as
    `commit <sha>: the <field>`; the address itself is never printed."""
    log = git(root, "log", "--format=%h%x00%ae%x00%ce", *readable(root))
    if log.returncode:
        return [f"git log of the commits not pushed yet failed: {log.stderr.strip()[:200]}"]
    return [f"commit {sha}: the {field}" for sha, *mails in (row.split("\0") for row in log.stdout.splitlines())
            for field, mail in zip(("author", "committer"), mails) if not NOREPLY.search(mail)]


class UnpushedMessages(unittest.TestCase):
    maxDiff = None

    def test_no_unpushed_commit_message_names_the_source_project_or_the_owner(self):
        self.assertEqual(unpushed(REPO), [], 'say "the source project" or "the owner"; reword before the push: '
                                             "`git commit --amend`, or `git rebase -i @{upstream}`")

    def test_no_unpushed_commit_holds_a_mailbox(self):
        self.assertEqual(mailboxes(REPO), [], AMEND)

    def test_only_github_no_reply_e_mails_pass_and_only_in_commits_not_pushed_yet(self):
        def must(root, *args, author=NO_REPLY, committer=NO_REPLY):
            env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_COMMITTER_NAME": "t", "GIT_AUTHOR_EMAIL": author,
                   "GIT_COMMITTER_EMAIL": committer}
            done = subprocess.run(["git", "-C", str(root), "-c", "commit.gpgsign=false", *args], capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", env=env)
            self.assertEqual(done.returncode, 0, done.stderr)

        with tempfile.TemporaryDirectory() as tmp:
            up, work = Path(tmp, "up.git"), Path(tmp, "work")
            must(tmp, "init", "-q", "--bare", str(up))
            must(tmp, "clone", "-q", str(up), str(work))
            with self.assertRaisesRegex(unittest.SkipTest, "no upstream"):  # nothing pushed yet
                mailboxes(work)
            must(work, "commit", "-q", "--allow-empty", "-m", "Seed", author="someone@example.com")
            must(work, "push", "-q", "-u", "origin", "HEAD")
            self.assertEqual(mailboxes(work), [])  # pushed: out of reach
            for author, committer, fields in MAILS:
                with self.subTest(author=author, committer=committer):
                    must(work, "commit", "-q", "--allow-empty", "-m", "Add the guard", author=author,
                         committer=committer)
                    sha = git(work, "rev-parse", "--short", "HEAD").stdout.strip()
                    got = mailboxes(work)
                    must(work, "push", "-q")  # before the asserts: a red row stays out of the next row's range
                    self.assertEqual(mailboxes(work), [])
                    self.assertEqual(got, [f"commit {sha}: the {field}" for field in fields])
                    self.assertFalse([line for line in got if "@" in line], "the address is never printed")
            must(work, "checkout", "-q", "-b", "side")  # a merge commit is read like any other
            must(work, "commit", "-q", "--allow-empty", "-m", "Add a side step")
            must(work, "checkout", "-q", "-")
            must(work, "merge", "-q", "--no-ff", "-m", "Merge the side step", "side", author="someone@example.com",
                 committer="someone@example.com")
            sha = git(work, "rev-parse", "--short", "HEAD").stdout.strip()
            self.assertEqual(mailboxes(work), [f"commit {sha}: the author", f"commit {sha}: the committer"])
        with mock.patch("shutil.which", return_value=None), self.assertRaisesRegex(unittest.SkipTest, "no git"):
            mailboxes(REPO)

    def test_only_messages_not_pushed_yet_are_read_with_the_same_words_and_exceptions(self):
        def must(root, *args):
            done = git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
                       *args)
            self.assertEqual(done.returncode, 0, done.stderr)

        def commit(root, subject, body=""):
            must(root, "commit", "-q", "--allow-empty", "-m", subject, *(["-m", body] if body else []))

        with tempfile.TemporaryDirectory() as tmp:
            up, seed, work = Path(tmp, "up.git"), Path(tmp, "seed"), Path(tmp, "work")
            must(tmp, "init", "-q", "--bare", "-b", "main", str(up))
            must(tmp, "clone", "-q", str(up), str(seed))
            must(seed, "checkout", "-q", "-B", "main")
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
            must(work, "checkout", "-q", "--detach")  # a gate's checkout of the commit: no branch, so no upstream
            self.assertEqual(unpushed(work), got)
            must(work, "push", "-q", "origin", "HEAD:refs/heads/gone")
            must(up, "branch", "-q", "-D", "gone")  # deleted on the server; the clone still has `origin/gone`
            self.assertEqual(unpushed(work), got)
            must(work, "checkout", "-q", "-")
            must(work, "push", "-q")
            self.assertEqual(unpushed(work), [])  # pushed now: out of reach
            with self.assertRaisesRegex(unittest.SkipTest, "no upstream"):
                unpushed(Path(tmp))  # not a checkout
        with mock.patch("shutil.which", return_value=None), self.assertRaisesRegex(unittest.SkipTest, "no git"):
            unpushed(REPO)

    def test_the_commit_msg_hook_refuses_a_message_the_scan_finds_at_commit_time_and_passes_a_clean_one(self):
        """`scripts/commit_names.py install`: the same `hits` at commit time, not first at the merge's suites."""
        if shutil.which("git") is None:
            self.skipTest("no git on PATH")
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}   # a hook's GIT_DIR: the clone
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")   # no hooksPath of the user's

        def run(*args, cwd=None) -> subprocess.CompletedProcess:
            return subprocess.run(list(args), cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", env=env)

        def commit(root, *args) -> subprocess.CompletedProcess:
            return run("git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c",
                       "commit.gpgsign=false", "commit", "-q", "--allow-empty", *args)

        with tempfile.TemporaryDirectory() as tmp:
            work, scripts = Path(tmp, "work"), REPO / "skills" / "vibecode" / "scripts"
            self.assertEqual(run("git", "init", "-q", str(work)).returncode, 0)
            for rel in ("commit_names.py", "tests/test_no_source_names.py", "tests/test_portable.py"):
                (work / "skills/vibecode/scripts" / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(scripts / rel, work / "skills/vibecode/scripts" / rel)
            def install(*args) -> None:
                done = run(sys.executable, "-I", str(work / "skills/vibecode/scripts/commit_names.py"), "install", *args,
                           cwd=work)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

            install()
            for args, refused in ((["-m", f"Port the {SOURCE} watch"], True),
                                  (["-m", "Port the pacer", "-m", f"As {OWNER} asked."], True),
                                  (["-m", f"#{SOURCE} first"], True),   # `-m` keeps a `#` line
                                  (["-m", "Add the guard", "-m", "Selenide and gallium arsenide; two mishaps."], False)):
                with self.subTest(message=args):
                    done = commit(work, *args)
                    self.assertEqual(done.returncode != 0, refused, done.stderr)
                    self.assertEqual("kit-commit-names" in done.stderr, refused, done.stderr)
            log = run("git", "-C", str(work), "log", "--format=%s").stdout.split()
            self.assertEqual(log, ["Add", "the", "guard"])   # the refused three never became commits
            install("--python", str(Path(tmp, "gone", "python")))
            done = commit(work, "-m", "Add the next guard")   # no python: refused, and the line says how to fix it
            self.assertEqual([done.returncode != 0, "kit-commit-names: no python at" in done.stderr], [True, True],
                             done.stderr)


if __name__ == "__main__":
    unittest.main()
