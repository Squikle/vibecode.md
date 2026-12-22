"""`kit view` over a scratch project with the fake engine: from files to files."""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parents[2])]
import common  # noqa: E402
from view import cli, files  # noqa: E402


def ago(**time):
    return (datetime.now() - timedelta(**time)).isoformat(timespec="seconds")


def session(sid, role="builder", batch=None, title="A chat", last=None, **more):
    last = last or ago(minutes=1)
    return {"id": sid, "role": role, "batch": batch, "title": title, "parent": None, "ours": sid.startswith("ses_kit"), "busy": False, "waits": False,
            "idle_since": last, "last": last, "failed": None, "updated": last, "closed": False, **more}


def said(text, who="agent"):
    return {"id": "m", "at": ago(minutes=2), "who": who, "text": text, "tools": [], "aborted": False, "failed": None}


class View(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        self.addCleanup(common._on_main.cache_clear)
        self.top = Path(temp.name).resolve() / "garden shop"
        self.top.mkdir()
        os.chdir(self.top)
        self.git("init", "-q", "-b", "main")
        self.put(".kit/kit.json", {"engine": "fake"})
        self.live = self.top / ".work/vault/live"

    def git(self, *args, at=None):
        return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args], cwd=at or self.top, check=True, capture_output=True,
                              text=True).stdout.strip()

    def commit(self):
        self.git("commit", "-q", "--allow-empty", "-m", "x")
        return self.git("rev-parse", "HEAD")

    def put(self, path, what):
        path = self.top / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(what if isinstance(what, str) else json.dumps(what), encoding="utf-8")

    def world(self, *sessions, messages=None, **more):
        self.put(".work/kit/fake.json", {"sessions": list(sessions), "messages": messages or {}, **more})

    def batch(self, bid, title, **more):
        self.put(f".work/{bid}/batch.json", {"id": bid, "kind": "build", "plan": None, "title": title, "branch": bid, "base": None, "tree": "C:/none", "touch": [f"{bid}/"], "at": ago(hours=1), **more})

    def view(self, out=False):
        """How many notes were written; `out`: what was printed."""
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            self.assertEqual(cli.main(["view"]), 0)
        return said.getvalue() if out else int(re.match(r"VIEW written (\d+) notes\n", said.getvalue())[1])

    def page(self):
        return (self.live / "Now.md").read_text(encoding="utf-8")

    def notes(self):
        return {p.relative_to(self.live / "sessions").with_suffix("").as_posix(): p.read_text(encoding="utf-8") for p in (self.live / "sessions").rglob("*.md")}

    def test_a_new_project_gets_a_page_that_says_what_to_do_first(self):
        for what, setting, fake in (("no commit, no session", "fake", {}), ("the coding tool is off", "fake", {"away": True}), ("no such engine", "nope", {})):
            with self.subTest(what):
                self.put(".kit/kit.json", {"engine": setting})
                self.world(**fake)
                self.assertEqual(self.view(), 0)
                self.assertIn("## Start here", self.page())
                self.assertIn("garden shop", self.page())
                self.assertEqual("## Stuck" in self.page(), what != "no commit, no session")
        self.assertNotIn(".work/vault/live", self.git("status", "--porcelain", "-uall"))     # nobody had to ignore `.work/` first
        self.batch("herbs", "A herb page")
        self.view()
        self.assertNotIn("Start here", self.page())

    def test_notes_once_and_only_what_is_new(self):
        self.commit()
        self.batch("herbs", "A herb page"), self.batch("shed", "Paint the shed", tree=None)
        self.put(".work/herbs/brief.md", "# Herbs\n\nShow our herbs.\n")
        self.put(".work/kit/asks.json", [{"n": 1, "batch": "herbs", "by": "ses_kit1", "ask": "By name?", "pick": "yes", "at": ago(hours=1), "answer": None, "done": False}])
        chat = session("ses_1", "coordinator", title="What we build")
        build = session("ses_kit1", batch="herbs")
        self.world(build, chat, session("ses_2", "builder", title="Not a talk"),
                   messages={"ses_kit1": [said("Planted."), said("Batch herbs is red", "code")], "ses_1": [said("Herbs, please.", "owner")]},
                   spend={"ses_kit1": {"model": "x", "in": 5, "cached": 6, "out": 7, "steps": 8}})
        self.assertEqual((self.view(), self.view()), (3, 0))
        notes = self.notes()
        self.assertEqual(set(notes), {"A herb page", "Paint the shed", "What we build"})
        for fact in ("Show our herbs.", "By name?", "Planted.", "8 requests"):
            self.assertIn(fact, notes["A herb page"])
        self.assertNotIn("is red", notes["A herb page"])
        self.assertIn("Herbs, please.", notes["What we build"])
        for fact in ("A herb page", "Paint the shed", "Question 1"):
            self.assertIn(fact, self.page())
        self.world(build, chat, away=True)
        self.put(".work/herbs/closed.json", {"id": "herbs", "as": "dropped", "why": "no garden", "left": None, "at": ago(minutes=1)})
        self.view()                                             # the engine is off: only where a job stands is told anew
        self.assertEqual({name: text.split("\n")[1:-2] for name, text in self.notes().items()}, {name: text.split("\n")[1:-2] for name, text in notes.items()})
        self.assertIn("no garden", self.notes()["A herb page"].split("\n")[0])
        self.assertNotIn("sign of life", self.notes()["Paint the shed"])

    def test_a_damaged_record_is_named_and_the_page_stands(self):
        self.commit()
        damage = [(".work/herbs/batch.json", "{"), (".work/herbs/batch.json", {"id": "herbs"}), (".work/herbs/closed.json", "{"), (".work/kit/asks.json", "{"),
                  (".work/kit/main-gate.json", {"head": "x"}), (".work/herbs/review-1.json", "[]"), (".work/kit/state.json", "{")]
        for path, bad in damage:
            with self.subTest(path, bad=bad):
                self.batch("herbs", "A herb page"), self.batch("shed", "Paint the shed")
                tip = self.git("rev-parse", "HEAD")
                self.git("branch", "-f", "herbs", tip)
                self.put(".work/herbs/ready.json", {"id": "herbs", "base": tip, "head": tip, "round": 1, "needs_yes": [], "at": ago(minutes=1)})
                self.put(path, bad)
                self.view()
                self.assertIn(Path(path).name, self.page().split("## Stuck")[1])
                self.assertNotIn("Nothing waits", self.page())
                self.assertIn("**Paint the shed**", self.page())
                self.assertIn("Paint the shed", self.notes())
                (self.top / path).unlink()

    def test_the_chat_before_goes_a_day_after_its_last_message(self):
        def talk(sid, title, **age):
            return session(sid, "coordinator", title=title, last=ago(**age))
        steps = [([talk("ses_1", "First", hours=2)], {"First"}), ([], {"First"}),       # a quiet day moves nothing
                 ([talk("ses_1", "First", hours=2), talk("ses_2", "Second", hours=1)], {"First", "Second"}),
                 ([talk("ses_1", "First", hours=23), talk("ses_2", "Second", hours=1), talk("ses_3", "Closed", minutes=1) | {"closed": True}], {"First", "Second"}),
                 ([talk("ses_2", "Second", hours=1)], {"old/First", "Second"})]
        self.batch("herbs", "A herb page", at=ago(hours=1))
        for step, (sessions, names) in enumerate(steps):
            with self.subTest(step):
                self.world(*sessions, messages={"ses_1": [said("one")], "ses_2": [said("two")]})
                self.view()
                self.assertEqual(set(self.notes()) - {"A herb page"}, names)
                self.assertTrue(all("one" in text for name, text in self.notes().items() if "First" in name))

    def test_what_is_tested_together_can_ship(self):
        shipped = self.commit()
        merged = self.commit()
        self.batch("herbs", "A herb page")
        self.put(".work/herbs/merged.json", {"id": "herbs", "head": merged, "merge": merged, "by": "kit", "unreviewed": None, "after_error": None, "at": ago(minutes=5)})
        self.put(".work/kit/main-gate.json", {"id": "main", "head": merged, "base": shipped, "at": ago(minutes=3), "exit": 0, "line": "", "shipped": None, "ship_error": None,
                                              "done": [{"head": merged, "base": shipped, "verdict": "GREEN", "at": ago(minutes=2)}]})
        self.view()
        self.assertNotIn("**Ship", self.page())
        self.assertIn("no remote", self.page())
        self.git("update-ref", "refs/remotes/origin/main", shipped)
        self.view()
        self.assertIn("**Ship 1", self.page())
        self.assertNotIn("no remote", self.page())

    def test_another_vault(self):
        away, repo = self.top.with_name("notes"), self.top.with_name("notes in git")
        repo.mkdir()
        self.git("init", "-q", at=repo)
        for vault in (away, repo):
            with self.subTest(vault.name):
                self.put(".work/kit/owner.json", {"set": {"vault": {"value": str(vault)}}})
                self.view()
                self.assertTrue((vault / "live/Now.md").is_file())
        self.assertEqual(self.git("status", "--porcelain", "-uall", at=repo), "")
        self.assertFalse((away / "live/.gitignore").exists())
        (self.top / "file").write_text("x")
        self.put(".work/kit/owner.json", {"set": {"vault": {"value": str(self.top / "file")}}})
        with self.assertRaises(common.Refused) as e:
            self.view()
        self.assertIn("kit owner set vault", e.exception.fix)

    def repo(self, name, rules=None, git=True):
        """A vault of the owner's, `rules` in its first `.gitignore`."""
        vault = self.top.with_name(name)
        self.live = vault / "live"
        (self.live / "sessions").mkdir(parents=True)
        if git:
            self.git("init", "-q", at=vault)
        if rules:
            self.put(vault / ".gitignore", rules)
        self.put(".work/kit/owner.json", {"set": {"vault": {"value": str(vault)}}})
        return vault

    def seen(self, vault):
        """The files the next `git add -A` would take, and those it has."""
        return {line[3:].strip('"') for line in self.git("-c", "core.quotepath=off", "status", "--porcelain", "-uall", at=vault).splitlines()} | {
            line for line in self.git("ls-files", at=vault).splitlines()}

    def kept(self):
        return [p.read_bytes() for p in sorted((self.top / ".work/kit/kept").glob("*"))]

    def test_what_the_owner_wrote_is_never_lost(self):
        self.repo("notes", git=False)
        now, note = self.live / "Now.md", self.live / "sessions/A herb page.md"
        self.batch("herbs", "A herb page")
        for n, text in enumerate((b"# My own plan\r\ncall mum", b"", b"\xff\xfe no text", lambda b: b + b"MY NOTE", lambda b: b"MY NOTE\n" + b,
                                  lambda b: b.replace(b"builder", b"MY NOTE"), lambda b: b.replace(b"\n", b"\r\n") + b"MY NOTE\r\n")):
            for path in (now, note) if n > 2 else (now,):
                text_there = text(path.read_bytes()) if n > 2 else text
                path.write_bytes(text_there)
                told = re.findall(r"KEPT .*: (.*\.md)", self.view(out=True))
                self.assertEqual([Path(p).read_bytes() for p in told], [text_there])
                self.assertIn(f"`{told[0]}`", self.page().split("## ")[0])
                self.assertNotIn(b"MY NOTE", now.read_bytes() + note.read_bytes())
                self.assertIn("**A herb page**", self.page())
        self.assertEqual(len(self.kept()), 11)
        self.assertNotIn("KEPT", self.view(out=True))              # nothing new of the owner's
        self.assertEqual({p.name for p in self.live.rglob("*")}, {"Now.md", "sessions", note.name})
        self.assertIn(told[0], self.page())                         # said until they took the texts away
        for path in (self.top / ".work/kit/kept").iterdir():
            path.unlink()
        self.view()
        self.assertNotIn("is kept in", self.page())

    def test_the_page_of_the_kit_before_this_one_is_taken_over_without_a_word(self):
        head, now = '---\ntags:\n  - "shop/now"\n---\n# Now\n', self.live / "Now.md"
        table = (head + "_state of 2026-12-15 02:44 \u00b7 built 2026-12-22 00:15 from the coordinator's checkpoint \u00b7 1 job_\n\n"
                 "| State | Job | Batch | Now | Since | Seen | Next |\n|---|---|---|---|---|---|---|\n| gate | A \\| b | herbs | x | 1 | 2 | |\n")
        stub = head + "\nThe coordinator's jobs show here once `tools/vault/vault_now.py` has run (`tools/vault/README.md`).\n"
        for old in (table, table + "\n- couldn't read row 7\n", stub):
            for his in ("", "call mum\n", "| call mum | | | | | | |\n"):
                with self.subTest(old[60:90], his=his):
                    now.parent.mkdir(parents=True, exist_ok=True)
                    now.write_bytes((old + his).encode())
                    self.assertEqual("KEPT" in self.view(out=True), bool(his))
                    self.assertEqual("is kept in" in self.page(), bool(his))
                    for path in (self.top / ".work/kit/kept").glob("*"):
                        path.unlink()

    def test_what_to_try_of_a_merged_job_is_in_the_main_checkout(self):
        lane = self.top.parent / "my shop-wt" / "herbs"
        tip, main = self.commit(), self.top.resolve().as_posix()
        self.world()
        self.batch("herbs", "A herb page", tree=lane.as_posix())
        self.put(".work/herbs/report.md", f"## What changed\n- not `{lane.as_posix()}-2`\n\n## Try\n"
                                          f"1. Open `{lane.as_posix()}/a.html`\n2. `cd ../my shop-wt/herbs`\n")
        self.view()
        self.assertIn(f"`{lane.as_posix()}/a.html`", self.notes()["A herb page"])
        self.put(".work/herbs/merged.json", {"id": "herbs", "head": tip, "merge": tip, "by": "kit", "unreviewed": None, "after_error": None,
                                                 "at": ago(minutes=1)})
        self.view()
        for text in (self.page(), self.notes()["A herb page"]):
            self.assertIn(f"Open `{main}/a.html`. `cd {main}`", text)

    def test_a_kept_text_that_git_would_store_is_told(self):
        for rule, told in (("x\n", True), (".work/\n", False)):
            self.put(".gitignore", rule)
            self.live.mkdir(parents=True, exist_ok=True)
            (self.live / "Now.md").write_bytes(rule.encode())
            self.assertEqual("add .work/ to .gitignore" in self.view(out=True), told)
            self.assertEqual("add `.work/` to `.gitignore`" in self.page(), told)

    def test_what_the_owner_saves_while_the_page_is_written_is_kept(self):
        self.view()
        real, now = common.write, self.live / "Now.md"

        def write(path, what):
            if Path(path) == now:
                now.write_bytes(b"typed just now")
            real(path, what)
        self.batch("herbs", "A herb page")
        with mock.patch.object(common, "write", write):
            self.assertIn("KEPT", self.view(out=True))
        self.assertIn("**A herb page**", self.page())
        self.assertEqual(self.kept(), [b"typed just now"])

    def test_a_kept_text_is_on_the_disk_before_the_page_is_written_over(self):
        self.view()
        now, text, steps, sync, real = self.live / "Now.md", b"typed" * 999, [], os.fsync, common.write
        now.write_bytes(text)
        with mock.patch.object(os, "fsync", lambda fd: steps.append(os.fstat(fd).st_size) or sync(fd)), \
                mock.patch.object(common, "write", lambda path, what: steps.append(Path(path).name) or real(path, what)):
            self.view()
        self.assertIn(len(text), steps[:steps.index("Now.md")])

    def test_git_never_sees_the_kits_files_whatever_happens_to_the_rules(self):
        """The page and `sessions/` are the kit's; all else is the owner's, a copy of the page too."""
        self.batch("old", "Long done", at=ago(hours=60)), self.batch("herbs", "Paint [the] shed")
        self.world(session("ses_1", "coordinator", title="Plan"), messages={"ses_1": [said("My private words", "owner")]})
        cases = [(None, None), ("Now.md\n", None), ("live/*.md\n!later.md\n", None), ("live/sessions/Paint*\n", None),
                 ("live/\n", lambda v: self.put(v / ".gitignore", "x\n")), (None, lambda v: (v / "live/.gitignore").unlink()), ("git init", lambda v: self.git("init", "-q", at=v))]
        for n, (rules, change) in enumerate(cases):
            with self.subTest(rules, n=n):
                (self.top / ".work/old/closed.json").unlink(missing_ok=True)
                vault = self.repo(f"vault {n}", None if rules == "git init" else rules, git=rules != "git init")
                self.view()
                self.put(".work/old/closed.json", {"id": "old", "as": "dropped", "why": None, "left": None, "at": ago(hours=50)})
                self.view()
                self.assertEqual(set(self.notes()), {"old/Long done", "Paint the shed", "Plan"})
                for copy in ("Now 1.md", "archive/Monday.md"):
                    self.put(self.live / copy, self.page())
                if change:
                    change(vault)
                    self.assertLessEqual({"live/Now.md", "live/sessions/old/Long done.md", "live/sessions/Plan.md"}, self.seen(vault))
                    (self.live / "Now.md").write_bytes(b"MY NOTE\n" + (self.live / "Now.md").read_bytes())
                self.assertEqual((self.view(), self.view()), (0, 0))        # no note has anything new
                self.assertEqual(self.seen(vault) - {".gitignore"}, {"live/archive/Monday.md"} | ({"live/Now 1.md"} if "*.md" not in (rules or "") else set()))
                self.assertNotIn("MY NOTE", self.page())

    def test_a_folder_of_notes_the_owner_renamed_is_theirs(self):
        self.batch("herbs", "A herb page")
        self.view()
        (self.live / "sessions").rename(self.live / "my notes")
        before = (self.live / "my notes/A herb page.md").read_bytes()
        self.batch("herbs", "Another title")
        self.view()
        self.assertEqual(set(self.notes()), {"Another title"})
        self.assertEqual([(p.name, p.read_bytes()) for p in (self.live / "my notes").iterdir()], [("A herb page.md", before)])

    def test_what_git_stores_already(self):
        self.batch("herbs", "A herb page")
        vault = self.repo("stored")
        self.view()
        self.git("add", "-f", "live/sessions/A herb page.md", at=vault)
        self.view()
        self.assertIn("git rm", self.page().split("## Stuck")[1])     # named, and the page stands
        self.git("add", "-f", "live/Now.md", at=vault)
        with self.assertRaises(common.Refused) as e:
            self.view()
        self.assertIn("git rm --cached Now.md", e.exception.fix)
        self.git("rm", "-q", "--cached", "live/Now.md", "live/sessions/A herb page.md", at=vault)
        self.view()
        self.assertNotIn("git rm", self.page())

    def test_a_note_in_old_counts_like_an_open_one(self):
        self.batch("herbs", "A herb page")
        for n, (own, rules) in enumerate(((None, None), ("/Now.md\n/sessions/*.md\n.*.????????.tmp\n", None), (None, "live/*.md\nlive/sessions/*.md\n*.tmp\n"))):
            with self.subTest(own=own, rules=rules):
                vault = self.repo(f"old {n}", rules, git=n > 0)
                old = "sessions/old/Plan.md"
                self.put(self.live / old, files.seal("ses_1", "**You:** MY NOTE\n"))
                if own:                                             # refused with the lines, and those are enough
                    self.put(self.live / ".gitignore", own)
                    with self.assertRaises(common.Refused) as e:
                        self.view()
                    self.put(self.live / ".gitignore", "\n".join(re.findall("`(.+?)`", e.exception.fix)))
                elif not rules:                                     # a tool stored the whole folder: named until it is out
                    self.put(self.live / "sessions/Mine.md", "the owner's own")
                    self.git("init", "-q", at=vault), self.git("add", "-A", at=vault)
                    self.view()
                    self.assertIn(f'git rm --cached "{old}"', self.page())
                    self.assertNotIn("Mine", self.page())
                    self.git("rm", "-q", "--cached", old, at=self.live)
                self.view()
                self.assertNotIn(f"live/{old}", self.seen(vault))
                self.assertNotIn("git rm", self.page())

    def test_git_is_asked_as_often_for_many_notes(self):
        real, asked = files.Shelf._git, []
        for n in (1, 9):
            for i in range(n):
                self.batch(f"job-{i}", f"Job {i}")
            self.repo(f"many {n}")
            for again in (["check-ignore"], []):                    # the first run writes the list and looks again
                asked.clear()
                with mock.patch.object(files.Shelf, "_git", lambda *a: asked.append(a[1]) or real(*a)):
                    self.view()
                self.assertEqual(asked, ["check-ignore", "ls-files", *again])

    def test_a_list_of_the_owners_own_is_not_touched(self):
        vault = self.repo("repo")
        self.put(self.live / ".gitignore", "tmp/\n")
        (self.live / "Now.md").write_bytes(b"mine")
        with self.assertRaises(common.Refused) as e:
            self.view()
        self.assertEqual(((self.live / ".gitignore").read_text(), (self.live / "Now.md").read_bytes(), self.kept()), ("tmp/\n", b"mine", []))
        self.put(self.live / ".gitignore", "\n".join(re.findall("`(.+?)`", e.exception.fix)))       # what it says to do is enough, for good
        self.batch("herbs", "A herb page")
        self.view()
        for n in range(1, 4):
            self.put(self.live / f"Now {n}.md", self.page())
            for path in (self.live / "Now.md", self.live / "sessions/A herb page.md"):
                path.write_bytes(b"MY NOTE %d\n" % n + path.read_bytes())
            self.put(".work/kit/asks.json", [{"n": n, "batch": None, "by": None, "ask": "Still?", "pick": "yes", "at": ago(hours=1), "answer": None, "done": False}])
            self.view(), self.view()
            self.assertIn(f"Question {n}", self.page())
            self.assertEqual(len(self.kept()), 1 + 2 * n)
            self.assertEqual(self.seen(vault), {"live/.gitignore", *(f"live/Now {i}.md" for i in range(1, n + 1))})

    def test_how_the_command_and_the_chat_are_named(self):
        table = {"roles": {"lead": {"default": True}, "builder": {}}}
        kit = self.top / "tools/kit/kit.py"
        with mock.patch.object(common, "kit_cmd", return_value=["py", "-I", "-X", "utf8", str(kit)]), mock.patch("engine.fake.OWN", {"generated": [".agents/"]}):
            self.view()
            self.assertIn("-X utf8 tools/kit/kit.py tick once`", self.page())
            self.assertNotIn("with the agent", self.page())
            for own, name in ((table["roles"], "lead"), ({}, "coordinator")):
                self.put(".kit/kit.json", {"engine": "fake", "roles": own})
                self.put(f".agents/{name}.md", "x")
                self.view()
                self.assertIn(f"with the agent `{name}`", self.page())


if __name__ == "__main__":
    unittest.main()
