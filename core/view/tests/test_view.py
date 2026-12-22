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
from view import cli  # noqa: E402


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

    def view(self):
        """How many notes were written."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["view"]), 0)
        return int(re.match(r"VIEW written (\d+) notes\n", out.getvalue())[1])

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
        self.assertEqual(self.view(), 0)                        # the engine is off: the notes keep what they have
        self.assertEqual(self.notes(), notes)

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
