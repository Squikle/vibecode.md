"""Not one word of the owner's may be lost: both sides change, Obsidian saves in between or holds the file, a build is killed
at any point, a doc is renamed. A build is `Keep` with invented notes; the project and its git are in `test_build.py`."""
import contextlib
import itertools
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import common
from vault import keep

NOTE = "docs/HANDOVER.md"
DOC = "# Handover\n\n## 3. The plan\n\n" + "".join(f"Line {i}.\n\n" for i in range(1, 9))


def note(text=DOC, rev="aaaa1111", **props):
    head = "".join(f"{k}: {json.dumps(v)}\n" for k, v in {"tags": ["vault/doc"], **props}.items())
    return f'---\n{head}source_hash: "{keep.h12(text.encode())}"\nrev: {rev}\n---\n{text}'.encode()


NEW = note(DOC.replace("Line 7.", "Line 7, the new docs."), "bbbb2222")


class Killed(BaseException):
    """The process ends here: no `except OSError` sees it."""


class Vault(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.vault = Path(temp.name).resolve() / "my vault"
        self.note, self.waits = self.vault / NOTE, self.vault / ".vaultify/conflicts" / NOTE
        for name, value in (("QUIET_S", 0), ("HELD_S", 0.1)):
            patch = mock.patch.object(keep, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def build(self, notes=None, **more):
        k = keep.Keep(self.vault, **more)
        notes = {NOTE: note()} if notes is None else notes
        for rel, data in notes.items():
            k.put(rel, data)
        k.sweep(notes)
        k.close()
        return k

    def said(self, k):
        return k.written, k.merged, k.deleted, k.conflicts, k.held

    def edit(self, old="Line 2.", new="Line 2, your words.", path=None):
        path = path or self.note
        data = path.read_bytes()
        self.assertIn(old.encode(), data)
        path.write_bytes(data.replace(old.encode(), new.encode()))
        return path.read_bytes()

    def text(self, path=None):
        return (path or self.note).read_bytes().decode()

    def base(self, rel=NOTE):
        return self.vault / ".vaultify/base" / rel

    def assertBoth(self):
        for words in ("Line 2, your words.", "Line 7, the new docs."):
            self.assertEqual(self.text().count(words), 1)
        self.assertNotIn("<<<<<<<", self.text())


class Merge(Vault):
    def test_a_note_keeps_your_line_and_gets_the_docs_new_one_again_and_again(self):
        self.build()
        self.edit()
        self.assertEqual(self.said(self.build({NOTE: NEW})), (0, 1, 0, [], []))
        self.assertBoth()
        self.assertEqual(self.base().read_bytes(), NEW)
        whole = self.text()
        self.assertEqual(self.said(self.build({NOTE: NEW})), (0, 0, 0, [], []))
        self.assertEqual(self.text(), whole)
        self.build({NOTE: NEW.replace(b"Line 5.", b"Line 5, newer still.")})
        self.assertBoth()
        self.assertIn("newer still", self.text())

    def test_only_the_commit_and_the_minute_changed_so_nothing_is_written(self):
        hub = "# x\n\n> [!info] rev {} · built 2026-01-02 10:0{} · made from the project's docs · 5 batches\n"
        self.build({"x.md": note(hub.format("aaaa1111", 0))})
        first = (self.vault / "x.md").read_bytes()
        later = note(hub.format("bbbb2222", 1), "bbbb2222").replace(keep.h12(hub.format("bbbb2222", 1).encode()).encode(),
                                                                       keep.h12(hub.format("aaaa1111", 0).encode()).encode())
        self.assertEqual(self.said(self.build({"x.md": later})), (0, 0, 0, [], []))
        self.assertEqual((self.vault / "x.md").read_bytes(), first)

    def test_a_line_of_yours_that_looks_like_the_builds_is_yours(self):
        """(what the note says, what you make of it, what must stand there after the docs changed)."""
        for old, mine in (("Line 2.", "rev: 7 is the one I like"), ("Line 2.", '    rev: "x"')):
            with self.subTest(mine):
                self.build()
                self.edit(old, mine)
                self.build({NOTE: NEW})
                self.assertIn(mine, self.text())
                self.assertIn("Line 7, the new docs.", self.text())
                self.note.unlink()

    def test_windows_line_ends_stay(self):
        self.build()
        self.edit()
        self.note.write_bytes(self.note.read_bytes().replace(b"\n", b"\r\n"))
        self.assertEqual(self.said(self.build({NOTE: NEW})), (0, 1, 0, [], []))
        self.assertBoth()
        self.assertNotIn(b"\n", self.note.read_bytes().replace(b"\r\n", b""))

    def test_a_property_of_yours_stays_though_obsidian_wrote_them_all_anew(self):
        self.build({NOTE: note(status="ready")})
        self.note.write_bytes(self.note.read_bytes().replace(b'tags: ["vault/doc"]', b"tags:\n  - vault/doc\n  - mine\nstars: 5")
                              .replace(b'status: "ready"', b"status: ready"))
        new = note(DOC.replace("Line 7.", "Line 7, the new docs."), "bbbb2222", status="merged")
        self.assertEqual(self.said(self.build({NOTE: new})), (0, 1, 0, [], []))
        for words in ("mine", "stars: 5", "merged", "bbbb2222", "Line 7, the new docs."):
            self.assertIn(words, self.text())

    def test_the_same_line_on_both_sides_waits_until_you_say_so(self):
        self.build()
        mine = self.edit("Line 4.", "Line 4, your way.")
        docs = note(DOC.replace("Line 4.", "Line 4, the docs' way."), "bbbb2222")
        for _ in range(2):
            self.assertEqual(self.said(self.build({NOTE: docs})), (0, 0, 0, [NOTE], []))
            self.assertEqual((self.note.read_bytes(), self.waits.read_bytes()), (mine, docs))
        self.edit("Line 4, your way.", "Line 4, both ways.")
        self.assertTrue(keep.resolve(self.vault, NOTE))
        self.assertFalse(self.waits.exists())
        self.assertEqual(self.said(self.build({NOTE: docs})), (0, 0, 0, [], []))
        self.assertIn("both ways", self.text())
        self.assertFalse(keep.resolve(self.vault, "docs/NOPE.md"))

    def test_a_conflict_that_is_over_leaves_nothing_behind(self):
        self.build()
        self.edit("Line 4.", "Line 4, your way.")
        self.build({NOTE: note(DOC.replace("Line 4.", "Line 4, the docs' way."))})
        self.build()                                                 # the docs took it back
        self.assertFalse((self.vault / ".vaultify/conflicts").exists() and any((self.vault / ".vaultify/conflicts").rglob("*.md")))
        self.assertIn("your way", self.text())

    def test_a_file_of_yours_where_a_note_comes_is_never_written_over(self):
        self.note.parent.mkdir(parents=True)
        self.note.write_bytes(b"mine\n")
        self.assertEqual(self.said(self.build()), (0, 0, 0, [NOTE], []))
        self.assertEqual(self.note.read_bytes(), b"mine\n")

    def test_a_vault_without_copies_of_what_was_built(self):
        self.build()
        self.base().unlink()
        self.assertEqual(self.said(self.build()), (0, 0, 0, [], []))   # they come back from the notes nobody changed
        self.edit()
        self.build({NOTE: NEW})
        self.assertBoth()
        self.base().unlink()
        self.edit("Line 3.", "Line 3, yours.")                       # changed, and nobody knows from what
        self.assertEqual(self.build({NOTE: note(DOC.replace("Line 8.", "x"))}).conflicts, [NOTE])
        self.assertIn("Line 3, yours.", self.text())

    def test_without_its_lists_a_build_still_knows_your_words(self):
        for name in ("manifest.json", "seen.json"):
            for broken in (None, b"{ half"):
                with self.subTest(name=name, broken=broken):
                    self.build()
                    self.edit()
                    at = self.vault / ".vaultify" / name
                    at.write_bytes(broken) if broken else at.unlink()
                    self.build({NOTE: NEW})
                    self.assertBoth()
                    self.note.unlink()


class Gone(Vault):
    def test_a_note_whose_doc_is_gone(self):
        self.build({NOTE: note(), "a/b.md": note("b\n")})
        self.assertEqual(self.said(self.build({NOTE: note()})), (0, 0, 1, [], []))
        self.assertFalse((self.vault / "a").exists() or (self.vault / ".vaultify/base/a").exists())
        self.edit()                                                  # with your words in it, it stays and is named
        self.assertEqual(self.said(self.build({})), (0, 0, 0, [NOTE], []))
        self.assertTrue(keep.resolve(self.vault, NOTE))
        self.assertEqual(self.said(self.build({})), (0, 0, 0, [], []))
        self.assertIn("your words", self.text())

    def test_a_note_you_renamed_is_yours_and_the_docs_come_again(self):
        self.build()
        self.edit()
        self.note.rename(self.vault / "docs/My plan.md")
        for _ in range(2):
            self.build({NOTE: NEW})
        self.assertIn("your words", self.text(self.vault / "docs/My plan.md"))
        self.assertEqual(self.note.read_bytes(), NEW)
        self.build({})
        self.assertIn("your words", self.text(self.vault / "docs/My plan.md"))

    def test_a_doc_that_changed_only_its_capitals_keeps_its_note(self):
        self.build({"docs/Plan.md": note()})
        for _ in range(2):
            k = self.build({"docs/PLAN.md": note()})
        self.assertEqual((k.conflicts, k.held, (self.vault / "docs/PLAN.md").read_bytes()), ([], [], note()))
        self.assertEqual([n.lower() for n in os.listdir(self.vault / "docs")], ["plan.md"])
        self.edit(path=self.vault / "docs/PLAN.md")
        self.build({"docs/Plan.md": NEW})
        self.assertIn("your words", "".join(self.text(p) for p in (self.vault / "docs").iterdir()))


class Meanwhile(Vault):
    """Obsidian saves at the worst moment: between the look at a note and its swap."""

    def saves(self, name, how, note_new):
        """The owner's save happens right before the first call of `os.<name>` on the note; then the build."""
        real, words, done = getattr(os, name), self.text().replace("Line 2.", "Line 2, your words.").encode(), []

        def late(*args, **more):
            if not done and any(Path(a) == self.note for a in args):
                done.append(1)
                if how == "swap":
                    real_replace(self.other(words), self.note)
                else:
                    self.note.write_bytes(words)
            return real(*args, **more)
        real_replace = os.replace
        with mock.patch.object(os, name, late):
            k = self.build(note_new)
        self.assertTrue(done)
        return k

    def other(self, words):
        at = self.vault / "obsidian.tmp"
        at.write_bytes(words)
        return at

    def test_a_save_in_between_is_seen_and_merged(self):
        for name, how in (("link", "write"), ("link", "swap"), ("replace", "write")):
            with self.subTest(name=name, how=how):
                self.build()
                self.saves(name, how, {NOTE: NEW})
                self.assertBoth()
                self.build({NOTE: note()})
                self.note.unlink()

    def test_a_save_while_its_note_goes_is_kept(self):
        self.build()
        self.assertEqual(self.saves("replace", "write", {}).conflicts, [NOTE])
        self.assertIn("your words", self.text())

    def test_a_note_of_yours_that_comes_right_before_the_first_one_of_its_name(self):
        real = Path.write_bytes

        def late(path, data):
            if path.name == "new":
                self.note.write_bytes(b"your words\n")
            return real(path, data)
        for links in (True, False):
            looks = []

            def exists(path, **_):
                looks.append(path == self.note)
                return os.path.exists(path) and not (looks[-1] and sum(looks) == 1)      # at the first look nothing was there
            none = {} if links else dict.fromkeys(("link", "rename"), mock.Mock(side_effect=OSError("no such thing here")))
            with self.subTest(links=links), mock.patch.object(Path, "write_bytes", late), mock.patch.object(Path, "exists", exists), \
                    mock.patch.multiple(os, **none) if none else contextlib.nullcontext():
                self.assertEqual(self.build().conflicts, [NOTE])
                self.assertEqual(self.note.read_bytes(), b"your words\n")
            self.note.unlink()

    def test_a_save_that_cannot_go_back_becomes_a_note(self):
        """(what happens to the build between its swap and its look at what it swapped)."""
        for name, then in (("held", PermissionError(13, "used by another process")), ("killed", Killed())):
            with self.subTest(name):
                self.build()
                real, words, swaps = os.replace, self.text().replace("Line 2.", f"Line 2, your words, {name}.").encode(), []

                def replace(a, b):
                    if Path(b) == self.note:
                        swaps.append(1)
                        if len(swaps) > 1:
                            raise then
                        self.note.write_bytes(words)
                    return real(a, b)
                with mock.patch.object(os, "replace", replace), contextlib.suppress(Killed):
                    self.build({NOTE: NEW})
                self.assertGreater(len(swaps), 1)
                k = self.build({NOTE: NEW})
                self.assertEqual((k.held, k.conflicts, self.note.read_bytes()), ([], [], NEW))
                self.assertEqual([p.read_bytes() for p in (self.vault / "saved").iterdir()], [words])
                (self.vault / "saved" / os.listdir(self.vault / "saved")[0]).unlink(), self.note.unlink()

    def test_a_save_goes_back_once_the_program_that_holds_the_note_lets_go(self):
        self.build()
        real, words, swaps = os.replace, self.text().replace("Line 2.", "Line 2, your words.").encode(), []

        def replace(a, b):
            if Path(b) == self.note:
                swaps.append(1)
                if len(swaps) == 1:
                    self.note.write_bytes(words)
                elif len(swaps) == 2:
                    raise PermissionError(13, "used by another process")
            return real(a, b)
        with mock.patch.object(os, "replace", replace):
            k = self.build({NOTE: NEW})
        self.assertEqual((k.held, keep.saved(self.vault)), ([], []))
        self.assertBoth()

    def test_you_save_again_while_your_first_save_goes_back(self):
        """(the build, what its first swap moves). Two saves within one swap: both must stand somewhere."""
        for name, brings in (("the docs changed", {NOTE: NEW}), ("the doc is gone", {})):
            with self.subTest(name):
                self.build()
                first, real, moves = self.text().replace("Line 2.", "Line 2, your words.").encode(), (os.replace, os.rename, os.link), []

                def late(act):
                    def step(a, b):
                        if self.note in (Path(a), Path(b)) and act is not real[2] or Path(b) == self.note:
                            moves.append(1)
                            if len(moves) < 3:
                                self.note.write_bytes(first if len(moves) == 1 else b"your second save\n")
                        return act(a, b)
                    return step
                with mock.patch.multiple(os, replace=late(real[0]), rename=late(real[1]), link=late(real[2])):
                    self.build(brings)
                everywhere = "".join(self.text(p) for p in self.vault.rglob("*.md") if ".vaultify" not in p.parts)
                self.assertIn("Line 2, your words.", everywhere)
                self.assertIn("your second save", everywhere)
                self.assertEqual(len(keep.saved(self.vault)), 1)
                (self.vault / keep.saved(self.vault)[0]).unlink(), self.note.unlink()

    def test_a_save_that_becomes_a_note_never_goes_over_one(self):
        self.build()
        there, left = self.vault / "saved/HANDOVER abcdef.md", self.vault / ".vaultify/tmp" / f"was-{'0' * 12}-abcdef HANDOVER.md"
        there.parent.mkdir()
        for at in (there, left):
            at.parent.mkdir(exist_ok=True)
            at.write_bytes(at.parent.name.encode())
        self.build()
        self.assertEqual((there.read_bytes(), left.read_bytes(), keep.saved(self.vault)), (b"saved", b"tmp", ["saved/HANDOVER abcdef.md"]))
        there.rename(self.vault / "saved/Mine.md")
        self.build()
        self.assertEqual((there.read_bytes(), left.exists(), keep.saved(self.vault)), (b"tmp", False, ["saved/HANDOVER abcdef.md"]))

    def test_a_disk_without_second_names_looks_once_more(self):
        self.build()
        with mock.patch.object(os, "link", side_effect=OSError("no links here")):
            self.assertEqual(self.build({NOTE: NEW}).written, 1)
            self.edit()
            self.build({NOTE: note()})
            self.assertIn("your words", self.text())
            real, tries = os.replace, []

            def held(a, b):
                if Path(b) == self.note and not tries:
                    tries.append(self.edit("Line 3.", "Line 3, saved while the build waits."))
                    raise PermissionError(13, "used by another process")
                return real(a, b)
            with mock.patch.object(os, "replace", held):
                self.build({NOTE: NEW})
        self.assertIn("Line 3, saved while the build waits.", self.text())
        self.assertBoth()

    def test_a_young_edit_is_looked_at_again_when_it_is_whole(self):
        self.build()
        whole = self.edit()
        self.note.write_bytes(whole[:60])                            # half of it is on the disk
        with mock.patch.object(keep, "QUIET_S", 0.4), mock.patch.object(
                keep.time, "sleep", lambda s: (self.note.write_bytes(whole), os.utime(self.note, (1, 1)))):
            self.build({NOTE: NEW})
        self.assertBoth()


class Cut(Vault):
    """A build is killed before each of its steps on the disk in turn. The next one must end where an unbroken one ends."""

    def steps(self, last, notes):
        """Kills the build before step `last`. False: it had fewer."""
        count = itertools.count(1)

        def counted(real):
            def step(*args, **more):
                if next(count) == last:
                    raise Killed
                return real(*args, **more)
            return step
        with mock.patch.multiple(os, replace=counted(os.replace), link=counted(os.link)), \
                mock.patch.multiple(Path, unlink=counted(Path.unlink), write_bytes=counted(Path.write_bytes)):
            try:
                self.build(notes)
            except Killed:
                return True
        return False

    def test_killed_at_any_step(self):
        """(the note before, the owner's edit, the notes that the build brings, what the note must hold in the end)."""
        old, new = {NOTE: note(), "a.md": note("a\n")}, {NOTE: NEW, "a.md": note("a 2\n")}
        for name, edits, brings, holds in (("no edit", False, new, ("the new docs",)), ("merged", True, new, ("your words", "the new docs")),
                                           ("gone", True, {"a.md": note("a\n")}, ("your words",)), ("first build", None, new, ("the new docs",))):
            for last in itertools.count(1):
                self.vault = self.vault.parent / f"{name} {last}"
                self.note = self.vault / NOTE
                if edits is not None:
                    self.build(old)
                if edits:
                    self.edit()
                mine = self.note.read_bytes() if edits else None
                cut = self.steps(last, brings)
                with self.subTest(name, step=last):
                    if edits:
                        self.assertIn("your words", self.text())     # also before the next build
                    if self.note.exists():
                        self.assertTrue(self.text().endswith("Line 8.\n\n"))
                    k = self.build(brings)
                    self.assertEqual((k.held, k.conflicts), ([], [NOTE] if name == "gone" else []))
                    for words in holds:
                        self.assertEqual(self.text().count(words), 1)
                    if name == "gone":
                        self.assertEqual(self.note.read_bytes(), mine)
                    again = self.build(brings)
                    self.assertEqual((again.written, again.merged, again.deleted), (0, 0, 0))
                    left = [p for p in (self.vault / ".vaultify").rglob("*") if p.is_file() and p.parts[-2] in ("next", "docs") and "next" in p.parts]
                    self.assertEqual(left, [])
                if not cut:
                    break
            self.assertGreater(last, 3 if name == "gone" else 9)


    def test_killed_and_then_its_doc_is_gone(self):
        for last in itertools.count(1):
            self.vault = self.vault.parent / f"v {last}"
            self.note = self.vault / NOTE
            self.build()
            cut = self.steps(last, {NOTE: NEW})
            with self.subTest(step=last):
                self.assertEqual((self.build({}).conflicts, self.note.exists()), ([], False))
                self.assertEqual([p for p in (self.vault / ".vaultify/next").rglob("*") if p.is_file()], [])
            if not cut:
                break


class Held(Vault):
    def test_a_note_that_cannot_be_written_waits_and_the_others_come(self):
        self.build({NOTE: note(), "a.md": note("a\n")})
        real = os.replace

        def held(a, b):
            if Path(b) == self.note:
                raise PermissionError(13, "used by another process")
            return real(a, b)
        new = {NOTE: NEW, "a.md": note("a 2\n")}
        with mock.patch.object(os, "replace", held):
            self.assertEqual(self.said(self.build(new)), (1, 0, 0, [], [NOTE]))
        self.assertEqual(self.note.read_bytes(), note())
        self.edit()
        self.assertEqual(self.said(self.build(new)), (0, 1, 0, [], []))
        self.assertBoth()

    @unittest.skipUnless(common.WIN, "only Windows keeps others from a file that is open")
    def test_a_file_that_a_program_holds_on_windows(self):
        """(what is held, may it be swapped then)."""
        import ctypes
        from ctypes import wintypes
        make = ctypes.windll.kernel32.CreateFileW
        make.restype, make.argtypes = wintypes.HANDLE, (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                                       wintypes.DWORD, wintypes.HANDLE)
        for share, held in ((0, [NOTE]), (1, [NOTE]), (7, None)):   # nothing shared; reading only; all, as Obsidian does
            with self.subTest(share=share):
                self.build()
                handle = make(str(self.note), 0x80000000, share, None, 3, 0, None)
                try:
                    k = self.build({NOTE: NEW})
                finally:
                    ctypes.windll.kernel32.CloseHandle(wintypes.HANDLE(handle))
                if held:
                    self.assertEqual((k.held, self.note.read_bytes()), (held, note()))
                self.assertEqual(self.build({NOTE: NEW}).held, [])
                self.assertEqual(self.note.read_bytes(), NEW)
                self.build()

    def test_a_long_path(self):
        rel = "/".join(["a folder with a long name " + "x" * 40] * 4) + "/note.md"
        self.build({rel: note()})
        k = self.build({rel: NEW, "a.md": note("a\n")})              # too long for this disk: named, and the rest comes
        self.assertTrue((self.vault / "a.md").is_file())
        self.assertTrue(k.long == [rel] or (self.vault / rel).read_bytes() == NEW)
        rel = "docs/" + "x" * 300 + ".md"                            # no system takes this one
        k = self.build({rel: NEW, "a.md": note("a 2\n")})
        self.assertEqual((k.long, k.held, k.written), ([rel], [], 1))
