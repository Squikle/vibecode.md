"""The private copy of the notes: what goes, what stays home, where to, and when."""
import contextlib
import io
import os
import re
import shlex
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import common
from branch import backup
from scratch import Working

KEY = "ghp_" + "a1B2c3D4e5" * 4  # put together here, so that no search for keys finds this file


class Backup(Working):
    def setUp(self):
        super().setUp()
        self.home, self.far = common.home(), self.tree.parent / "far.git"
        self.user = self.tree.parent / "user"  # the owner's home
        self.user.mkdir()
        who = {f"GIT_{x}_{y}": "t@t" for x in ("AUTHOR", "COMMITTER") for y in ("NAME", "EMAIL")}  # that home has no settings of git
        patch = mock.patch.dict(os.environ, {"HOME": str(self.user), "USERPROFILE": str(self.user), **who})
        patch.start()
        self.addCleanup(patch.stop)
        common.git("init", "-q", "--bare", self.far)

    def says(self, to, ago=0):
        self.put("kit/owner.json", {"set": {"backup": {"value": str(to), "at": (datetime.now() - timedelta(seconds=ago)).isoformat()}}})

    def there(self, *args):
        return common.git(*args, cwd=self.far)

    def test_notes_go_blanked_and_nothing_else_does(self):
        self.says(self.far)
        for name, text in {"docs/LESSONS.md": "a lesson\n", ".work/a/note.md": f"one\n{KEY}\npassword: hunter2x9;gnu77\ntwo\n", ".work/a/auth.json": "{}", ".work/a/run.log": "x", ".work/a/storageState.json": "{}", ".work/b/Cookies.json": "{}", ".work/b/.auth/user.json": "{}", "docs/ci/how.md": "x",
                           ".work/ci/x.md": "x", "mail/in.md": "hello\n", "app.py": "x = 1\n", ".work/a/old.md": "x"}.items():
            common.write(self.home / name, text)
        (self.home / ".work/a/odd.md").write_bytes("a".encode("utf-16"))
        code, said = self.kit("backup")
        self.assertEqual(code, 0, said)
        self.assertIn("stays home: .work/a/auth.json: a login, by its name\nstays home: .work/a/odd.md: not a text", said)
        ref = self.there("for-each-ref", "--format=%(refname)")
        self.assertEqual(self.here("for-each-ref", "--format=%(refname) %(objectname)"), f"{ref} {self.there('rev-parse', ref)}")  # the owner's home has the same
        self.assertRegex(ref, r"\Arefs/heads/notes-[a-z0-9-]+\Z")
        names = set(self.there("ls-tree", "-r", "--name-only", ref).splitlines())
        self.assertLessEqual({"docs/LESSONS.md", "docs/ci/how.md", ".work/a/note.md", "mail/in.md", ".work/a/old.md"}, names)
        self.assertFalse([x for x in names if x.startswith((".work/kit", ".work/ci")) or not x.endswith(backup.NOTES) or x.endswith(("auth.json", "State.json", "Cookies.json", "user.json", "odd.md"))])
        note = self.there("show", f"{ref}:.work/a/note.md")
        self.assertTrue(note.startswith("one\n") and note.endswith("\ntwo"), note)
        for key in KEY, "hunter2x9", "gnu77":
            self.assertNotIn(key, self.there("log", "-p", "--all"))
        at = self.there("rev-parse", ref)
        self.assertEqual((self.kit("backup")[0], self.there("rev-parse", ref)), (0, at))  # nothing new, no commit
        common.write(self.home / "docs/LESSONS.md", "two lessons\n")
        (self.home / ".work/a/old.md").unlink()
        (self.home / ".work/kit/backup").rename(self.home / ".work/kit/gone")  # a folder made anew goes on from what is there
        self.assertEqual(self.kit("backup")[0], 0)
        self.assertEqual((self.there("rev-parse", f"{ref}~1"), self.there("show", f"{ref}:docs/LESSONS.md")), (at, "two lessons"))
        self.assertNotIn(".work/a/old.md", self.there("ls-tree", "-r", "--name-only", ref))

    def test_a_doc_goes_however_long_and_another_long_file_stays_home(self):
        self.says(self.far)
        line = "a line of the plan, größer\n"
        body = line * (backup.BIG // len(line.encode()) + 1)
        for name in "docs/plan.md", ".work/log.md", ".work/docs/own.md":
            common.write(self.home / name, f"{body}{KEY}\nthe end\n")
        code, said = self.kit("backup")
        self.assertEqual((code, re.findall("stays home: (.*)", said)), (0, [".work/docs/own.md: over 2 MB", ".work/log.md: over 2 MB"]), said)
        self.assert_whole("docs/plan.md", f"{body}{backup.mask.GONE}\nthe end")

        common.write(self.home / ".kit/kit.json", '{"engine": "fake", "docs_folder": ".work/docs/"}')  # what stayed home until now is a doc by this
        code, said = self.kit("backup")
        self.assertEqual((code, re.findall("stays home: (.*)", said)), (0, [".work/log.md: over 2 MB"]), said)
        self.assert_whole(".work/docs/own.md", f"{body}{backup.mask.GONE}\nthe end")

        common.write(self.home / ".work/a.md", body)
        most = 2**20
        for name, text in {"edge.md": "x" * most, "past.md": "x" * (most + 1), "grows.md": "pin: 1234\n" * (most // 10)}.items():  # the last is longer once it is masked
            common.write(self.home / ".work/docs" / name, text)
        with mock.patch.object(backup, "DOC_BIG", most):
            for name in "edge.md", "past.md", "grows.md":
                self.assertEqual((self.home / ".work/docs" / name).stat().st_size > most, name == "past.md")
            code, said = self.kit("backup")
        self.assertEqual((code, re.findall("stays home: (.*)", said)),
                         (0, [".work/docs/grows.md: over 1 MB", ".work/docs/past.md: over 1 MB", ".work/a.md: over 2 MB", ".work/log.md: over 2 MB"]), said)  # the docs first
        self.assert_whole(".work/docs/edge.md", "x" * most)

    def assert_whole(self, name, text):
        """In both copies. Not by `assertEqual`: it would compare 2 MB line by line."""
        ref = f"notes-{common.notes().stem}"
        for there in self.here, self.there:
            got = there("show", f"{ref}:{name}")
            self.assertTrue(got == text, f"{name}: {len(got)} letters for {len(text)}, its end: {got[-60:]!r}")

    def test_only_to_a_private_repository(self):
        for to, ok in (("https://github.com/o/r", True), ("git@github.com:o/r.git", True), ("no", True), ("yes", True), (str(self.far), True), ("https://o:x@github.com/o/r", False),
                       ("https://example.com/o/r", False), ("--upload-pack=x", False), (str(self.home), False), (str(self.far / "none"), False)):
            self.assertEqual(backup.fits(to), ok, to)
        self.says("https://example.com/o/r")  # written past the check
        code, said = self.kit("backup")
        self.assertEqual((code, "is not there" in said, len(self.here("for-each-ref").splitlines())), (1, True, 1), said)  # the copy here is made all the same
        common.git("remote", "add", "origin", self.far.with_suffix("").as_uri(), cwd=self.tree)  # git finds `far.git` there too
        for own in self.far, self.tree / ".git", self.home / ".git":
            self.says(own)
            code, said = self.kit("backup")
            self.assertEqual((code, "the project's own" in said, self.there("for-each-ref")), (1, True, ""), said)
        common.git("remote", "remove", "origin", cwd=self.tree)
        own = self.home / "Anna Müller 100%" / "far.git"  # many a home folder is named like that, and in an address each such sign is written as a number
        own.mkdir(parents=True)
        for url in own.as_uri(), own.as_uri().replace("file:///", "file://localhost/"), str(own):
            self.assertTrue(backup._theirs(own, f"origin\t{url} (push)"), url)
        self.assertFalse(backup._theirs(own, f"origin\t{(own.parent / 'another.git').as_uri()} (push)"))
        for url, win, else_ in (("file:///C:/a%20b/r.git", "C:/a b/r.git", "/C:/a b/r.git"), ("file://C:/r.git", "C:/r.git", "/r.git"), ("file://C:\\a\\r.git", "C:/a/r.git", ""), ("file:///C:\\a\\r.git", "C:/a/r.git", "/C:\\a\\r.git"), ("file://localhost/C:/r.git", "C:/r.git", "/C:/r.git"),
                                ("file://server/share/r.git", "//server/share/r.git", "/share/r.git"), ("file:///r.git", "/r.git", "/r.git"), ("https://a/b%20c", "https://a/b%20c", "https://a/b%20c")):
            self.assertEqual(backup._read(url), win if common.WIN else else_)  # as git reads it: a team's share is the project's own too
        for gh, out, own, why in (("gh", "private\n", "", ""), ("gh", "public\n", "", "does not say"), ("gh", "internal\n", "", "does not say"), ("gh", "", "", "does not say"), (None, "", "", "gh is not here"),
                                  ("gh", "private\n", "origin git@github.com:O/r.git (push)", "the project's own")):
            with self.subTest(gh=gh, out=out, own=own), mock.patch.object(backup.send, "_tool", return_value=gh), \
                    mock.patch.object(backup.shared, "told", return_value=own), mock.patch.object(common, "project", return_value=self.tree), \
                    mock.patch.object(common, "run", return_value=SimpleNamespace(stdout=out, stderr="", returncode=0)):
                if why:
                    self.assertRaisesRegex(common.Refused, why, backup._private, "https://github.com/o/r", {})
                else:
                    backup._private("https://github.com/o/r", {})

    def test_when_the_tick_starts_one(self):
        for said, ago, done, starts, tells in (
                (None, 0, None, 1, False),  # nobody said a word: by itself
                ("no", 99999, None, 0, False), ("no", 99999, (99999, 9), 0, False), ("yes", 99999, (60, 0), 0, False), (self.far, 99999, (1900, 0), 1, False),
                (self.far, 30, (60, 0), 1, False),  # a place named just now does not wait
                (None, 0, (30000, 0), 1, False),  # the computer slept all night
                (None, 0, (60, 3), 0, False), (None, 0, (60, 4), 0, True), (None, 0, (1900, 4), 1, True)):
            with self.subTest(said=said, done=done), mock.patch.object(common, "detach") as run:
                self.put("kit/owner.json", None)
                if said:
                    self.says(said, ago)
                self.put("kit/backup.json", done and {"tried": time.time() - done[0], "missed": done[1]})
                self.assertEqual((bool(backup.due()), run.call_count), (tells, starts))
                self.assertEqual(bool(backup.due()), tells)
                self.assertEqual(run.call_count, starts)  # one that fails is not tried at each tick
        self.says(self.far / "gone")  # its disk was taken out
        self.put("kit/backup.json", {"tried": 1, "missed": 4})
        code, said = self.kit("backup")
        self.assertEqual((code, "is not there" in said, self.record("kit/backup.json")["missed"]), (1, True, 4), said)
        self.says("yes")
        self.assertEqual((self.kit("backup")[0], self.record("kit/backup.json")["missed"]), (0, 0))

    def test_no_is_no_copy_at_all(self):
        self.says("no")
        code, said = self.kit("backup")
        self.assertEqual((code, "wants no copy" in said, list(self.user.iterdir()), backup.due()), (1, True, [], None), said)

    def test_a_lost_folder_comes_back(self):
        """No place was named. The new folder's first copies must not write its nothing over what is there: not for a set-up that looks
        first, not for one that does not, and not when it happens twice in a day."""
        self.assertEqual(self.began(), "")  # nothing is there yet: no word of it
        for n, (looks, gone) in enumerate(((True, None), (False, None), (True, "a file of theirs, pulled"))):
            with self.subTest(looks=looks, gone=gone):
                notes = {".work/plan/a.md": f"plan {n}\n", ".work/b/brief.md": f"brief {n}\n"}
                for name, text in notes.items():
                    common.write(self.home / name, text)
                self.assertEqual(self.kit("backup")[0], 0)
                self.assertEqual(self.began(), "")  # a later set-up of a folder that is there
                self.home.rename(self.tree.parent / f"lost {n}")
                if gone:
                    self.home.write_text(gone, encoding="utf-8")
                    self.home.unlink()  # else no set-up is possible
                common.git("init", "-q", "-b", "main", self.home, cwd=self.tree)
                self.commit("new", {".gitignore": "/.work/\n"}, cwd=self.home)
                said = self.began() if looks else ""
                self.assertEqual(self.began() if looks else "", said)  # a set-up that was cut off, run again: the same name
                for text in "one\n", "two\n":  # two ticks
                    common.write(self.home / ".work/new.md", text)
                    code, told = self.kit("backup")
                    self.assertEqual(code, 0, told)
                    said = said or told
                refs = self.here("for-each-ref", "--format=%(refname:short)", "refs/heads/*-before-*").splitlines()
                self.assertEqual((len(refs), refs[-1] in said), (n + 1, True), said)
                line = re.search(r"git clone .*", said)
                call = shlex.split(line[0]) if line else ["git", "clone", "-q", "-b", refs[-1], str(common.notes()), str(self.tree.parent / "back")]
                back = common.Path(call[-1])
                common.git(*call[1:], cwd=self.tree)
                self.assertEqual({x: (back / x).read_text("utf-8") for x in notes}, notes)
                self.assertFalse((self.home / ".work/plan").exists())  # beside it, over nothing
                back.rename(self.tree.parent / f"back {n}")
                self.assertEqual(self.here("show", f"notes-{common.notes().stem}:.work/new.md"), "two")
                time.sleep(1.1)  # the name of the next one has seconds in it

    def test_a_copy_taken_away_in_the_middle_touches_no_other_repository(self):
        """git looks for a repository in the folders above: the next one is the hidden folder's own."""
        common.write(self.home / ".work/a.md", "a\n")
        self.assertEqual(self.kit("backup")[0], 0)
        ours = [("rev-parse", "HEAD"), ("ls-files",), ("for-each-ref",), ("status", "--porcelain")]
        was, fill = [common.git(*x, cwd=at) for x in ours for at in (self.home, self.tree)], backup._fill

        def cut(home, copy):
            (copy / ".git").rename(self.tree.parent / "gone")
            return fill(home, copy)
        with mock.patch.object(backup, "_fill", cut):
            code, said = self.kit("backup")
        self.assertEqual((code, [common.git(*x, cwd=at) for x in ours for at in (self.home, self.tree)]), (1, was), said)
        code, said = self.kit("backup")  # and the next one begins anew
        self.assertEqual((code, self.here("show", f"notes-{common.notes().stem}:.work/a.md")), (0, "a"), said)

    def test_a_folder_that_was_moved_takes_its_copy_along(self):
        at = self.tree.parent / "old place" / "shop"
        at.mkdir(parents=True)
        self.assertEqual(self.places(at), ["shop"])
        self.assertEqual(self.places(at.with_name("copied")), ["copied", "shop"])  # the first is still there: they are two
        at.rename(at.with_name("moved"))
        (self.work / "kit/backup/.git/kit-own").write_text(self.name(at) + "\n", "utf-8")
        self.assertEqual(self.places(at.with_name("moved")), ["copied", "moved"])

    def test_a_file_that_cannot_be_copied_is_named_and_keeps_its_earlier_copy(self):
        at, real = self.home / ".work/plan/a.md", Path.write_bytes
        common.write(at, "the plan\n")
        self.assertEqual(self.kit("backup")[0], 0)
        common.write(at, "the plan, longer\n")
        for fault, why in ((PermissionError(13, "held"), "held"), (FileNotFoundError(2, "none"), "its path is too long for the copy")):  # what one system says of it
            def write(to, data, fault=fault):
                if to.name.startswith(at.name):
                    real(to, data[:3])
                    raise fault
                return real(to, data)
            with self.subTest(why=why), mock.patch.object(Path, "write_bytes", write):
                code, said = self.kit("backup")
                self.assertEqual((code, f"stays home: .work/plan/a.md: {why}" in said, self.here("show", f"notes-{common.notes().stem}:.work/plan/a.md")), (0, True, "the plan"), said)
        self.assertEqual((self.kit("backup")[0], self.here("show", f"notes-{common.notes().stem}:.work/plan/a.md")), (0, "the plan, longer"))

    def test_what_did_not_change_is_not_read_again(self):
        for name in "a", "b":
            common.write(self.home / f".work/{name}.md", f"{name}\n")
        for change, reads in ((None, 2), (None, 0), ("a", 1), (None, 0)):
            if change:
                common.write(self.home / f".work/{change}.md", "more of it\n")
            with mock.patch.object(backup.mask, "mask", side_effect=lambda text: text) as looked:
                self.assertEqual(self.kit("backup")[0], 0)
            self.assertEqual(sum(1 for x in looked.call_args_list if x.args[0] in ("a\n", "b\n", "more of it\n")), reads)
        self.assertEqual(self.here("show", f"notes-{common.notes().stem}:.work/a.md"), "more of it")
        seen = self.record("kit/backup/.git/kit-seen.json")
        self.put("kit/backup/.git/kit-seen.json", {**seen, "rules": "older ones"})  # an update that blanks more
        with mock.patch.object(backup.mask, "mask", return_value="blanked\n"):
            self.assertEqual(self.kit("backup")[0], 0)
        self.assertEqual(self.here("show", f"notes-{common.notes().stem}:.work/b.md"), "blanked")

    def here(self, *args):
        return common.git(*args, cwd=common.notes())

    def began(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            backup.begin()
        return out.getvalue()

    def name(self, top):
        with mock.patch.object(common, "project", return_value=top):
            return common.notes().name

    def places(self, top):
        """The projects that have a copy, after one more of `top`."""
        with mock.patch.object(common, "project", return_value=top):
            backup._place(self.work / "kit/backup", dict(os.environ)) if (self.work / "kit/backup/.git").is_dir() else self.kit("backup")
        return sorted(x.name.rsplit("-", 1)[0] for x in (self.user / ".vibecode-notes").iterdir())


if __name__ == "__main__":
    unittest.main()
