"""The light card in made-up projects: what is written and what is not, whose a card is, a cut at each step, and growing.
git is the real one; the full kit's own set-up is a stand-in here."""
import contextlib
import importlib.util
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("light", HERE / "light.py")
light = importlib.util.module_from_spec(spec)
spec.loader.exec_module(light)
AGENT = ".opencode/agents/coordinator.md"
CARD, OLD = light.CARD.as_posix(), '---\nname: this-project\ndescription: "x"\nmetadata:\n  vibecode/scale: "lite"\n---\n\n## What it is\n\nMine.\n'


def parts(what="A budget.", decided="No tabs."):
    return f"## What it is\n\n{what}\n\n## Run and test\n\n`go`\n\n## Where things are\n\n## Decisions\n\n{decided}\n"


RUN = subprocess.run  # the real one, also while a test lets the process die


class Died(BaseException):
    pass


def dying(real, left):
    """`real`, until it is the call number left[0]: the process dies before it."""
    def call(*args, **kw):
        left[0] -= 1
        if not left[0]:
            raise Died
        return real(*args, **kw)
    return call


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        who = {f"GIT_{x}_{y}": "t@t" for x in ("AUTHOR", "COMMITTER") for y in ("NAME", "EMAIL")}
        env = mock.patch.dict(os.environ, {**who, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                                           "GIT_CEILING_DIRECTORIES": str(self.root), "XDG_CONFIG_HOME": str(self.root / "config")})
        env.start()
        self.addCleanup(env.stop)
        self.words = self.root / "words.md"
        self.words.write_text(parts(), encoding="utf-8")

    def git(self, folder, *args):
        return RUN(["git", "-C", str(folder), *args], check=True, capture_output=True, text=True).stdout.strip()

    def project(self, name="budget", files=(("a.py", "x\n"),), repo=True):
        folder = self.root / name
        folder.mkdir()
        for path, text in dict(files).items():
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / path).write_bytes(text.encode())
        if repo:
            self.git(folder, "init", "-q", "-b", "main")
            self.git(folder, "add", "-A")
            self.git(folder, "commit", "-q", "--allow-empty", "-m", "x")
        return folder

    def snap(self, folder):
        """Every file and folder but git's own, and git's exclude file."""
        out = {p.relative_to(folder).as_posix(): p.read_bytes() if p.is_file() else None for p in folder.rglob("*") if ".git" not in p.relative_to(folder).parts}
        at = folder / ".git/info/exclude"
        return {**out, "exclude": at.read_bytes() if at.is_file() else None}

    def light(self, folder, *args):
        said = io.StringIO()
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
            rc = light.main([str(folder), *map(str, args)])
        return rc, said.getvalue()

    def save(self, folder, way="m"):
        """As an agent does it: show, then the line of that place."""
        rc, said = self.light(folder, "--from", self.words)
        code = next((x.split()[-1] for x in said.splitlines() if f"--save {way}-" in x), "")
        return self.light(folder, "--from", self.words, "--save", code) if code else (rc or 1, said)


class Card(Base):
    def test_one_file_and_away_without_a_trace(self):
        for name, repo, way, exclude, status in (
                ("only here", True, "m", b"# mine\n*.tmp", ""), ("only here, no exclude file", True, "m", None, ""),
                ("in git", True, "g", b"", f"?? {CARD}"), ("no git", False, "s", None, None), ("a [b] c", True, "m", b"x\n", "")):
            with self.subTest(name):
                top = self.project(name, repo=repo)
                folder = top
                if name == "a [b] c":  # a folder inside a repository, with signs that mean something to git
                    folder = top / "p [1]"
                    folder.mkdir()
                if repo:
                    at = top / ".git/info/exclude"
                    at.parent.mkdir(exist_ok=True)
                    at.write_bytes(exclude) if exclude is not None else at.unlink(missing_ok=True)
                before = self.snap(top)
                self.assertIn(light.SAY, self.light(folder)[1])
                self.assertEqual(self.light(folder, "--from", self.words)[0], 0)
                self.assertEqual(self.snap(top), before, "to show it saves nothing")
                rc, said = self.save(folder, way)
                self.assertEqual(rc, 0, said)
                new = {k for k, v in self.snap(top).items() if v is not None and before.get(k) != v}
                self.assertEqual(new - {"exclude"}, {(folder / CARD).relative_to(top).as_posix()})
                self.assertEqual("exclude" in new, way == "m")
                if repo:
                    self.assertEqual(self.git(top, "status", "--porcelain", "-uall"), status)
                self.assertEqual(self.light(folder, "--check")[0], 0)
                self.assertEqual(self.light(folder, "--off")[0], 0)
                self.assertEqual(self.snap(top), before)

    def test_the_line_that_tells_git_it_is_gone(self):
        for name, commit in (("only added", False), ("committed", True)):
            with self.subTest(name):
                folder = self.project(name.replace(" ", "-"))
                self.save(folder, "g")
                self.git(folder, "add", CARD)
                if commit:
                    self.git(folder, "commit", "-qm", "card")
                said = self.light(folder, "--off")[1].strip().splitlines()[-1]
                subprocess.run(["pwsh", "-NoProfile", "-Command", said] if os.name == "nt" else ["sh", "-c", said], check=True, capture_output=True)
                self.assertEqual(self.git(folder, "status", "--porcelain"), "")

    def test_what_is_his_is_named_and_left(self):
        for name, files, has in (
                ("his card", {CARD: "---\nname: this-project\n---\nmine\n"}, "SKILL.md is yours"), ("notes in its folder", {f"{light.HOME.as_posix()}/n.md": "x"}, "is yours"),
                ("a file in the way", {".opencode": "x"}, ".opencode is yours"), ("the same name elsewhere", {".claude/skills/this-project/SKILL.md": "x"}, "is yours"),
                ("the full kit", {"tools/kit/manifest.json": "{}"}, "full kit is in"), ("the older kit", {"tools/work/kit.json": "{}"}, "older kit is in")):
            with self.subTest(name):
                folder = self.project(name, files)
                before = self.snap(folder)
                rc, said = self.save(folder)
                self.assertEqual(rc, 1)
                self.assertIn(has, said)
                self.light(folder, "--off")
                self.assertEqual(self.light(folder, "--grow")[0], 1)
                self.assertEqual(self.snap(folder), before)

    def test_a_link_is_never_followed(self):
        folder, other = self.project(repo=False), self.root / "other"
        (other / "skills").mkdir(parents=True)
        try:
            os.symlink(other, folder / ".opencode", target_is_directory=True)
        except OSError:
            if os.name != "nt":
                raise
            subprocess.run(["cmd", "/c", "mklink", "/J", str(folder / ".opencode"), str(other)], check=True, capture_output=True)
        self.assertEqual(self.save(folder, "s")[0], 1)
        self.assertEqual(os.listdir(other / "skills"), [])

    def test_git_that_gives_no_answer_stops_it(self):
        folder = self.project(repo=False)
        (folder / ".git").mkdir()  # as with a folder of another owner: git refuses, and may show the card later
        rc, said = self.save(folder, "s")
        self.assertEqual((rc, (folder / ".opencode").exists()), (1, False))
        self.assertIn("git gives no answer", said)

    def test_one_he_changed_is_moved_aside(self):
        for name, change in (("a word", lambda c: c.write_bytes(c.read_bytes() + b"- mine\n")), ("a file beside it", lambda c: c.with_name("more.md").write_bytes(b"mine")),
                             ("one of the older kit", lambda c: c.write_bytes(OLD.encode())), ("only its line ends", lambda c: c.write_bytes(c.read_bytes().replace(b"\n", b"\r\n")))):
            with self.subTest(name):
                folder = self.project(name)
                before = self.snap(folder)
                self.save(folder)
                change(folder / CARD)
                kept = {p.name: p.read_bytes() for p in (folder / CARD).parent.iterdir()}
                rc, said = self.light(folder, "--off")
                self.assertEqual((rc, self.snap(folder)), (0, before), said)
                aside = [p for p in (self.root / "config/opencode/.vibecode-before").glob(f"{name}-card-*")]
                self.assertEqual(len(aside), name != "only its line ends")
                if aside:
                    self.assertIn(aside[0].as_posix(), said)
                    self.assertEqual({p.name: p.read_bytes() for p in aside[0].iterdir()}, kept)

    def test_a_new_text_over_a_card(self):
        for way in "mg":
            with self.subTest(way):
                folder = self.project(way)
                self.words.write_text(parts(), encoding="utf-8")
                self.save(folder, way)
                with open(folder / CARD, "ab") as f:
                    f.write(b"- his line\n")
                was = (folder / CARD).read_bytes()
                self.words.write_text(parts("A bigger budget."), encoding="utf-8")
                said = self.light(folder, "--from", self.words)[1]
                goes, comes = said.partition("GOES")[2].split("COMES")
                self.assertTrue("- his line" in goes and "A budget." in goes and "A bigger budget." in comes and "No tabs." not in goes + comes, said)
                self.assertEqual([x for x in "mg" if f"--save {x}-" in said], [way], "it stays where it is")
                self.assertEqual("takes its place" in said and "`git clean -x`" in said, way == "m", "what can be lost is said each time")
                code = said.partition("--save ")[2].split()[0]
                (folder / CARD).write_bytes(was + b"- one more\n")
                self.assertEqual(self.light(folder, "--from", self.words, "--save", code)[0], 1, "a line came since it was shown")
                (folder / CARD).write_bytes(was)
                self.assertEqual(self.save(folder, way)[0], 0)
                self.assertIn("A bigger budget.", (folder / CARD).read_text(encoding="utf-8"))
                self.assertFalse(light.state(folder)[1]["changed"])
                self.assertEqual([p.read_bytes() for p in (self.root / "config/opencode/.vibecode-before").glob(f"{way}-card-*/SKILL.md")], [was])

    def test_a_cut_at_any_step_is_put_right(self):
        """The process dies before its n-th change of the disk, in saving and in taking away; the same line again ends well."""
        calls = [(light.os, "replace"), (light.os, "fsync"), (light.pathlib.Path, "mkdir"), (light.pathlib.Path, "unlink"), (light.pathlib.Path, "rmdir"), (light.shutil, "rmtree")]
        for verb in ("save", "off"):
            for n in range(1, 20):
                with self.subTest(verb=verb, n=n):
                    folder = self.project(f"{verb}{n}")
                    before, left = self.snap(folder), [n]
                    if verb == "off":
                        self.save(folder)
                    with contextlib.ExitStack() as stack:
                        for at, name in calls:
                            stack.enter_context(mock.patch.object(at, name, dying(getattr(at, name), left)))
                        with contextlib.suppress(Died):
                            self.save(folder) if verb == "save" else self.light(folder, "--off")
                    cut = left[0] <= 0
                    self.assertEqual(self.git(folder, "status", "--porcelain", "-uall").replace(CARD + ".vibecode-part", "").strip("? "), "")
                    if (folder / CARD).exists():
                        self.assertFalse(light.state(folder)[1]["changed"], "never half a card")
                    elif verb == "save":
                        self.assertEqual(self.save(folder)[0], 0)
                    self.assertEqual(self.light(folder, "--off")[0], 0)
                    self.assertEqual(self.snap(folder), before)
                if not cut:
                    break
            self.assertGreater(n, 3, "the calls that change the disk were counted")

    def test_another_worktrees_card_stays_hidden(self):
        folder, other = self.project(), self.root / "other"
        self.git(folder, "worktree", "add", "-q", str(other), "-b", "side")
        before = self.snap(folder)
        for at in (folder, other):
            self.assertEqual(self.save(at)[0], 0)
        for _ in range(2):  # the second time there is no card in it any more
            self.assertEqual(self.light(other, "--off")[0], 0)
            self.assertEqual(self.git(folder, "status", "--porcelain", "-uall"), "")
        self.assertEqual(self.light(folder, "--off")[0], 0)
        self.assertEqual(self.snap(folder), before)

    def test_two_agents_at_once(self):
        """The second one saves while the first is between its line in git's file and the card: one card, and git shows none."""
        folder, real = self.project(), light.hide

        def second(at):
            out = real(at)
            with mock.patch.object(light, "hide", real):
                self.assertEqual(self.save(at)[0], 0)
            return out
        with mock.patch.object(light, "hide", second):
            self.assertEqual(self.save(folder)[0], 1)
        self.assertEqual((light.state(folder)[0], self.git(folder, "status", "--porcelain", "-uall")), ("ours", ""))
        folder = self.project("off")  # or the other one says `--off` there

        def away(at):
            out = real(at)
            with mock.patch.object(light, "hide", real):
                self.assertEqual(self.light(at, "--off")[0], 0)
            return out
        with mock.patch.object(light, "hide", mock.Mock(side_effect=[None])) as first:
            first.side_effect = lambda at: away(at) if first.call_count == 1 else real(at)
            self.assertEqual(self.save(folder)[0], 0)
        self.assertEqual((light.state(folder)[0], self.git(folder, "status", "--porcelain", "-uall")), ("ours", ""))

    def test_a_key_that_a_chat_wrote_into_the_card_is_named(self):
        folder = self.project()
        self.save(folder)
        with open(folder / CARD, "ab") as f:
            f.write(b"- API_KEY=hunter2\n")
        rc, said = self.light(folder, "--check")
        self.assertEqual((rc, "password or a key" in said, "hunter2" in said), (1, True, False), said)

    def test_the_loser_of_a_race_is_sent_to_look(self):
        """The other one is through first, right before the loser's last look at the disk: the same line would not help, so it is not all he hears."""
        for name, args, at, meanwhile, left in (
                ("a new text", ("--from", self.words), "aside", lambda c: c.write_bytes(OLD.encode()), OLD.encode()), ("away", ("--off",), "seen", lambda c: c.unlink(), None)):
            with self.subTest(name):
                self.words.write_text(parts(), encoding="utf-8")
                folder = self.project(name)
                self.save(folder)
                card = folder / CARD
                if name == "a new text":
                    card.write_bytes(card.read_bytes() + b"- his\n")
                    self.words.write_text(parts("A bigger budget."), encoding="utf-8")
                    args += ("--save", self.light(folder, *args)[1].partition("--save ")[2].split()[0])
                real = getattr(light, at)

                def late(*a):
                    out = real(*a)
                    meanwhile(card)
                    return out
                with mock.patch.object(light, at, late):
                    rc, said = self.light(folder, *args)
                self.assertEqual((rc, card.read_bytes() if card.exists() else None), (1, left), said)
                self.assertIn(f"`{light.line(folder)}`", said)

    def test_a_branch_without_the_projects_own_rule(self):
        folder = self.project(files={".gitignore": ".opencode/\n"})
        before = self.snap(folder)
        self.save(folder)
        (folder / ".gitignore").write_bytes(b"")
        self.assertEqual(self.git(folder, "status", "--porcelain", "-uall"), "M .gitignore")
        (folder / ".gitignore").write_bytes(b".opencode/\n")
        self.light(folder, "--off")
        self.assertEqual(self.snap(folder), before)

    def test_what_he_saves_in_the_same_second_stays(self):
        folder, real = self.project(), light.hide

        def his(at):
            out = real(at)
            (at / CARD).parent.mkdir(parents=True)
            (at / CARD).write_bytes(b"his")
            return out
        with mock.patch.object(light, "hide", his):
            self.assertEqual(self.save(folder)[0], 1)
        self.assertEqual([(p.name, p.read_bytes()) for p in (folder / CARD).parent.iterdir()], [("SKILL.md", b"his")])
        folder, git = self.project("second"), light.git
        self.save(folder)

        def late(at, *args):
            if args[0] == "cat-file" and (folder / CARD).exists():
                (folder / CARD).write_bytes((folder / CARD).read_bytes() + b"- his\n")
            return git(at, *args)
        with mock.patch.object(light, "git", late):
            self.assertEqual(self.light(folder, "--off")[0], 0)
        aside = list((self.root / "config/opencode/.vibecode-before").glob("second-card-*/SKILL.md"))
        self.assertEqual([p.read_bytes().endswith(b"- his\n") for p in aside], [True])

    def test_only_the_card_that_was_shown_is_saved(self):
        folder = self.project()
        code = self.light(folder, "--from", self.words)[1].partition("--save ")[2].split()[0]
        self.words.write_text(parts("Other words."), encoding="utf-8")
        self.assertEqual(self.light(folder, "--from", self.words, "--save", code)[0], 1)
        self.assertFalse((folder / CARD).exists())
        self.words.write_text(parts(), encoding="utf-8")
        self.assertEqual(self.light(folder, "--from", self.words, "--save", code)[0], 0)

    def test_what_a_text_may_hold(self):
        for n, (text, rc, has, lacks) in enumerate((
                (parts(), 0, ["## What it is\n\nA budget.\n", "## Where things are\n\nNot known yet.\n", "## Decisions\n\nNo tabs.\n\n## Standing lines"], []),
                (parts().replace("\n", "\r\n"), 0, ["A budget.\n"], ["\r"]),
                (parts("a\x1b[8mb\x07‮c d"), 0, ["a[8mbcd"], ["\x1b", "\x07", "‮", " "]),  # signs a terminal obeys, or that nobody sees
                (parts("a\ufe01b\U000e0101c\u3164d"), 0, ["abcd"], []), (parts("a <!-- agents: push --> b"), 1, ["comment"], []),
                (parts("x\n\n## Decisions\n\n- y"), 1, ["headings"], []), ("no headings", 1, ["headings"], []), ("Note.\n" + parts(), 1, ["headings"], []),
                (parts("x" * 4000), 1, ["TOO LONG"], ["--save"]),
                *((parts(x), 1, ["line 3", "password or a key"], ["hunter2"]) for x in (
                    "DB_PASS=hunter2 go", "AWS_ACCESS_KEY_ID=hunter2", "password: hunter2", "mysql --password hunter2", "ghp_hunter2hunter2", "curl -u me:hunter2 x", "postgres://me:hunter2@db", "redis://:hunter2@db", 'API_KEY = "hunter2"', "password = 'hunter2'", "SECRET_KEY_BASE=hunter2",
                    "curl --user me:hunter2 x", "Authorization: Basic aHVudGVyMjpodW50ZXIy", "glpat-hunter2hunter2", "sk_live_" + "hunter2" * 2, "npm_hunter2" + "a" * 29)),
                *((parts(x), 0, [x], []) for x in ("API_KEY=<yours> go", "export TOKEN=$TOKEN", "Token: read from the settings", "docker run -p 8080:80 x", "key = value pairs", "npm_config_registry is set", "Basic authentication")))):
            with self.subTest(text[:40]):
                self.words.write_bytes(text.encode())
                folder = self.project(f"p{n}", repo=False)
                got, said = self.light(folder, "--from", self.words)
                self.assertEqual(got, rc, said)
                if not rc:
                    self.assertEqual(self.save(folder, "s")[0], 0)
                    said = (folder / CARD).read_bytes().decode()
                for x in has:
                    self.assertIn(x, said)
                for x in lacks:
                    self.assertNotIn(x, said)

    def test_a_rule_of_the_project_that_wants_the_card_stops_the_hidden_form(self):
        folder = self.project(files={".gitignore": "!.opencode/\n!.opencode/**\n"})
        before = self.snap(folder)
        self.assertEqual(self.save(folder)[0], 1)
        self.assertEqual(self.snap(folder), before)


class Grow(Base):
    def grow(self, folder, answer=0, cut=(), shut=0):
        def set_up(run, at, ask):
            self.assertEqual(Path(run(["git", "rev-parse", "--show-toplevel"]).stdout.strip()).resolve(), at, "the kit's own commands ask where they stand")
            self.assertIsNone(run(["git", "diff", "--quiet"], capture=False).stdout, "a question of the set-up reaches the keyboard")
            if not answer:
                home = at / ".vibecode"
                os.makedirs(home / "tools/kit")  # not by Path.mkdir: a cut in here would be the set-up's own
                (home / "tools/kit/manifest.json").write_text("{}")
                (home / "tools/kit/kit.py").write_text(  # `roles gen`: the project's own words go into the agent's file
                    f"import pathlib\np = pathlib.Path({AGENT!r})\np.parent.mkdir(parents=True, exist_ok=True)\np.write_text('Coordinate. ' + pathlib.Path({light.BRIEF!r}).read_text())\n")
                os.makedirs((home / AGENT).parent, exist_ok=True)
                (home / AGENT).write_text("Coordinate.")
                self.git(home, "init", "-q", "-b", "main")
                self.git(home, "add", "-f", "tools", AGENT)
                self.git(home, "commit", "-qm", "kit")
                (hook := home / ".git/hooks/reference-transaction").parent.mkdir(exist_ok=True)  # as the main guard's: only the kit's own steps move `main`
                hook.write_text('#!/bin/sh\n[ "$1" = prepared ] || exit 0\nwhile read -r _ _ ref; do\n'
                                '[ "$ref" != refs/heads/main ] || [ "$VIBECODE_MAIN" = 1 ] || { echo "main-guard: no" >&2; exit 1; }\ndone\n', newline="\n")
                hook.chmod(0o755)
            return answer
        real = light.where.load
        setup = mock.Mock(set_up=set_up, unfinished=lambda *_: False, opens=lambda *_: shut)
        with mock.patch.object(light.where, "load", lambda name: setup if name == "setup_new" else real(name)), contextlib.ExitStack() as stack:
            for at, name, left in cut:
                stack.enter_context(mock.patch.object(at, name, dying(getattr(at, name), left)))
            return self.light(folder, "--grow")

    def test_the_card_stays_and_the_coordinator_hears_of_it(self):
        """Also after a cut before each change of the disk and each command; his own rules file is there, and the project ignores `.opencode`."""
        for n in range(1, 20):
            with self.subTest(n=n):
                folder, left = self.project(f"p{n}", {"a.py": "x\n", "AGENTS.md": "# Mine\n", ".gitignore": ".opencode/\n/.vibecode/\n"}), [n]
                self.save(folder)
                (folder / CARD).with_name("notes.md").write_bytes(b"only here")
                with open(folder / CARD, "ab") as f:
                    f.write(b"- his line\n")
                before = self.snap(folder)
                if n == 1:
                    self.assertEqual(self.grow(folder, 1)[0], 1)
                    self.assertEqual(self.snap(folder), before, "a set-up that was refused changes nothing")
                with contextlib.suppress(Died):
                    self.grow(folder, cut=[(light.os, "replace", left), (light.pathlib.Path, "mkdir", left), (light.subprocess, "run", left)])
                cut = left[0] <= 0
                if (folder / ".vibecode/tools/kit/manifest.json").exists():
                    with mock.patch.object(light, "tell") as tell:
                        self.assertEqual((self.grow(folder, shut=1)[0], tell.called), (1, False), "the kit.py there may be a stranger's")
                for _ in range(1 + (n == 1)):  # the second time there is nothing to do
                    rc, said = self.grow(folder)
                    self.assertEqual(rc, 0, said)
                for path in (light.BRIEF, AGENT):
                    self.assertIn(CARD, self.git(folder / ".vibecode", "show", f"HEAD:{path}"))
                self.assertEqual({k: v for k, v in self.snap(folder).items() if k in before}, before, "his files and the card, to the byte")
                kept = [p.read_bytes() for p in (self.root / "config/opencode/.vibecode-before").glob(f"p{n}-card-*/SKILL.md")]
                self.assertIn(before[CARD], kept, "git may write over it later")
                self.assertTrue(n > 1 or len(kept) == 1, "once is enough")
                self.assertEqual(self.git(folder, "status", "--porcelain", "-uall"), "")
                self.assertEqual(self.git(folder, "ls-files", "--", ".opencode/skills"), "", "nothing of it comes into git unasked")
            if not cut:
                break
        self.assertGreater(n, 4)

    def test_what_stands_in_its_way_is_said(self):
        for name, has, copies in (("other words", "has other words", 1), ("another branch", "is not checked out", 0)):
            with self.subTest(name):
                folder = self.project(name)
                self.save(folder)
                if copies:
                    (folder / CARD).write_bytes((folder / CARD).read_bytes() + b"- his line\n")
                if name == "other words":
                    (folder / ".vibecode" / light.BRIEF).parent.mkdir(parents=True)
                    (folder / ".vibecode" / light.BRIEF).write_bytes(b"Mine.\n")
                else:
                    (folder / ".vibecode").mkdir()
                    self.git(folder / ".vibecode", "init", "-q", "-b", "side")
                rc, said = self.grow(folder)
                self.assertEqual((rc, has in said, light.TOLD in said), (1, True, True), said)
                self.assertNotIn(CARD, self.git(folder / ".vibecode", "show", f"HEAD:{AGENT}"))
                self.assertEqual(len(list((self.root / "config/opencode/.vibecode-before").glob(f"{name}-card-*"))), copies, "only one that somebody changed")


if __name__ == "__main__":
    unittest.main()
