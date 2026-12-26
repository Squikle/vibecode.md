"""The `pre-commit` of `main_hook.mjs` on real git: no commit on any branch takes the lines of an open conflict, and a commit of
docs on `main` runs `kit docs check --staged`, where the kit has that part."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import guard_run

OPEN = "a\n<<<<<<< HEAD\nb\n=======\nc\n>>>>>>> lane\n"
# stands in for `kit`: writes down that it was asked, and ends as the file `says` wants it
KIT = """import pathlib, sys
top = pathlib.Path.cwd()
with open(top / ".git/asked", "a") as f: f.write(" ".join(sys.argv[1:]) + "\\n")
print("docs/a.md:3: a dead link"); sys.exit(int((top / ".git/says").read_text()))
"""


@unittest.skipIf(guard_run.NODE is None or shutil.which("git") is None, "no node or git")
class Commits(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root, self.lane = self.tmp / "r", self.tmp / "lane"
        self.root.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("commit", "-q", "--allow-empty", "-m", "a")
        self.git("worktree", "add", "-q", "-b", "lane", str(self.lane))
        own = self.root / ".git/hooks/pre-commit"
        own.parent.mkdir(exist_ok=True)
        own.write_text("#!/bin/sh\necho his >> \"$(git rev-parse --git-common-dir)/his\"\n", newline="\n")
        own.chmod(0o755)
        done = subprocess.run([guard_run.NODE, str(guard_run.GUARD / "main_hook.mjs"), "install", str(self.root)],
                              capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertIn("pre-commit (yours runs first: pre-commit.main-chained)", done.stdout, done.stderr)

    def git(self, *a, at=None, more=()):
        python = str(Path(sys.executable).parent)
        env = {**{k: v for k, v in os.environ.items() if k not in ("VIBECODE_MAIN", "GIT_DIR")}, "PATH": python + os.pathsep + os.environ["PATH"], **dict(more)}
        return subprocess.run(["git", "-C", str(at or self.root), "-c", "user.name=t", "-c", "user.email=t@t", *a], env=env,
                              capture_output=True, text=True, encoding="utf-8", timeout=60)

    def commits(self, at, files, *more):
        """(did the commit go in, what git and the hooks said). What was not taken is unstaged again."""
        for name, text in files.items():
            (at / name).parent.mkdir(parents=True, exist_ok=True)
            (at / name).write_text(text, encoding="utf-8", newline="\n")
            self.git("add", "-f", "--", name, at=at)
        done = self.git("commit", "-q", "-m", "x", *more, at=at)
        if done.returncode:
            self.git("reset", "-q", "--hard", at=at)
        return done.returncode == 0, done.stderr

    def test_no_commit_takes_an_open_conflict(self):
        for name, files, taken in (
                ("code", {"src/a b.js": OPEN}, False), ("a file nobody checks", {"x.lock": "b\n>>>>>>> lane\n"}, False),
                ("the first mark only", {"a.txt": "<<<<<<< HEAD\n"}, False), ("a heading", {"r.rst": "Install\n=======\n\ntext \n"}, True),
                ("marks that are its content", {".gitattributes": "case.txt conflict-marker-size=32\n", "case.txt": OPEN}, True),
                ("in the middle of a line", {"b.md": "`<<<<<<< HEAD` begins it, >>>>>>> ends it\n"}, True), ("no fault", {"c.js": "1\n"}, True)):
            for at in (self.root, self.lane):
                with self.subTest(name, at=at.name):
                    went, said = self.commits(at, files)
                    self.assertEqual(went, taken, said)
                    self.assertEqual("lines of an open conflict are staged:\n  " in said and "leftover conflict marker" in said, not taken)
        self.assertGreater((self.root / ".git/his").read_text().count("his"), 13)  # his own hook ran first, each time

    def test_a_push_takes_no_private_mail_along_where_the_project_asks(self):
        """`"mails": "noreply"` in the settings on `main`. Told by hash: the address itself would land in a log."""
        fine, mine = "7+x@users.noreply.github.com", "x@example.com"
        self.git("init", "-q", "--bare", "-b", "main", str(self.tmp / "o.git"))
        self.git("remote", "add", "origin", str(self.tmp / "o.git"))
        self.assertEqual(self.git("push", "-q", "origin", "main").returncode, 0)  # it holds what went out before

        def made(author, committer, tagger=None):
            """A branch or tag on the server's `main`: a commit by these two, and one more by a noreply address."""
            made.n += 1
            name, who = f"b{made.n}", lambda a, c: {"GIT_AUTHOR_EMAIL": a, "GIT_COMMITTER_EMAIL": c}
            self.git("switch", "-q", "-C", name, "origin/main", at=self.lane)
            for pair in ((author, committer), (fine, fine)):
                self.git("commit", "-q", "--allow-empty", "-m", name, at=self.lane, more=who(*pair))  # its own words: two alike in one second are one commit, and the server has it already
            bad = self.git("rev-parse", "--short", f"{name}~1").stdout.strip()
            if tagger:
                self.git("tag", "-a", "-m", "x", f"v{made.n}", name, more=who(tagger, tagger))
                name, bad = f"v{made.n}", f"v{made.n}"
            return name, bad
        made.n = 0
        url = str(self.tmp / "o.git")
        for setting, author, committer, tagger, to, more, goes in (
                (None, mine, mine, None, "origin", {}, True), ('{"mails": "any"}', mine, mine, None, "origin", {}, True),
                ('{"name": "x",\n "mails" : "noreply"}', fine, fine, None, "origin", {}, True), (None, mine, fine, None, "origin", {}, False),
                (None, fine, mine, None, "origin", {}, False), (None, mine, mine, None, url, {}, False), (None, fine, fine, None, url, {}, True),
                (None, fine, fine, mine, "origin", {}, False), (None, fine, fine, fine, "origin", {}, True),
                (None, mine, mine, None, "origin", {"VIBECODE_MAIN": "1"}, False),  # the kit's own push goes with it
                ('{"mails": "norepyl"}', mine, mine, None, "origin", {}, False)):  # a word nobody knows opens nothing
            if setting:
                self.commits(self.root, {".kit/kit.json": setting})
            name, bad = made(author, committer, tagger)
            with self.subTest(setting=setting, author=author, committer=committer, tagger=tagger, to=to == url, more=more):
                done = self.git("push", "-q", to, name, at=self.lane, more=more)
                self.assertEqual(done.returncode == 0, goes, done.stderr)
                self.assertEqual(self.git("ls-remote", "origin", name).stdout != "", goes)
                if not goes:
                    self.assertRegex(done.stderr, rf"mail that is no noreply address: {bad}\b.*nothing went out")
                    self.assertNotIn(mine, done.stderr)
        self.assertEqual(self.git("push", "-q", "origin", "--delete", "b1", at=self.lane).returncode, 0)
        (self.root / ".kit/kit.json").unlink()  # what `main` says still counts
        self.assertIn("no noreply address", self.git("push", "-q", "origin", made(mine, mine)[0], at=self.lane).stderr)

    def test_what_the_server_has_is_the_servers_word(self):
        """Its private commits of before stop nobody, also where others moved on; a new server under the old name has none of them."""
        fine, mine, old, new = "7+x@users.noreply.github.com", "x@example.com", str(self.tmp / "o.git"), str(self.tmp / "n.git")
        by = lambda mail, *a, at=self.root: self.git(*a, at=at, more={"GIT_AUTHOR_EMAIL": mail, "GIT_COMMITTER_EMAIL": mail})
        for bare in (old, new):
            self.git("init", "-q", "--bare", "-b", "main", bare)
        self.git("remote", "add", "origin", old)
        by(mine, "commit", "-q", "--allow-empty", "-m", "before the setting")
        self.assertEqual(self.git("push", "-q", "origin", "main").returncode, 0)
        self.git("clone", "-q", old, str(self.tmp / "other"))
        by(fine, "commit", "-q", "--allow-empty", "-m", "by another", at=self.tmp / "other")
        self.git("push", "-q", "origin", "main", at=self.tmp / "other")
        self.assertEqual(by(fine, "switch", "-q", "-c", "job", at=self.lane).returncode, 0)
        (self.root / ".kit").mkdir(exist_ok=True)
        (self.root / ".kit/kit.json").write_text('{"mails":\t"noreply"}')  # a tab, by hand
        self.git("reset", "-q", "--hard", "main", at=self.lane)
        by("x@noreply.codeberg.org", "commit", "-q", "--allow-empty", "-m", "x", at=self.lane)
        done = self.git("push", "-q", "origin", "job", at=self.lane)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.git("remote", "set-url", "origin", new)
        done = self.git("push", "-q", "origin", "job", at=self.lane)
        self.assertIn("no noreply address", done.stderr)
        self.assertEqual(self.git("ls-remote", new).stdout, "")
        alone = by(fine, "commit-tree", "-m", "a README", "main^{tree}", at=self.tmp / "other").stdout.strip()
        for main, at in (("main~1", self.root), (alone, self.tmp / "other")):  # `main` is there too, but not where the old server had it
            self.assertEqual(self.git("push", "-q", "-f", "--no-verify", new, f"{main}:refs/heads/main", at=at).returncode, 0)
            self.assertIn("no noreply address", self.git("push", "-q", "origin", "job", at=self.lane).stderr)

    def test_a_private_mail_that_hides(self):
        """In a tag under another tag, behind a letter of another encoding, behind the commit that `git replace` shows for it, in a name,
        in a signed tag that a merge took in, behind a source with spaces, one word of which is a clean branch."""
        fine, mine, bare = b"7+x@users.noreply.github.com", b"x@example.com", str(self.tmp / "o.git")
        self.git("init", "-q", "--bare", "-b", "main", bare)
        self.git("remote", "add", "origin", bare)
        self.git("push", "-q", "origin", "main")
        (self.root / ".kit").mkdir(exist_ok=True)
        (self.root / ".kit/kit.json").write_text('{"mails": "noreply"}')
        head, tree = self.git("rev-parse", "HEAD", "HEAD^{tree}").stdout.split()

        def made(kind, text):
            done = subprocess.run(["git", "-C", str(self.root), "hash-object", "-t", kind, "-w", "--stdin", "--literally"], input=text, capture_output=True, timeout=60)
            return done.stdout.decode().strip()
        when = b"> 1700000000 +0000\n"
        tag = lambda on, kind, mail, name=b"Jos\xe9": made("tag", f"object {on}\ntype {kind}\ntag p@1.2\ntagger ".encode() + name + b" <" + mail + when + b"\nx\n")
        commit = lambda on, mail, name=b"t", more=b"", said=b"x": made("commit", f"tree {tree}\nparent {on}\nauthor ".encode() + name + b" <" + mail + when + b"committer t <" + fine + when + more + b"\n" + said + b"\n")
        merged = lambda mail: f"mergetag object {head}\n type commit\n tag v1\n tagger t <".encode() + mail + when + b" \n x\n"
        clean, private = commit(head, fine), commit(head, mine)
        self.git("replace", private, clean)
        for name, sha, goes in (("clean", tag(tag(clean, "commit", fine), "tag", fine), True), ("latin", tag(clean, "commit", mine), False),
                                ("inner", tag(tag(clean, "commit", mine), "tag", fine), False), ("replaced", private, False),
                                ("beside", commit(commit(clean, mine), b"jos\xe9@users.noreply.github.com"), False),
                                ("name", commit(clean, fine, mine), False), ("tagger", tag(clean, "commit", fine, mine), False),
                                ("merged", commit(clean, fine, more=merged(mine)), False), ("merged-fine", commit(clean, fine, more=merged(fine)), True),
                                ("spaces", commit(clean, mine, said=b"the main fix") + "^{/the main fix}", False),
                                ("spaces-fine", commit(clean, fine, said=b"some fix") + "^{/some fix}", True),
                                ("break", commit(clean, mine) + f"^{{/x| {head} b c\nz ^{commit(clean, mine)} b c\n}}", False),  # its middle line took the commit out of what is read
                                ("break-fine", commit(clean, fine) + "^{/x|\nz}", True),
                                ("message", commit(clean, fine, b"t @home", said=b"author " + mine), True)):
            with self.subTest(name):
                done = self.git("push", "-q", "origin", f"{sha}:refs/tags/{name}")
                self.assertEqual(done.returncode == 0, goes, done.stderr)
                self.assertEqual("no noreply address" in done.stderr, not goes)

    def test_his_own_hook_gets_its_input_as_git_gave_it(self):
        """With nothing new to push git gives none: a line with nothing on it breaks a hook that reads four words from each."""
        bare, kit, hooks = str(self.tmp / "o.git"), guard_run.GUARD / "main_hook.mjs", self.root / ".git/hooks"
        self.git("init", "-q", "--bare", "-b", "main", bare)
        self.git("remote", "add", "origin", bare)
        subprocess.run([guard_run.NODE, str(kit), "remove", str(self.root)], capture_output=True, timeout=60)
        (hooks / "pre-push").write_text(f"#!/bin/sh\ncat > '{(self.tmp / 'got').as_posix()}'\n", newline="\n")
        (hooks / "pre-push").chmod(0o755)
        subprocess.run([guard_run.NODE, str(kit), "install", str(self.root)], capture_output=True, timeout=60)
        head = self.git("rev-parse", "main").stdout.strip()
        for want in (f"refs/heads/main {head} refs/heads/main {'0' * 40}\n", ""):
            self.assertEqual(self.git("push", "-q", "origin", "main").returncode, 0)
            self.assertEqual((self.tmp / "got").read_text(), want)

    def test_the_older_kits_hook_stays_and_runs_too(self):
        """It carries the same mark, and calls `pre-push.main-chained` itself: there it would call itself without end."""
        hooks, bare, log = self.root / ".git/hooks", str(self.tmp / "o.git"), self.tmp / "log"
        kit = lambda verb: subprocess.run([guard_run.NODE, "--input-type=module", "-e", "const m = await import(process.argv[1]); console.log(m[process.argv[2]](process.argv[3], ['pre-push']))",
                                           (guard_run.GUARD / "main_hook.mjs").as_uri(), verb, str(self.root)], capture_output=True, text=True, encoding="utf-8", timeout=60).stdout
        subprocess.run([guard_run.NODE, str(guard_run.GUARD / "main_hook.mjs"), "remove", str(self.root)], capture_output=True, timeout=60)
        older = f"""#!/bin/sh
# vibecode-main-guard: a remote's `main` takes only the local `main` (tools/work/main_hook.mjs; `node tools/work/main_hook.mjs remove` takes it out)
c="${{0%/*}}/pre-push.main-chained" in= got=
if [ -x "$c" ]; then in=$(cat); got=1; printf '%s\\n' "$in" | "$c" "$@" || exit $?; fi
echo older >> '{log.as_posix()}'
[ -n "$got" ] || in=$(cat)
case "$in" in *" refs/heads/closed "*) echo "the older one says no" >&2; exit 1 ;; esac
"""
        his = f"#!/bin/sh\necho his >> '{log.as_posix()}'\n"
        self.git("init", "-q", "--bare", "-b", "main", bare), self.git("remote", "add", "origin", bare)
        self.assertEqual(self.git("push", "-q", "origin", "main").returncode, 0)
        (self.root / ".kit").mkdir(exist_ok=True)
        (self.root / ".kit/kit.json").write_text('{"mails": "noreply"}')
        for chained in (None, his):
            for name, text in (("pre-push", older), ("pre-push.main-chained", chained)):
                (hooks / name).unlink(missing_ok=True)
                if text:
                    (hooks / name).write_text(text, encoding="utf-8", newline="\n"), (hooks / name).chmod(0o755)
            stood = lambda: {at.name: at.read_bytes() for at in hooks.glob("pre-push*") if at.suffix != ".sample"}
            before = stood()
            with self.subTest(his=bool(chained)):
                for again in range(2):  # the older kit's own guard may write its text over this one at its start
                    self.assertIn("installed: pre-push (the older kit's stays and runs too: pre-push.older-kit)", kit("install"))
                    self.assertEqual((kit("install").strip(), {**stood(), "pre-push": b""}), ("current", {**before, "pre-push": b"", "pre-push.older-kit": older.encode()}))
                    if not again:
                        (hooks / "pre-push").write_text(older, encoding="utf-8", newline="\n")
                self.git("switch", "-q", "-C", "fine", "origin/main", at=self.lane)
                for to, words, ran in (("open", None, True), ("closed", "the older one says no", True), ("private", "no noreply address", True)):
                    if to == "private":
                        self.git("commit", "-q", "--allow-empty", "-m", "x", at=self.lane)  # by t@t
                    log.unlink(missing_ok=True)
                    done = self.git("push", "-q", "origin", f"HEAD:refs/heads/{to}{int(bool(chained))}" if to != "closed" else "HEAD:refs/heads/closed", at=self.lane)
                    self.assertEqual((done.returncode == 0, words is None or words in done.stderr), (words is None, True), done.stderr)
                    self.assertEqual(log.read_text().split(), ["his"] * bool(chained) + ["older"])
                kit("remove")
                self.assertEqual(stood(), before)
                kit("remove")  # that one is not this kit's to take out
                self.assertEqual(stood(), before)
            for its in (True, False):  # its own `remove` takes out both of its hooks, and this kit's with them: then the copy goes too
                with self.subTest("this kit's hook is gone", his=bool(chained), the_older_kit_is_there=its):
                    (hooks / "pre-push").write_text(older, encoding="utf-8", newline="\n"), kit("install"), (hooks / "pre-push").unlink()
                    if chained:
                        (hooks / "pre-push.main-chained").replace(hooks / "pre-push")
                    if its:
                        (hooks / "reference-transaction").write_text("#!/bin/sh\n# vibecode-main-guard (tools/work/main_hook.mjs)\n", encoding="utf-8")
                    self.assertIn("installed: pre-push", kit("install"))
                    (hooks / "reference-transaction").unlink(missing_ok=True)
                    self.assertEqual(sorted(stood()), ["pre-push"] + ["pre-push.main-chained"] * bool(chained) + ["pre-push.older-kit"] * its)

    def test_the_project_beside_a_hidden_kit_has_the_mail_wall_too(self):
        """The kit and its settings lie in `.vibecode`, a repository of its own; what goes out is the project's. No other rule of
        the kit comes along: its own `main` takes what its people push."""
        kit, bare, hook = self.root / ".vibecode", str(self.tmp / "o.git"), self.root / ".git/hooks/pre-push"
        self.git("init", "-q", "--bare", "-b", "main", bare)
        self.git("remote", "add", "origin", bare)
        self.git("init", "-q", "-b", "main", str(kit))
        remove = [guard_run.NODE, str(guard_run.GUARD / "main_hook.mjs"), "remove", str(self.root)]
        subprocess.run(remove, capture_output=True, timeout=60)
        hook.write_text("#!/bin/sh\necho his >&2\n", newline="\n")
        hook.chmod(0o755)
        his = hook.read_bytes()
        call = f"import {{ start }} from {(guard_run.GUARD / 'git_guard.mjs').as_uri()!r}; console.log(start({str(kit)!r}))"
        n = 0
        for said, committed, goes in (("{}", True, True), ('{"mails": "noreply"}', False, False), ('{"mails": "noreply"}', True, False),
                                      ('{"mails": "any"}', True, True)):
            with self.subTest(said=said, committed=committed):
                (kit / ".kit").mkdir(exist_ok=True)
                (kit / ".kit/kit.json").write_text(said)
                if committed:
                    self.git("add", "-A", at=kit)
                    self.git("commit", "-q", "-m", "x", at=kit)
                done = subprocess.run([guard_run.NODE, "--input-type=module", "-e", call], capture_output=True, text=True, encoding="utf-8", timeout=60)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(hook.read_bytes() == his, said == "{}", done.stdout)  # nothing there before the project asks
                self.assertFalse((hook.parent / "reference-transaction").exists())
                n += 1
                self.git("switch", "-q", "-C", f"b{n}", "main", at=self.lane)
                self.git("commit", "-q", "--allow-empty", "-m", f"x{n}", at=self.lane)  # by t@t
                push = self.git("push", "origin", f"b{n}", f"b{n}:main", "-f", at=self.lane)
                self.assertEqual(push.returncode == 0, goes, push.stderr)
                self.assertIn("his", push.stderr)
                self.assertEqual("no noreply address" in push.stderr, not goes)
        kit.rename(self.tmp / "gone")  # deleted by hand, its hook left behind: it stops nothing
        self.git("commit", "-q", "--allow-empty", "-m", "last", at=self.lane)
        push = self.git("push", "origin", "HEAD:main", at=self.lane)
        self.assertEqual(push.returncode, 0, push.stderr)
        subprocess.run(remove, capture_output=True, timeout=60)
        self.assertEqual(hook.read_bytes(), his)

    def test_a_merge_that_was_not_solved_is_not_committed(self):
        self.commits(self.root, {"a.txt": "one\n"})
        self.commits(self.lane, {"a.txt": "two\n"})
        self.assertNotEqual(self.git("merge", "-q", "main", at=self.lane).returncode, 0)
        self.git("add", "a.txt", at=self.lane)
        self.assertIn("a.txt:1: leftover conflict marker", self.git("commit", "-q", "-m", "x", at=self.lane).stderr)
        (self.lane / "a.txt").write_text("both\n")
        self.git("add", "a.txt", at=self.lane)
        self.assertEqual(self.git("commit", "-q", "-m", "x", at=self.lane).returncode, 0)

    def test_docs_on_main_are_checked_where_the_kit_can(self):
        asked, says = self.root / ".git/asked", self.root / ".git/says"
        self.commits(self.root, {"docs/first.md": "a\n"})
        self.assertFalse(asked.exists())
        for at in (self.root, self.lane):
            self.commits(at, {"tools/kit/kit.py": KIT, "tools/kit/docs/cli.py": ""})
        for name, at, file, code, taken, asks, word in (
                ("good", self.root, "docs/a.md", 0, True, 1, ""), ("red", self.root, "docs/b.md", 1, False, 1, "dead link"),
                ("a readme", self.root, "src/README.md", 1, False, 1, "`kit docs check --staged` is red"),
                ("code after it", self.root, "src/a.py", 1, True, 0, ""), ("in a lane", self.lane, "docs/b.md", 1, True, 0, ""),
                ("it cannot run", self.root, "docs/c.md", 2, True, 1, "could not be checked (exit 2)")):
            with self.subTest(name):
                asked.unlink(missing_ok=True)
                says.write_text(str(code))
                went, said = self.commits(at, {file: f"{name}\n"})
                self.assertEqual((went, asked.read_text() if asked.exists() else ""), (taken, "docs check --staged\n" * asks), said)
                self.assertIn(word, said)


if __name__ == "__main__":
    unittest.main()
