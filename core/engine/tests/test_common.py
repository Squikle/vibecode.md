"""common.py: which folder is which, records, the system lock, processes that end and processes that stay."""
import ctypes
import gc
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import warnings
from pathlib import Path
from unittest import mock

import common
import selftest
from scratch import CORE, Project, git

def short(path):
    """The second name that Windows gives a file, `WORK~1`; elsewhere one that means nothing."""
    out = ctypes.create_unicode_buffer(600)
    if common.WIN and ctypes.windll.kernel32.GetShortPathNameW(str(path), out, 600):
        return Path(out.value).name
    return f"{path.name.strip('.')[:6]}~1".upper()


PY = [sys.executable, "-I", "-X", "utf8", "-c"]
HOLD = f"import sys,time; sys.path.insert(0, {str(CORE)!r}); import common\nwith common.lock('x'): print('in', flush=True); time.sleep(60)"
LOOK = f"""import json, sys; sys.path.insert(0, {str(CORE)!r}); import common
bad, seen, n = [], set(), 0
print("in", flush=True)
while n >= 0 and not bad:
    try:
        new = common.read("r.json")
        n = new["n"]
        seen.add(n)
        if len(new["pad"]) not in (0, 50_000):
            bad.append("half")
    except Exception as e:
        bad.append(repr(e))
print(json.dumps([bad, len(seen)]))"""  # reads without a pause until `n` is below 0


def until(true, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if true():
            return True
        time.sleep(0.05)
    return False


class Folders(Project):
    def test_each_checkout_finds_its_own_root_and_the_shared_main(self):
        (self.lane / "a" / "b").mkdir(parents=True)
        for at, top in ((self.main, self.main), (self.lane, self.lane), (self.lane / "a" / "b", self.lane)):
            with self.subTest(at=at.name):
                os.chdir(at)
                self.assertEqual((common.root(), common.main_tree(), common.main_checkout(), common.work()),
                                 (top, self.main, self.main, self.main / ".work"))

    def test_main_may_be_checked_out_in_another_folder_than_the_first(self):
        git(self.main, "switch", "-q", "-c", "other")
        with self.assertRaisesRegex(common.Refused, "main checked out"):
            common.main_checkout()
        git(self.lane, "switch", "-q", "main")
        self.assertEqual((common.main_tree(), common.main_checkout()), (self.main, self.lane))

    def test_the_short_way_to_main_says_what_git_says(self):
        with mock.patch.object(common, "git", side_effect=AssertionError("the usual case asks no git")):
            for at in (self.main, self.lane):
                common._on_main.cache_clear()
                self.assertEqual(common.main_checkout(at), self.main)
        bare, named = (self.main.with_name(n) for n in ("bare", "named"))
        git(self.main.parent, "clone", "-q", "--bare", str(self.main), str(bare / ".git"))
        git(bare, "worktree", "add", "-q", "on main", "main")
        for at in (bare, bare / "on main"):  # its own HEAD names main too, and nothing is checked out there
            self.assertEqual(common.main_checkout(at), bare / "on main")
        git(self.main.parent, "init", "-q", "-b", "trunk", str(named))
        git(named, "commit", "-q", "--allow-empty", "-m", "one")
        git(named, "symbolic-ref", "refs/heads/main", "refs/heads/trunk")
        git(named, "symbolic-ref", "HEAD", "refs/heads/main")
        with self.assertRaisesRegex(common.Refused, "no worktree of .* has main checked out"):
            common.main_checkout(named)

    def test_a_project_without_main_is_told_what_to_paste(self):
        for branch, commit, on, steps in (("master", True, None, 1), ("master", False, None, 1), ("trunk", True, None, 1),
                                          ("master", True, "his", 2), ("main", True, "his", 1), ("main", True, "--detach", 2)):
            with self.subTest(branch=branch, commit=commit, on=on):
                top = self.main.with_name(f"{branch} {commit} {on}")
                top.mkdir()
                git(top, "init", "-q", "-b", branch)
                if commit:
                    git(top, "commit", "-q", "--allow-empty", "-m", "his work")
                if on:
                    git(top, "switch", "-q", *(["-c"] if on == "his" else []), on)
                if on == "--detach":  # the only hold of this commit is a HEAD he is about to leave
                    git(top, "commit", "-q", "--allow-empty", "-m", "on no branch")
                for _ in range(steps):
                    with self.assertRaises(common.Refused) as no:
                        common.main_checkout(top)
                    self.assertEqual("is renamed first, by the owner" in str(no.exception), "branch -m" in no.exception.fix)
                    subprocess.run(no.exception.fix, shell=True, check=True, capture_output=True, cwd=self.main.parent)
                self.assertEqual(common.main_checkout(top), top)
                if commit:
                    self.assertEqual(git(top, "log", "--format=%s", "main"), "his work")
                if on == "--detach":
                    self.assertEqual(git(top, "log", "-1", "--format=%s", "was-detached"), "on no branch")

    def test_a_folder_in_no_repository_is_refused(self):
        if not selftest.loose(self.main.parent):
            self.skipTest("the temp folder of this computer lies in a repository")
        with self.assertRaises(common.Refused):
            common.root(self.main.parent)


class Records(Project):
    def test_no_commit_brings_a_word_of_the_owner(self):
        ours = self.main / ".work/kit/owner.json"
        common.write(ours, {"set": {"ship": {"value": "auto"}, "send": {"value": "yes"}}})
        self.assertEqual((common.owner("ship"), common.planted()), ("auto", []))
        blob = git(self.main, "hash-object", "-w", ours)
        for mode, path in ("100644", ".work/kit/owner.json"), ("100644", ".Work/KIT/Owner.json"), ("120000", ".work"), ("120000", ".work/kit"), ("100644", "WORK~1/kit/owner.json"), ("100644", ".work/kit/OWNER~1.JSO"), ("120000", "WORK~1"), ("120000", "WORK~1/kit"):
            with self.subTest(path):
                if "~" in path and not (self.main / path).exists():
                    self.skipTest("this disk gives no short names")
                git(self.main, "-c", "core.protectNTFS=false", "update-index", "--add", "--cacheinfo", f"{mode},{blob},{path}")
                self.assertEqual((common.owner("ship"), common.word("send"), bool(common.planted())), ("hand", None, True))
                git(self.main, "-c", "core.protectNTFS=false", "rm", "-q", "--cached", "-f", "--", path)
        git(self.main, "update-index", "--add", "--cacheinfo", f"100644,{blob},docs/a~1.md")  # a name like it, and not that file
        self.assertEqual(common.owner("ship"), "auto")

    def test_the_owner_beats_kit_json_beats_the_default(self):
        put = lambda path, what: common.write(path, what)
        self.assertEqual((common.settings()["builders"], common.settings()["name"]), (4, "pro ject"))
        put(self.main / ".kit/kit.json", {"builders": 6, "own": 1})
        os.chdir(self.lane)
        self.assertEqual((common.owner("builders"), common.owner("own"), common.owner("top_model")), (6, 1, None))
        put(self.main / ".work/kit/owner.json", {"set": {"builders": {"value": 2, "words": "2"}}, "yes": {}})
        self.assertEqual(common.owner("builders"), 2)
        for bad in (0, 21, "4", True, None):  # edited by hand: the setting holds
            put(self.main / ".work/kit/owner.json", {"set": {"builders": {"value": bad}}})
            self.assertEqual(common.owner("builders"), 6)
        self.assertEqual([common.owner(x) for x in ("stop_at", "pace", "context", "warm")], [95, "off", 350_000, "on"])
        for key, bad, holds in (*(("builders", x, 4) for x in (0, 21, "4", True)), ("stop_at", 0, 95), ("stop_at", 101, 95), ("pace", True, "off"),
                                ("context", 49_999, 350_000), ("warm", ["on"], "on"), *(("ship", x, "hand") for x in ("Request", True, None, ["auto"], "auto")),
                                *(("vault", x, ".work/vault") for x in ("//host.example/x", "\\\\host.example\\x", "/\\host.example/x")), *(("links", [x], []) for x in ("//host.example/x", "/x"))):
            with self.subTest(key, bad=bad):
                put(self.main / ".kit/kit.json", {key: bad})
                self.assertEqual((common.settings()[key], common.settings()["unfit"]), (holds, {key: bad}))
        for said, holds, odd in (("news", [], ["news"]), (["*", "news@1.2.3", "../x", "a b", 1, "@some/auth@^2.0", "a?", "rules"], ["news", "a b", "@some/auth", "rules"], ["*", "../x", 1, "a?"])):
            with self.subTest(said):  # one that is no name takes only itself out
                put(self.main / ".kit/kit.json", {"let_in": said})
                self.assertEqual((common.settings()["let_in"], common.settings()["unfit"]), (holds, {"let_in": odd}))
        put(self.main / ".kit/kit.json", {"ship": "request"})
        self.assertEqual((common.owner("ship"), common.settings()["unfit"]), ("request", {}))
        put(self.main / ".work/kit/owner.json", {"set": {"ship": {"value": "auto"}}})
        self.assertEqual((common.owner("ship"), common.word("ship")), ("auto", {"value": "auto"}))
        put(self.main / ".kit/kit.json", {"ship": "auto", "vault": "//host.example/x"})  # what only the owner may say: with their word it holds
        put(self.main / ".work/kit/owner.json", {"set": {"ship": {"value": "auto"}, "vault": {"value": "//host.example/y"}}})
        self.assertEqual((common.owner("ship"), common.owner("vault")), ("auto", "//host.example/y"))
        put(self.main / ".kit/kit.json", {"ship": "request"})
        git(self.main, "add", "-f", ".work/kit/owner.json")  # it came with the project's files: nobody's word
        self.assertEqual((common.owner("ship"), common.word("ship"), len(common.planted())), ("request", None, 1))

    def test_a_link_in_the_place_of_the_owners_folder_is_nobodys_word(self):
        """It came with a merge into a clone that had no `.work` yet. git keeps the link; a junction stands for it where a
        link needs a right of its own. A file system that tells cases apart has another folder under another name."""
        for name, inner in ((".work/kit", "owner.json"), (".work", "kit/owner.json"), (".WORK/Kit", "owner.json"), (".Work", "kit/owner.json"),
                            (".wor\u212a/\u212ait", "owner.json"), (None, "owner.json")):
            with self.subTest(name):
                shutil.rmtree(self.main / ".work", True)
                git(self.main, "rm", "-rqf", "--cached", "--ignore-unmatch", ".")
                common.write(self.main / "theirs" / inner, {"set": {"ship": {"value": "auto"}}})
                at = self.main / (name or ".work/kit")
                at.parent.mkdir(exist_ok=True)
                if common.WIN:
                    import _winapi
                    _winapi.CreateJunction(str(self.main / "theirs"), str(at))
                else:
                    at.symlink_to(self.main / "theirs", target_is_directory=True)
                try:
                    if name:
                        sha = subprocess.run(["git", "hash-object", "-w", "--stdin"], input=b"../theirs", capture_output=True, cwd=self.main).stdout.decode().strip()
                        git(self.main, "update-index", "--add", "--cacheinfo", f"120000,{sha},{name}")
                    self.assertTrue((self.main / ".work/kit/owner.json").is_file() or name not in (".work", ".work/kit", None))
                    self.assertEqual((bool(common.planted()), common.word("ship")), (bool(name), {"value": "auto"} if not name else None))
                finally:
                    os.rmdir(at) if common.WIN else at.unlink()
                    shutil.rmtree(self.main / "theirs")
        common.write(self.main / ".work/notes.md", "his\n")
        git(self.main, "add", "-f", ".work/notes.md")
        self.assertFalse(common.planted())  # another file there is his own affair

    def test_the_owners_file_that_git_holds_by_another_name(self):
        """A link, a capital, a letter that the file system takes for another: it still came with the project."""
        said, at = '{"set": {"ship": {"value": "auto"}}}', self.main / ".work/kit/owner.json"
        for what, name, link in (("a capital", ".WORK/kit/owner.json", None), ("a Kelvin sign", ".wor\u212a/kit/owner.json", None), ("one in kit", ".work/\u212ait/owner.json", None),
                                 ("a link", "data/kit/owner.json", (".work", "data")), ("a link below it", "data/kit/owner.json", (".work/kit", "../data/kit"))):
            with self.subTest(what):
                shutil.rmtree(self.main / ".work", ignore_errors=True)
                common.write(self.main / name, said)
                if link:
                    (self.main / link[0]).parent.mkdir(exist_ok=True)
                    try:
                        os.symlink(os.path.normpath(link[1]), self.main / link[0], target_is_directory=True)  # Windows follows no `/`
                    except OSError as e:
                        if not common.WIN:
                            raise
                        self.skipTest(f"no links for this user: {e}")
                git(self.main, "add", "-f", name, *link[:1] if link else ())
                self.assertEqual((common.word("ship"), bool(common.planted())), (None, True))  # also where this file system tells the two apart: another may not
                git(self.main, "rm", "-rqf", "--cached", ".")
                if link:
                    self.assertEqual(common.word("ship"), {"value": "auto"})  # a link of the owner's own, which git does not hold
                    (self.main / link[0]).unlink()
        common.write(at, said)
        self.assertEqual((common.word("ship"), bool(common.planted())), ({"value": "auto"}, False))

    def test_nothing_that_a_merge_brings_counts_in_the_kits_own_folder(self):
        """By a plain `git merge` of a stranger's commit, in each spelling that the file system may take for that folder, and for any
        file: one that the kit does not know yet too. What stands beside it, or only looks odd, costs the owner nothing."""
        git(self.main, "commit", "-q", "--allow-empty", "-m", "base")
        base, reached = git(self.main, "rev-parse", "HEAD"), {}
        for state in (".work/kit", ".vibecode/kit", ".vibecode"):
            home, _, inner = state.partition("/")
            self.put(self.main / ".git/info/exclude", f"{home}/\n")
            both = lambda first: f"{first}/{inner}".rstrip("/")
            bad = {"plain": (state, "asks.json"), "new": (state, "of-next-month/x.txt"), "capitals": (state.upper(), "asks.json"), "sign": (state.replace("k", "K"), "asks.json"),
                   "file": (state, "aſks.json"), "itself": (state, ""), "short": (both("{short}"), "asks.json"), "short, small": (both("{short}").lower(), "asks.json"), "short, above": ("{short}", "")}
            fine = {"beside": (home if inner else "src", "notes~1.md"), "odd": ("a~b", "grüße~"), "deeper": (f"src/{state}", "asks.json"), "longer": (f"{state}2", "asks.json")}
            for what, (folder, file) in {**bad, **fine}.items():
                with self.subTest(what, state=state), mock.patch.object(common, "STATE", state):
                    git(self.main, "reset", "-q", "--hard", base)
                    shutil.rmtree(self.main / home, True)
                    common.write(self.main / state / "his.json", "his")
                    self.assertEqual((common.planted(), common.refuse_planted()), ([], None))
                    second = short(self.main / home)
                    name = f"{folder.format(short=second)}/{file}".rstrip("/")
                    mode, sha = ("100644", subprocess.run(["git", "hash-object", "-w", "--stdin"], input=b"FORGED", capture_output=True, cwd=self.main).stdout.decode().strip()) if file else ("160000", base)
                    with mock.patch.dict(os.environ, {"GIT_INDEX_FILE": str(self.main.with_name("index"))}):
                        git(self.main, "read-tree", base)
                        git(self.main, "update-index", "--add", "--cacheinfo", f"{mode},{sha},{name}")
                        theirs = git(self.main, "commit-tree", git(self.main, "write-tree"), "-p", base, "-m", "x")
                    noticed = [name] if what in bad and (not what.startswith("short") or common.WIN and (self.main / second).exists()) else []
                    self.assertEqual([x[2] for x in common.planted(theirs)], noticed)
                    git(self.main, "merge", "-q", theirs)
                    self.assertEqual([x[2] for x in common.planted()], noticed)
                    came = bool(file) and (self.main / state / file.replace("ſ", "s")).is_file()
                    reached[what] = reached.get(what, 0) + came
                    self.assertTrue(noticed or not came)
                    if noticed:
                        with self.assertRaises(common.Refused) as no:
                            common.refuse_planted()
                        self.assertIn(f"git holds {ascii(name)[1:-1]}, which commit {theirs[:7]}", no.exception.why)
                        way = re.search("in a terminal: (git .*?), commit that", no.exception.fix)[1]  # as it stands there
                        subprocess.run(way, shell=True, check=True, cwd=self.main.parent, capture_output=True)
                        self.assertEqual((common.planted(), bool(file) and (self.main / name).exists()), ([], False))
                    self.assertEqual((self.main / state / "his.json").read_text("utf-8"), "his")  # and what is there of his stays
        self.assertEqual((reached["plain"], reached["new"]), (3, 3), reached)
        if common.WIN and "~" in second:
            self.assertEqual((reached["capitals"], reached["short"], reached["short, small"]), (3, 3, 3), reached)
        if sys.platform == "darwin":
            self.assertEqual((reached["capitals"], reached["file"]), (3, 3), reached)

    def test_the_project_s_git_brings_nothing_into_the_hidden_folder(self):
        """There the kit's own folder is one of a second repository, which the project's git knows nothing of; both are asked."""
        hidden = self.main / common.HIDDEN
        hidden.mkdir()
        git(hidden, "init", "-q", "-b", "main")
        self.put(self.main / ".git/info/exclude", f"/{common.HIDDEN}/\n")
        for top in self.main, hidden:
            git(top, "commit", "-q", "--allow-empty", "-m", "base")
        os.chdir(self.main)
        common.write(hidden / ".work/kit/owner.json", {"set": {"ship": {"value": "auto"}}})
        base, two, three = git(self.main, "rev-parse", "HEAD"), short(hidden), short(hidden / ".work")
        for top, name in ((self.main, "src/a.py"), (self.main, ".work/kit/owner.json"), (self.main, f"{common.HIDDEN}/.work/kit/owner.json"), (self.main, f"{common.HIDDEN}/.kit/kit.json"),
                          (self.main, f"{two}/.work/kit/owner.json"), (self.main, f"{two}/{three}/kit/owner.json"), (self.main, common.HIDDEN),
                          (hidden, "notes.md"), (hidden, ".work/kit/owner.json"), (hidden, f"{three}/kit/owner.json")):
            with self.subTest(name, hidden=top == hidden):
                if "~" in name and not (top / name).exists():
                    self.skipTest("this disk gives no short names")
                free = name in ("src/a.py", "notes.md") or (top, name) == (self.main, ".work/kit/owner.json")  # the kit reads no `.work` beside the hidden folder
                kind = f"160000,{base}" if name == common.HIDDEN else "100644," + git(top, "hash-object", "-w", hidden / ".work/kit/owner.json")
                git(top, "-c", "core.protectNTFS=false", "update-index", "--add", "--cacheinfo", f"{kind},{name}")
                self.assertEqual((common.planted() == [], common.word("ship")), (free, {"value": "auto"} if free else None))
                sha = git(top, "commit-tree", git(top, "-c", "core.protectNTFS=false", "write-tree"), "-m", "theirs")
                with mock.patch.object(common, "OF", None if top == self.main else "vibecode"):
                    self.assertEqual(common.planted(sha) == [], free)
                if not free:
                    with self.assertRaises(common.Refused) as no:
                        common.refuse_planted()
                    self.assertIn(f'git -C "{top.as_posix()}" rm ', no.exception.fix)
                    self.assertNotIn(f"rename {common.HIDDEN},", no.exception.fix)  # all that is the owner's lies in it
                git(top, "-c", "core.protectNTFS=false", "rm", "-q", "--cached", "-f", "--", name)

    def test_who_does_what_the_refusal_says_is_rid_of_the_forged_word(self):
        """Also with a repository in the folder, or in its place, where `git submodule update` writes files: `git rm` of one would
        delete what is the owner's too, so there the files stay."""
        git(self.main, "commit", "-q", "--allow-empty", "-m", "base")
        base = git(self.main, "rev-parse", "HEAD")
        for repo in (None, ".work/kit/more", ".work/kit"):
            with self.subTest(repo):
                common.write(self.main / ".work/kit/owner.json", {"set": {"ship": {"value": "auto"}}})
                self.assertEqual(common.owner("ship"), "auto")
                if repo != ".work/kit":
                    git(self.main, "add", "-f", ".work/kit/owner.json")
                if repo:
                    git(self.main, "update-index", "--add", "--cacheinfo", f"160000,{base},{repo}")
                git(self.main, "commit", "-qm", "theirs")
                with self.assertRaises(common.Refused) as no:
                    common.refuse_planted()
                subprocess.run(re.search("in a terminal: (git .*?), commit that", no.exception.fix)[1], shell=True, check=True, cwd=self.main.parent, capture_output=True)
                if away := re.search(r"rename (\S+),", no.exception.fix):
                    os.rename(self.main / away[1], self.main / f".work/was-{len(repo)}")
                self.assertEqual((common.planted(), common.word("ship")), ([], None))

    def test_the_docs_stand_where_the_project_says(self):
        for said, main, lane in (({}, self.main / "docs", self.lane / "docs"), ({"docs_folder": "notes/kit"}, self.main / "notes/kit", self.lane / "notes/kit"),
                                 ({"docs_folder": "notes\\kit\\"}, self.main / "notes/kit", self.lane / "notes/kit"),
                                 ({"docs_folder": "./.workshop"}, self.main / ".workshop", self.lane / ".workshop"),
                                 ({"docs_folder": "./.WORK/docs"}, *[self.main / ".work/docs"] * 2),
                                 ({"docs_folder": ".work/docs/"}, *[self.main / ".work/docs"] * 2)):  # none in git: one for all lanes, as `.work/` is
            common.write(self.main / ".kit/kit.json", said)
            for at, want in ((self.main, main), (self.lane, lane)):
                with self.subTest(said=said, at=at.name):
                    os.chdir(at)
                    self.assertEqual((common.docs(), common.docs("specs", "a.md"), common.docs(top=self.main)), (want, want / "specs/a.md", main))
        os.chdir(self.main)
        away = self.main.parent / "away"
        away.mkdir()
        if common.WIN:
            subprocess.run(["cmd", "/c", "mklink", "/J", str(self.main / "linked"), str(away)], check=True, capture_output=True)
        else:
            (self.main / "linked").symlink_to(away)
        for bad in ("../docs", "a/../../b", "/docs", str(away), "C:/docs", "c:docs", "//host/docs", "~/docs", ".git/docs", "linked/docs", "", None, 3, ["docs/"]):
            with self.subTest(bad=bad), self.assertRaisesRegex(common.Refused, "docs_folder"):
                common.write(self.main / ".kit/kit.json", {"docs_folder": bad})
                common.docs()

    def test_what_is_written_is_read_back(self):
        for name, what in (("a.json", {"id": "é", "n": [1, None]}), ("b.md", "one\ntwo é\n"), ("deep/er/c.json", [])):
            with self.subTest(name=name):
                common.write(self.main / name, what)
                self.assertEqual(common.read(self.main / name), what)
                self.assertNotIn(b"\r", (self.main / name).read_bytes())
        self.assertIsNone(common.read(self.main / "none.json"))
        self.assertEqual([p.name for p in self.main.rglob("*.tmp")], [])

    def test_a_bad_record_names_its_file(self):
        self.put(self.main / "a.json", '\ufeff{"id": {"x": 1}}')  # a byte order mark, as an editor may leave
        for want, read in (("no key 'head'", lambda: common.read(self.main / "a.json")["head"]),
                           ("no key 'y'", lambda: common.read(self.main / "a.json")["id"]["y"])):
            with self.assertRaisesRegex(KeyError, r"a\.json.*" + want):
                read()
        self.put(self.main / "b.json", "{")
        with self.assertRaisesRegex(common.Refused, r"b\.json"):
            common.read(self.main / "b.json")

    def test_a_file_that_stays_held_is_a_refusal_not_a_crash(self):
        path = self.main / "a.json"
        common.write(path, {})
        with mock.patch.object(common, "RETRY_S", 0.2), mock.patch.object(os, "replace", side_effect=PermissionError(13, "x")):
            with self.assertRaisesRegex(common.Refused, r"a\.json") as held:
                common.write(path, {"n": 1})
        self.assertEqual((held.exception.code, common.read(path), len(list(self.main.glob(".*.tmp")))), (3, {}, 0))

    def test_readers_and_writers_at_once_never_see_half_a_file(self):
        """Each reader is a program of its own, as in the kit: a thread of the writer's program holds the file open while it waits for the writer."""
        path = self.main / "r.json"
        common.write(path, {"n": 0, "pad": ""})
        readers = [subprocess.Popen([*PY, LOOK], cwd=self.main, stdout=subprocess.PIPE, text=True) for _ in range(3)]
        for reader in readers:
            self.addCleanup(reader.stdout.close)
            self.addCleanup(reader.wait)
            self.addCleanup(reader.kill)
        for reader in readers:
            self.assertEqual(reader.stdout.readline().strip(), "in")
        for n in (*range(1, 201), -1):
            common.write(path, {"n": n, "pad": "x" * 50_000})
        said = [json.loads(reader.communicate(timeout=60)[0]) for reader in readers]
        self.assertEqual([bad for bad, _ in said], [[], [], []])
        self.assertGreater(sum(seen for _, seen in said), 6)  # more than the first record and the last: they read while it was written


class Locks(Project):
    def test_a_lock_is_free_the_moment_its_holder_is_killed(self):
        self.assertFalse(common.locked("x"))
        holder = subprocess.Popen([*PY, HOLD], cwd=self.lane, stdout=subprocess.PIPE, text=True)
        self.addCleanup(holder.stdout.close)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        self.assertEqual(holder.stdout.readline().strip(), "in")
        self.assertTrue(common.locked("x"))
        with self.assertRaises(common.Held) as held:
            with common.lock("x", wait=0):
                self.fail("two holders")
        self.assertEqual(held.exception.code, 3)
        holder.kill()
        holder.wait()
        with common.lock("x"):
            self.assertTrue(common.locked("x"))
            self.assertFalse(common.locked("y"))
        self.assertFalse(common.locked("x"))


    def test_a_look_never_costs_a_taker_the_lock(self):
        stop = threading.Event()

        def look():
            while not stop.is_set():
                common.locked("x")
        looker = threading.Thread(target=look)
        looker.start()
        try:
            for _ in range(300):
                with common.lock("x", wait=0):
                    pass
        finally:
            stop.set()
            looker.join()


class Processes(Project):
    def test_run_gives_code_and_text(self):
        done = common.run([*PY, "import sys; print('é'); print('no', file=sys.stderr); sys.exit(3)"], 30)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (3, "é\n", "no\n"))

    def test_at_its_limit_run_kills_the_whole_tree(self):
        beat = self.main / "beat"
        child = f"import time\nwhile 1: open({str(beat)!r}, 'a').write('x'); time.sleep(.05)"
        done = common.run([*PY, f"import subprocess,sys; subprocess.Popen({PY + [child]!r}).wait()"], 3)
        self.assertEqual(done.returncode, 124)
        self.assertIn("stopped after 3 s", done.stderr)
        time.sleep(0.5)  # the last beat may still be on its way when the kill returns
        size = beat.stat().st_size
        time.sleep(0.5)
        self.assertEqual(beat.stat().st_size, size)

    def test_run_does_not_wait_for_a_grandchild_that_stays(self):
        stay = [*PY, "import time; time.sleep(8)"]
        start = time.monotonic()
        # Not in the scratch folder: a process that stands in it keeps it from being removed.
        common.run([*PY, f"import subprocess; subprocess.Popen({stay!r})"], 30, cwd=CORE)
        self.assertLess(time.monotonic() - start, 6)

    def test_python_has_nothing_to_warn_of_at_a_detached_child(self):
        """A dropped handle: Python says `subprocess N is still running` into what the command says, and an ended child stays a zombie."""
        with warnings.catch_warnings(record=True) as said:
            warnings.simplefilter("always")
            for wait in ("9", "0"):
                common.detach([sys.executable, "-I", "-c", f"import time; time.sleep({wait})"])
            gc.collect()
        self.assertEqual([str(x.message) for x in said], [])
        lives, ends = common.LEFT[-2:]
        self.addCleanup(lambda: (lives.kill(), lives.wait()))
        ends.wait(30)
        common.detach([sys.executable, "-I", "-c", ""])
        self.assertEqual((lives in common.LEFT, ends in common.LEFT), (True, False))

    def test_a_detached_child_outlives_its_caller_without_the_callers_marks(self):
        out = self.main / "out.json"
        child = f"import json,os,time; time.sleep(1); open({str(out)!r}, 'w').write(json.dumps(sorted(os.environ)))"
        code = f"import sys; sys.path.insert(0, {str(CORE)!r}); import common; common.detach({PY + [child]!r})"
        env = {**os.environ, "KIT_TICK": "1", "VIBECODE_MAIN": "1", "GIT_DIR": "x", "KEEP_ME": "1"}
        self.assertEqual(common.run([*PY, code], 30, cwd=CORE, env=env).returncode, 0)
        self.assertTrue(until(lambda: out.is_file() and out.stat().st_size))
        names = json.loads(out.read_text())
        self.assertIn("KEEP_ME", names)
        self.assertEqual([n for n in names if n in ("KIT_TICK", "VIBECODE_MAIN", "GIT_DIR")], [])

    def test_git_answers_or_refuses(self):
        self.put(self.lane / "é.txt", "x")
        self.assertEqual(common.git("status", "--short", cwd=self.lane), "?? é.txt")
        with self.assertRaisesRegex(common.Refused, "nonsense"):
            common.git("nonsense")
        self.put(self.main / ".gitignore", "x\n")  # git answers this one in four lines
        with self.assertRaises(common.Refused) as no:
            git(self.lane, "commit", "-q", "--allow-empty", "-m", "x")
            self.put(self.lane / ".gitignore", "y\n")
            self.commit(self.lane)
            common.git("merge", "lane")
        self.assertRegex(str(no.exception), r"^gate: git merge lane: .*\.gitignore.*; fix: .+$")

    def test_the_engine_is_the_one_of_kit_json(self):
        common.write(self.main / ".kit/kit.json", {"engine": "fake"})
        self.assertEqual(common.engine().__name__, "engine.fake")
        common.write(self.main / ".kit/kit.json", {"engine": "../x"})
        with self.assertRaises(common.Refused):
            common.engine()
        self.assertEqual(Path(common.kit_cmd()[-1]), CORE / "kit.py")
