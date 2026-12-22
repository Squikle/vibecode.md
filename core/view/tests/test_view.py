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
        self.git("add", "-f", "live/Now.md", at=repo)
        (self.top / "file").write_text("x")
        for vault, says in ((repo, "git rm --cached"), (self.top / "file", "kit owner set vault")):
            with self.subTest(says):
                self.put(".work/kit/owner.json", {"set": {"vault": {"value": str(vault)}}})
                with self.assertRaises(common.Refused) as e:
                    self.view()
                self.assertIn(says, e.exception.fix)

    def test_what_the_owner_wrote_is_never_lost(self):
        vault = self.top.with_name("notes")
        self.put(".work/kit/owner.json", {"set": {"vault": {"value": str(vault)}}})
        self.live = vault / "live"
        now = self.live / "Now.md"
        self.live.mkdir(parents=True)
        self.batch("herbs", "A herb page")
        texts = [b"# My own plan\r\ncall mum", b"", b"\xff\xfe no text"]
        for text in texts:
            now.write_bytes(text)
            self.assertIn("(your copy", self.view(out=True))
        for change in (lambda b: b + b"MY NOTE", lambda b: b"MY NOTE\n" + b, lambda b: b.replace(b"herb", b"MY NOTE"), lambda b: b.replace(b"\n", b"\r\n") + b"MY NOTE\r\n"):
            now.write_bytes(change(now.read_bytes()))
            self.assertIn("(your copy", self.view(out=True))
            self.assertNotIn("MY NOTE", self.page())
            self.assertIn("**A herb page**", self.page())
        kept = [p.read_bytes() for p in self.live.glob("Now (your copy*).md")]
        self.assertEqual((len(kept), [t in kept for t in texts], sum(b"MY NOTE" in b for b in kept)), (7, [True] * 3, 4))
        self.assertNotIn("(your copy", self.view(out=True))        # nothing new of the owner's: no more copies
        self.assertEqual(len(list(self.live.iterdir())), 9)       # the page, `sessions` and the seven

    def test_what_the_owner_saves_while_the_page_is_written_is_kept(self):
        self.view()
        real, now = common.write, self.live / "Now.md"

        def write(path, what):
            if Path(path) == now:
                now.write_bytes(b"typed just now")
            real(path, what)
        self.batch("herbs", "A herb page")
        with mock.patch.object(common, "write", write):
            self.view()
        self.assertIn("**A herb page**", self.page())
        self.assertEqual([p.read_bytes() for p in self.live.glob("Now (*")], [b"typed just now"])

    def test_git_never_sees_the_kits_files_and_always_the_owners(self):
        mine = ("live/later.md", "live/sessions/Mine.md")
        for n, rule in enumerate(("", "live/*.md\n", "Now.md\n", "live/sessions/Paint*\n")):
            with self.subTest(rule):
                vault = self.top.with_name(f"repo {n}")
                (vault / "live/sessions").mkdir(parents=True)
                self.git("init", "-q", at=vault)
                self.put(vault / ".gitignore", rule)
                for name in mine:
                    self.put(vault / name, "mine")
                self.put(".work/kit/owner.json", {"set": {"vault": {"value": str(vault)}}})
                before = self.seen(vault)
                self.assertIn(mine[1], before)
                for title in ("Paint [the] shed", "Травы! #1"):          # the note is named anew each time
                    self.batch("herbs", title)
                    self.view()
                    self.assertTrue((vault / "live/sessions").joinpath(re.sub(r"[\[\]#]", " ", title).replace("  ", " ") + ".md").exists())
                    self.assertEqual(self.seen(vault), before)
                now = vault / "live/Now.md"
                now.write_bytes(now.read_bytes() + b"private")
                self.view()
                self.assertEqual(self.seen(vault), before)                                 # the copy of a private text is private
                self.put(vault / "live/sessions/Paint the shed.md", "mine too")            # a name the kit gave up is free again
                self.assertEqual("live/sessions/Paint the shed.md" in self.seen(vault), "Paint" not in rule)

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

    def test_what_git_sees_only_later_is_hidden_again(self):
        self.batch("herbs", "A herb page"), self.batch("old", "Long done", at=ago(hours=60))
        self.world(session("ses_1", "coordinator", title="Plan"), messages={"ses_1": [said("My private words", "owner")]})
        after = {"git init": lambda v: self.git("init", "-q", at=v), "the root rule": lambda v: self.put(v / ".gitignore", "x\n"),
                 "the kit's list": lambda v: (v / "live/.gitignore").unlink()}
        for n, (what, change) in enumerate(after.items()):
            for typed in {n > 0, n > 1}:                        # into the page, after the change
                with self.subTest(what, typed=typed):
                    vault = self.repo(f"later {n}{typed}", "live/\n" if "root" in what else None, git="init" not in what)
                    now = self.live / "Now.md"
                    (self.top / ".work/old/closed.json").unlink(missing_ok=True)
                    now.write_bytes(b"mine")                    # the copy of it is an ordinary file of the owner's
                    self.view()
                    self.put(".work/old/closed.json", {"id": "old", "as": "dropped", "why": None, "left": None, "at": ago(hours=50)})
                    now.write_bytes(now.read_bytes().replace(b"herb", b"private"))
                    self.view()
                    self.assertEqual(len([*self.live.glob("Now (*")]), 2)
                    self.assertIn("old/Long done", self.notes())
                    self.put(self.live / "sessions/Mine.md", "mine")
                    change(vault)
                    leaks = {"live/Now.md", "live/sessions/Plan.md", "live/sessions/old/Long done.md", "live/Now (your copy 2).md"}
                    self.assertLessEqual(leaks, self.seen(vault))
                    if typed:
                        now.write_bytes(b"private\n" + now.read_bytes())
                    self.assertEqual(self.view(), 0)            # no note has anything new
                    self.assertEqual(self.seen(vault), {"live/sessions/Mine.md", ".gitignore" if "root" in what else "live/Now (your copy).md"})

    def test_a_note_that_git_stores_is_named_and_the_page_stands(self):
        self.batch("herbs", "A herb page")
        vault = self.repo("stored")
        self.view()
        self.git("add", "-f", "live/sessions/A herb page.md", at=vault)
        self.view()
        self.assertIn("git rm", self.page().split("## Stuck")[1])

    def test_git_is_asked_as_often_for_one_note_as_for_many(self):
        real, asked = files.Shelf._git, []
        for n in (1, 9):
            for i in range(n):
                self.batch(f"job-{i}", f"Job {i}")
            self.repo(f"many {n}")
            with mock.patch.object(files.Shelf, "_git", lambda *a: asked.append(a[1:]) or real(*a)):
                self.assertEqual(self.view(), n)
            asked.append(None)
        cut = asked.index(None)
        self.assertEqual(len(asked) - cut - 2, cut)
        self.assertLessEqual(cut, 9)

    def seen(self, vault):
        """The files the next `git add -A` would take."""
        return {line[3:].strip('"') for line in self.git("-c", "core.quotepath=off", "status", "--porcelain", "-uall", at=vault).splitlines()} | {
            line for line in self.git("ls-files", at=vault).splitlines()}

    def test_a_list_of_the_owners_own_is_not_touched(self):
        vault = self.top.with_name("repo")
        self.put(vault / "live/.gitignore", "tmp/\n")
        self.git("init", "-q", at=vault)
        self.put(".work/kit/owner.json", {"set": {"vault": {"value": str(vault)}}})
        with self.assertRaises(common.Refused) as e:
            self.view()
        self.assertEqual((vault / "live/.gitignore").read_text(), "tmp/\n")
        self.assertEqual([p.name for p in (vault / "live").iterdir()], [".gitignore"])
        self.put(vault / "live/.gitignore", "\n".join(re.findall("`(.+?)`", e.exception.fix)))       # what it says to do is enough
        self.batch("herbs", "A herb page")
        self.view()
        self.live = vault / "live"
        for n in range(1, 4):
            for path in (self.live / "Now.md", self.live / "sessions/A herb page.md"):
                path.write_bytes(b"MY NOTE %d\n" % n + path.read_bytes())
            self.put(".work/kit/asks.json", [{"n": n, "batch": None, "by": None, "ask": "Still?", "pick": "yes", "at": ago(hours=1), "answer": None, "done": False}])
            self.view(), self.view()
            self.assertIn(f"Question {n}", self.page())
            self.assertEqual(len([*self.live.rglob("*(your copy*).md")]), 2 * n)
            self.assertEqual(self.seen(vault), {"live/.gitignore"})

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
