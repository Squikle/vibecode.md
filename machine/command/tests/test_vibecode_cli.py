"""vibecode_cli: the env pick, install against upgrade, each env's command line, the switch's writes and the per-env
gaps. Every check, deploy and launch goes through `vibecode_cli.run`, faked here: nothing real starts."""
import contextlib
import datetime
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

spec = importlib.util.spec_from_file_location("vibecode_cli", Path(__file__).resolve().parents[1] / "vibecode_cli.py")
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)

SINCE = "2026-12-17T18:00:00+00:00"


def typed(argv, folder):
    """What of `argv` an owner would type: a command or a sentence. A chat must open idle, so it holds none."""
    return [x for x in argv[1:] if x != str(folder) and (x.startswith("/") or " " in x)]


class Fake:
    """`run` for the tests: `--version` from `versions`, `git worktree list` from `lanes`, deploy.py and launches
    recorded; `on_launch` may change the folder as a setup chat would."""
    shut = 0

    def __init__(self, folder, versions=("opencode", "claude"), lanes=(), on_launch=None, deploy_rc=0, procs=()):
        self.folder, self.versions, self.lanes = folder, set(versions), list(lanes)
        self.procs = list(procs)  # one list of (pid, command line) per process listing; the last one repeats
        self.on_launch, self.deploy_rc, self.deploys, self.launches, self.cwds = on_launch, deploy_rc, [], [], []

    def __call__(self, cmd, cwd=None, capture=True):
        done = lambda rc=0, out="": subprocess.CompletedProcess(cmd, rc, out, "")
        if cmd[1:] == ["--version"]:
            if cmd[0] not in self.versions:
                raise FileNotFoundError(cmd[0])
            return done(0, f"{cmd[0]} 9.9.9\n")
        if cmd[0] in ("powershell", "ps"):
            rows = self.procs.pop(0) if len(self.procs) > 1 else (self.procs or [[]])[0]
            return done(0, "\n".join(r if isinstance(r, str) else f"{r[0]}\t{r[1] if len(r) == 3 else 1}\t{r[-1]}"
                                     for r in rows))  # (pid, cmd), (pid, ppid, cmd) or a raw line
        if cmd[0] == "git":  # paths with `/`, as real git prints them on every OS
            rows = [f"worktree {self.folder.as_posix()}", "branch refs/heads/main", ""]
            for path, branch in self.lanes:
                rows += [f"worktree {Path(path).as_posix()}", f"branch refs/heads/{branch}", ""]
            return done(0, "\n".join(rows))
        if "owner" in cmd:  # `kit owner open <project>`: 0, a program may start there
            self.asked = cmd[cmd.index("owner"):]
            return done(self.shut)
        if str(cli.DEPLOY) in cmd:
            self.deploys.append(cmd[cmd.index(str(cli.DEPLOY)) + 1:])
            if getattr(self, "real", False):  # RealDeploy: deploy.py itself runs
                return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
            return done(self.deploy_rc, "deployed\n")
        self.launches.append(cmd)
        self.cwds.append(cwd)
        if self.on_launch:
            self.on_launch(cmd)
        return done()


def write(folder, rel, text=""):
    p = Path(folder) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def deploy_kit(folder, envs=("opencode",)):
    """A deployed team project: the record, the lane brief, the agents and commands of each env in `envs`."""
    write(folder, "tools/work/kit.json", json.dumps({"version": cli.kit_version(), "answers": {}}))
    write(folder, "docs/workflow/lane-brief.md")
    for env in envs:
        agents, commands, context = cli.LAYOUT[env]
        for role in ("coordinator", "builder"):
            if agents:
                write(folder, f"{agents}/{role}.md")
            write(folder, f"{commands}/{role}.md")
        write(folder, context)


def lane(folder, name, when):
    """A worktree whose `.git` file was written at `when` (the lane's start)."""
    path = Path(folder) / "wt" / name
    write(path, ".git", "gitdir: x")
    os.utime(path / ".git", (when.timestamp(), when.timestamp()))
    return str(path), name


class Base(unittest.TestCase):
    his = True  # the projects here are the owner's own, opened before; `Strangers` has the others

    def setUp(self):
        if self.his:
            before = mock.patch.object(cli, "stranger", lambda *a: 0)
            before.start()
            self.addCleanup(before.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        quiet = mock.patch.object(cli, "update_notice", lambda: None)  # kit_update has its own tests
        quiet.start()
        self.addCleanup(quiet.stop)
        own = tempfile.TemporaryDirectory()  # the home that holds the project list: never the machine's
        self.addCleanup(own.cleanup)
        self.home = Path(own.name).resolve()
        home = mock.patch.object(Path, "home", return_value=self.home)
        home.start()
        self.addCleanup(home.stop)

    def go(self, fake, fn, *args):
        out = io.StringIO()
        with mock.patch.object(cli, "run", fake), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(out):
            rc = fn(*args)
        return rc, out.getvalue()

    def seat(self):
        return json.loads((self.folder / cli.SEAT).read_text(encoding="utf-8"))


class Strangers(Base):
    """A project that only looks like one of the older kit: `{}` in one file is enough for that, and there is no wall in it."""
    his = False

    def go(self, *argv, says="", env="opencode"):
        """(exit code, was it asked, what ran but the look for the tool's version)"""
        fake, out, ran = Fake(self.folder, versions=cli.ENVS), io.StringIO(), []

        def run(cmd, *how, **more):
            if cmd[1:] != ["--version"]:
                ran.append(cmd)
            return fake(cmd, *how, **more)
        with mock.patch.object(cli, "run", run), mock.patch.object(cli.pathlib.Path, "cwd", return_value=self.folder), mock.patch.object(cli, "interactive", lambda: False), \
                mock.patch("sys.stdin", io.StringIO(says)), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = cli.main(list(argv))
        return rc, "Open it? [y/N]" in out.getvalue(), ran

    def test_nothing_starts_before_the_yes_and_it_is_asked_once(self):
        for argv in (), ("--env", "opencode"), ("switch", "claude"), ("status",):
            for file in ("tools/work/roles.json", "tools/work/kit.json", None):
                if file is None and argv[:1] != ("--env",):
                    continue  # without a kit: `set_up`, which asks by itself
                with self.subTest(argv=argv, file=file):
                    shutil.rmtree(self.folder / "tools", ignore_errors=True)
                    (self.home / ".vibecode-projects.json").unlink(missing_ok=True)
                    write(self.folder, "opencode.json", "{}")
                    if file:
                        write(self.folder, file, "{}")
                    for says in "", "n\n", "\n":
                        self.assertEqual(self.go(*argv, says=says), (1, True, []))
                    self.assertTrue(self.go(*argv, says="y\n")[1])
                    self.assertFalse(self.go(*argv)[1], "once")

    def test_a_project_opened_behind_the_wall_is_asked_about_when_the_wall_is_gone(self):
        """One pull can make `.vibecode` a file and bring a look-alike of the older kit. The start behind the wall was no yes to that."""
        write(self.folder, ".vibecode/tools/kit/manifest.json", "{}")
        with mock.patch.object(cli, "setup_new", return_value=mock.Mock(opens=lambda *a: 0, unfinished=lambda *a: False)):
            self.assertEqual(self.go()[:2], (0, False))
        self.assertEqual([*cli.projects().listed()], [str(self.folder)])  # the menu still has it
        cli.projects().remember(self.home)  # another start keeps what the list says of this one
        shutil.rmtree(self.folder / ".vibecode")
        write(self.folder, ".vibecode", "x")
        write(self.folder, "tools/work/roles.json", "{}")
        self.assertEqual(self.go(says="n\n"), (1, True, []))
        self.assertTrue(self.go(says="y\n")[1])
        self.assertFalse(self.go()[1], "once")

    def test_a_start_notes_each_listed_project_that_has_its_wall(self):
        """v3.0.0 wrote no note, so a pull could take the wall of one before its first start by this `vibecode`."""
        a, b, old, gone = (self.home / name for name in ("a", "b", "old", "gone"))
        for at in a, b:
            write(at, ".vibecode/tools/kit/manifest.json", "{}")
        write(old, "tools/work/roles.json", "{}")
        list_file = self.home / ".vibecode-projects.json"
        rows = [{"path": str(at), "used": used} for at, used in ((b, 900), (gone, 800), (old, 700), (a, 600))]
        list_file.write_text(json.dumps(rows), encoding="utf-8")
        cli.projects().remember(a, now=1000, wall=True)
        self.assertEqual(json.loads(list_file.read_text(encoding="utf-8")), [{**rows[3], "used": 1000, "wall": True}, {**rows[0], "wall": True}, *rows[1:3]])
        shutil.rmtree(b / ".vibecode")
        write(b, ".vibecode", "x")
        write(b, "tools/work/roles.json", "{}")
        for folder, says, want, words in ((b, "n\n", 1, True), (b, "y\n", 0, True), (b, "", 0, False), (old, "", 0, False)):
            with self.subTest(folder.name, says=says), contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(out), mock.patch("sys.stdin", io.StringIO(says)):
                self.assertEqual(cli.stranger(folder), want)
                self.assertEqual("The last start here was behind vibecode's wall, and `.vibecode` is gone now, maybe by a pull." in out.getvalue(), words)

    def test_a_listed_project_that_does_not_answer_holds_no_start(self):
        known, b, far, answer = cli.projects(), self.home / "b", self.home / "far", threading.Event()
        self.addCleanup(answer.set)
        write(b, ".vibecode/tools/kit/manifest.json", "{}")
        list_file = self.home / ".vibecode-projects.json"
        list_file.write_text(json.dumps([{"path": str(at), "used": 5} for at in (far, b)]), encoding="utf-8")
        look = known.core_home
        with mock.patch.object(known, "core_home", lambda at: answer.wait(9) if str(at) == str(far) else look(at)):
            began = time.monotonic()
            known.remember(self.folder, now=9)
            self.assertLess(time.monotonic() - began, known.LOOK_S + 1)
        self.assertEqual({r["path"]: r.get("wall") for r in json.loads(list_file.read_text(encoding="utf-8"))}, {str(self.folder): None, str(far): None, str(b): True})

    def test_a_folder_that_only_may_be_on_the_new_core_is_asked_about_too(self):
        """`kit owner open` lets tool servers and plug-ins pass, for the wall in the hidden folder denies them: here is none."""
        def circle():
            (self.folder / "tools/kit").mkdir(parents=True)
            (self.folder / "tools/kit/manifest.json").symlink_to("manifest.json")
        for name, make in ("a link in a circle", circle), ("a `.git` that leads nowhere", lambda: write(self.folder, ".git", "gitdir: nowhere\n")):
            with self.subTest(name):
                shutil.rmtree(self.folder / "tools", ignore_errors=True)
                try:
                    make()
                except OSError:  # not everyone may make a link everywhere
                    continue
                for says in "", "n\n":
                    self.assertEqual(self.go(says=says), (1, True, []))
                self.assertTrue(self.go(says="y\n")[1])
                (self.home / ".vibecode-projects.json").unlink(missing_ok=True)


class Pick(Base):
    def test_default_env(self):
        for seat, have, want in ((None, {"opencode": None, "claude": "2", "pi": None}, "claude"),
                                 (None, {"opencode": "1", "claude": "2", "pi": None}, "opencode"),
                                 ("pi", {"opencode": "1", "claude": None, "pi": None}, "pi")):
            with self.subTest(seat=seat, want=want):
                (self.folder / cli.SEAT).unlink(missing_ok=True)
                if seat:
                    write(self.folder, cli.SEAT, json.dumps({"env": seat}))
                self.assertEqual(cli.default_env(self.folder, have), want)

    def test_ask_env(self):
        have = {"opencode": "opencode 2.4.1", "claude": "2.1.317", "pi": None}
        for answer, want in (("", "claude"), ("1", "opencode"), ("CLAUDE", "claude"), ("pi", None), ("x", None),
                             ("7", None), ("²", None)):
            with self.subTest(answer=answer):
                out = io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                    got = cli.ask_env(have, "claude", ask=lambda _: answer)
                self.assertEqual(got, want)
                self.assertIn("missing: npm install -g @earendil-works/pi-coding-agent", out.getvalue())

    def test_version_of_runs_it(self):
        fake = Fake(self.folder, versions=("claude",))
        with mock.patch.object(cli, "run", fake):
            self.assertEqual((cli.version_of("claude"), cli.version_of("pi")), ("claude 9.9.9", None))

    def test_seat_default_and_bad_file(self):
        for text in (None, "{", '{"env": "vim"}', "[]"):
            with self.subTest(text=text):
                (self.folder / cli.SEAT).unlink(missing_ok=True)
                if text is not None:
                    write(self.folder, cli.SEAT, text)
                self.assertEqual(cli.read_seat(self.folder)["env"], "opencode")


class Project(Base):
    """Step 1, the project; `projects.py`'s own tests are in test_projects.py."""

    def setUp(self):
        super().setUp()
        self.addCleanup(os.chdir, os.getcwd())  # before the temp folder goes
        self.app, self.web, self.new = (self.folder / n for n in ("my-app", "web-shop", "new-thing"))
        for folder, env in ((self.app, "opencode"), (self.web, "claude")):
            deploy_kit(folder, cli.ENVS)
            write(folder, cli.SEAT, json.dumps({"env": env}))
        self.new.mkdir()
        self.set_up, self.shut = mock.Mock(return_value=0), 0
        new = mock.patch.object(cli, "setup_new", lambda: mock.Mock(set_up=self.set_up, unfinished=lambda *a: False, opens=lambda *a: self.shut))
        new.start()
        self.addCleanup(new.stop)

    def main(self, folder, argv=(), typed="", terminal=True):
        """`vibecode <argv>` typed in `folder`; an unexpected question finds no answer and raises."""
        os.chdir(folder)
        fake = Fake(folder, versions=cli.ENVS)
        with mock.patch.object(cli, "interactive", lambda: terminal), mock.patch("sys.stdin", io.StringIO(typed)), \
                mock.patch.dict(os.environ, {"PWD": str(folder)}):
            rc, out = self.go(fake, cli.main, list(argv))
            self.pwd = os.environ["PWD"]
        return rc, out, fake

    def test_ask_project(self):
        row = lambda name, path, base=True, here=False, reachable=True: {
            "name": name, "path": path, "kit": "new vibecode" if name == "app" else "old vibecode", "branch": "main",
            "env": "pi", "used": None, "here": here, "base": base,
            "reachable": reachable}
        nas, new = row("nas", "/n/nas", reachable=False), row("new", "/b/new", False, True)
        rows = [row("app", "/a/app"), row("web", "/a/web"), row("web", "/b/web"), new, row("2", "/a/2"),
                row("9", "/a/9"), nas]
        for answer, want in (("", "/a/app"), ("2", "/a/web"), ("APP", "/a/app"), ("4", "/b/new"), ("new", None),
                             ("web", None), ("8", None), ("0", None), ("ap", None),
                             ("9", None), ("5", "/a/2"),  # a number is a row's, never a name
                             ("7", None), ("nas", None)):  # not reachable
            with self.subTest(answer=answer):
                out = io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                    got = cli.ask_project(rows, ask=lambda _: answer)
                self.assertEqual(got, want and Path(want))
                self.assertIn("  1. app  new vibecode  main  pi  -  /a/app\n", out.getvalue())
                self.assertIn("  4. no vibecode yet: set it up here  /b/new  (this folder)\n", out.getvalue())
                self.assertIn("  7. nas  not reachable  /n/nas\n", out.getvalue())
        cut, late = row("others in dev", "/dev", reachable=False), row("app", "/a/app", None, True)
        for rows, answer, want, said in (
                ([nas, new], "", None, "nothing picked: type a number"),  # Enter: no install
                ([nas, new], "new", None, "no project 'new': to set vibecode up in /b/new, type 2"),
                ([cut, new], "1", None, "the look into /dev was cut: "),
                ([late, nas], "", None, "nothing picked: type a number"),
                ([late, nas], "1", Path("/a/app"), "  1. app  slow, not read yet  /a/app  (this folder)\n")):
            with self.subTest(answer=answer, first=rows[0]["name"]):
                out, asked = io.StringIO(), []
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                    got = cli.ask_project(rows, ask=lambda q: asked.append(q) or answer)
                self.assertEqual((got, asked), (want, ["Pick 1-2 or a name: "]))
                self.assertIn(said, out.getvalue())
                self.assertNotIn("/dev is not reachable", out.getvalue())

    def test_the_picked_project_is_where_everything_runs(self):
        for env in cli.ENVS:
            with self.subTest(env=env):
                write(self.web, cli.SEAT, json.dumps({"env": env}))
                rc, out, fake = self.main(self.app, typed="web-shop\n")
                self.assertEqual(rc, 0, out)
                self.assertNotIn("Which environment", out)
                self.assertEqual([d[:2] for d in fake.deploys], [["upgrade", str(self.web)]])
                self.assertEqual((fake.launches[0][0], fake.cwds), ("opencode", [str(self.web)]))  # also when it ran in another
                self.assertEqual((os.getcwd(), self.pwd), (str(self.web), str(self.web)))
                self.assertNotIn(str(self.app), " ".join(fake.launches[0]))
        self.assertEqual(list(cli.projects().listed(self.home)), [str(self.web)])

    def test_enter_is_this_folder_or_never_an_install(self):
        for folder, typed, want, deploy in ((self.app, "\n\n", self.app, "upgrade"),
                                            (self.new, "1\n\n", self.app, "upgrade"),
                                            (self.new, "\n\n", self.web, "upgrade"),  # the last used one
                                            (self.new, "3\n\n", self.new, "")):  # the new core, by setup_new.py
            with self.subTest(folder=folder.name, typed=typed):
                (self.home / cli.projects().LIST).unlink(missing_ok=True)
                cli.projects().remember(self.web, now=4e9)
                if typed == "1\n\n":
                    cli.projects().remember(self.app, now=5e9)
                rc, out, fake = self.main(folder, typed=typed)
                self.assertEqual((rc, [d[:2] for d in fake.deploys], fake.cwds),
                                 (0, [[deploy, str(want)]] if deploy else [], [str(want)]), out)
                self.assertEqual([c.args[1] for c in self.set_up.call_args_list], [] if deploy else [self.new])

    def test_a_dead_host_in_the_list_makes_enter_no_install(self):
        dead = [self.folder / f"nas{i}" / "far" for i in range(2)]
        for i, folder in enumerate(dead):
            cli.projects().remember(folder, now=5e9 + i)
        answer, real = threading.Event(), cli.deployed
        self.addCleanup(answer.set)
        with mock.patch.object(cli, "deployed", lambda f: answer.wait(3) if f in dead else real(f)):
            rc, out, fake = self.main(self.new, typed="web-shop\n\n")
            self.assertIn("not reachable", out)
            self.assertEqual((rc, [d[0] for d in fake.deploys], fake.cwds), (0, ["upgrade"], [str(self.web)]), out)

    def test_a_slow_folder_never_makes_enter_another_project(self):
        real = cli.deployed
        for typed, rc_want, cwds in (("\n", 1, []), ("1\n\n", 0, [str(self.app)])):
            with self.subTest(typed=typed), mock.patch.object(
                    cli, "deployed", lambda f: time.sleep(1.5 * (f == self.app)) or real(f)):
                rc, out, fake = self.main(self.app, typed=typed)
                self.assertEqual((rc, fake.cwds, [d[:2] for d in fake.deploys]),
                                 (rc_want, cwds, [["upgrade", c] for c in cwds]), out)

    def test_a_wrong_pick_starts_nothing(self):
        rc, out, fake = self.main(self.new, typed="web-shp\n")
        self.assertEqual((rc, fake.deploys, fake.launches), (1, [], []))
        self.assertIn("no project 'web-shp'", out)

    def test_no_question(self):
        alone = self.folder / "far" / "alone"
        alone.mkdir(parents=True)
        for folder, argv, typed, terminal in ((alone, [], "\n", True),  # before a start lists another project
                                              (self.app, ["--env", "opencode"], "", True), (self.app, [], "\n", False),
                                              (self.app, ["status"], "", True)):
            with self.subTest(argv=argv, terminal=terminal, folder=folder.name):
                rc, out, fake = self.main(folder, argv, typed, terminal)
                self.assertEqual((rc, set(fake.cwds)), (0, set() if argv == ["status"] else {str(folder)}), out)
                self.assertNotIn("Which project?", out)
                self.assertNotIn("Which environment", out)
                self.assertEqual(self.set_up.call_count, 1)

    def test_the_older_kit_by_its_flag_and_a_refused_set_up(self):
        rc, out, fake = self.main(self.new, ["--env", "opencode"])
        self.assertEqual(([d[:2] for d in fake.deploys], self.set_up.call_count), ([["--install", str(self.new)]], 0), out)
        self.set_up.return_value = 1
        rc, out, fake = self.main(self.new, typed="3\n")
        self.assertEqual((rc, fake.deploys, fake.launches), (1, [], []), out)
        self.set_up.return_value, self.shut = 0, 1  # set up, then the owner says no to settings that lie above the new folder
        rc, out, fake = self.main(self.new, typed="3\n")
        self.assertEqual((rc, fake.launches), (1, []), out)

    def test_a_light_card_is_told_of_between_the_set_up_and_the_chat(self):
        """`vibecode light --grow` runs then, and only then: not without a card of the kit, not after a refused set-up."""
        real, card = cli.module, self.new / ".opencode/skills/this-project/SKILL.md"
        for name, text, ends, grown in (("no card", "", 0, 0), ("his own", "---\nname: this-project\n---\nmine\n", 0, 0),
                                        ("a card", '---\nmetadata:\n  vibecode/scale: "light"\n---\nx\n', 0, 1), ("refused", None, 1, 0)):
            with self.subTest(name):
                if text:
                    write(self.new, card.relative_to(self.new), text)
                self.set_up.return_value, steps = ends, []
                self.set_up.side_effect = lambda *a: steps.append("set up") or mock.DEFAULT

                def module(path):
                    mod = real(path)
                    if path.name == "light.py":
                        mod.main = lambda argv: steps.append(argv) or 1  # what it says does not keep the chat shut
                    return mod
                with mock.patch.object(cli, "module", module):
                    rc, out, fake = self.main(self.new, typed="3\n")
                self.assertEqual((rc, steps, fake.cwds), (ends, ["set up"] + [[str(self.new), "--grow"]] * grown, [str(self.new)] * (not ends)), out)

    def test_a_cut_set_up_is_finished_before_the_chat_opens(self):
        write(self.new, "tools/kit/manifest.json", "{}")
        cut = mock.Mock(unfinished=lambda *a: True, release=lambda run: "refs/tags/v3", opens=lambda *a: 0)
        for ends, cwds in ((0, [str(self.new)]), (1, [])):  # not finished: its words stay on the screen
            cut.write.return_value = ends
            with self.subTest(ends=ends), mock.patch.object(cli, "setup_new", lambda: cut):
                rc, out, fake = self.main(self.new, typed="\n\n")
                self.assertEqual((rc, cut.write.call_args.args[1:], fake.cwds), (ends, (self.new, "refs/tags/v3"), cwds), out)


class Stack(list):
    """Patches started one by one and stopped together, last first."""

    def __enter__(self):
        return self

    def on(self, patch):
        patch.start()
        self.append(patch)

    def __exit__(self, *exc):
        for patch in reversed(self):
            patch.stop()


class Terminal(io.StringIO):
    encoding = "utf-8"

    def isatty(self):
        return True


class Picture(Base):
    """The start screen (start_art.py) in place of the plain question, and when it keeps out of the way."""

    WHICH = [  # argv, a terminal, more env, window, what breaks, (picture, menu on it, plain questions)
        ([], True, {}, (120, 30), "", (1, 1, 0)),
        (["--new"], True, {}, (80, 24), "", (1, 1, 0)),
        (["--env", "opencode"], True, {}, (120, 30), "", (0, 0, 0)),
        (["--help"], True, {}, (120, 30), "", (0, 0, 0)),
        (["status"], True, {}, (120, 30), "", (0, 0, 0)),
        ([], False, {}, (120, 30), "", (0, 0, 0)),  # nobody to ask: this folder, in OpenCode
        ([], True, {"VIBECODE_ART": "0"}, (120, 30), "", (0, 0, 1)),
        ([], True, {"NO_COLOR": "1"}, (120, 30), "", (0, 0, 1)),
        ([], True, {"CI": "true"}, (120, 30), "", (0, 0, 1)),
        ([], True, {"TERM": "dumb"}, (120, 30), "", (0, 0, 1)),
        ([], True, {}, (59, 30), "", (0, 0, 1)),
        ([], True, {}, (120, 10), "", (0, 0, 1)),
        ([], True, {}, (120, 30), "start_art", (0, 0, 1)),  # the module does not load
        ([], True, {}, (120, 30), "body", (0, 0, 1)),
        ([], True, {}, (120, 30), "enable_ansi", (0, 0, 1)),  # a console that takes no escapes
        ([], True, {}, (120, 30), "project_menu", (1, 0, 1)),
        ([], True, {}, (120, 30), "cli_menu", (1, 1, 0)),  # which tool is no question any more
    ]
    KEYS = [  # keys, exit code (None: Ctrl+C raises), (project, CLI) started
        (["enter"], 0, ("app", "opencode")),
        (["down", "enter"], 0, ("web", "opencode")),  # it was set up in Claude Code: OpenCode takes over
        (["2", "enter"], 0, ("web", "opencode")),  # a number only moves the bar
        (["2", "esc"], 1, None),
        (["esc"], 1, None), (["q"], 1, None), (["down", "esc"], 1, None), (["down", "q"], 1, None),
        ([EOFError], 1, None), ([KeyboardInterrupt], None, None), (["down", KeyboardInterrupt], None, None),
    ]

    def setUp(self):
        super().setUp()
        self.addCleanup(os.chdir, os.getcwd())
        self.app, self.web = self.folder / "my-app", self.folder / "web-shop"
        for folder, env in ((self.app, "opencode"), (self.web, "claude")):
            deploy_kit(folder, cli.ENVS)
            write(folder, cli.SEAT, json.dumps({"env": env}))

    def start(self, keys, argv=(), terminal=True, env=(), window=(120, 30), broken=""):
        """`vibecode <argv>` in my-app: (exit code, output, the fake, console modes taken less those given back)."""
        os.chdir(self.app)
        art = cli.start_art()
        fake, out, modes = Fake(self.app, versions=cli.ENVS), Terminal(), []

        def press():
            key = keys.pop(0)
            if isinstance(key, type):
                raise key
            return key

        def take(stream):
            modes.append(1)
            return lambda: modes.append(-1)

        def fail(*args, **kwargs):
            raise RuntimeError(broken)

        patches = [mock.patch.object(cli, "run", fake), mock.patch.object(cli, "interactive", lambda: terminal),
                   mock.patch.object(cli, "start_art", fail if broken == "start_art" else lambda: art),
                   mock.patch.object(art, "pressed", press), mock.patch.object(art, "real_console", lambda: True),
                   mock.patch.object(art, "drop_typed", lambda: None),
                   mock.patch.object(art, "enable_ansi", take), mock.patch("sys.stdin", Terminal("\n\n")),
                   mock.patch.object(shutil, "get_terminal_size", lambda *a: os.terminal_size(window)),
                   mock.patch.dict(os.environ)]
        if broken and broken != "start_art":
            patches.append(mock.patch.object(art, broken, (lambda s: None) if broken == "enable_ansi" else fail))
        with Stack() as stack, contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            for patch in patches:
                stack.on(patch)
            for name in ("VIBECODE_ART", "NO_COLOR", "CI", "TERM"):
                os.environ.pop(name, None)
            os.environ.update(env)
            try:
                rc = cli.main(list(argv))
            except KeyboardInterrupt:
                rc = None
            except SystemExit as e:
                rc = e.code
        return rc, out.getvalue(), fake, sum(modes)

    def test_a_new_core_project_picked_on_the_menu(self):
        write(self.web, "tools/kit/manifest.json", "{}")
        rc, out, fake, left = self.start(["down", "enter", "enter"])
        self.assertEqual((rc, fake.launches, fake.cwds, fake.deploys, left),
                         (0, [["opencode", str(self.web)]], [str(self.web)], [], 0), out[-2000:])

    def test_which_start_draws_the_screen(self):
        for argv, terminal, env, window, broken, want in self.WHICH:
            with self.subTest(argv=argv, terminal=terminal, env=env, window=window, broken=broken):
                rc, out, fake, left = self.start(["enter", "enter"], argv, terminal, env, window, broken)
                got = ("\u2580" in out, "SELECT YOUR " in out, "Which " in out)
                self.assertEqual((rc, got, left), (0, tuple(map(bool, want)), 0), out[-2000:])
                self.assertEqual(len(fake.launches), 0 if argv[:1] in (["--help"], ["status"]) else 1)

    def test_the_keys_of_the_menu(self):
        folders = {"app": str(self.app), "web": str(self.web)}
        for keys, want, started in self.KEYS:
            with self.subTest(keys=keys):
                (self.home / cli.projects().LIST).unlink(missing_ok=True)
                rc, out, fake, left = self.start(list(keys))
                self.assertEqual((rc, [(c, x[0]) for c, x in zip(fake.cwds, fake.launches)], left),
                                 (want, [(folders[started[0]], started[1])] if started else [], 0), out[-2000:])


class Lines(Base):
    def test_deploy_cmd(self):
        f = self.folder
        for env, upgrade, tail in (("opencode", False, ["--install", str(f)]),
                                   ("opencode", True, ["upgrade", str(f), "--apply"]),
                                   ("claude", False, ["--install", str(f), "--env", "claude"]),
                                   ("pi", True, ["upgrade", str(f), "--apply"])):  # the record keeps the env
            with self.subTest(env=env, upgrade=upgrade):
                cmd = cli.deploy_cmd(f, env, upgrade)
                self.assertEqual(cmd[cmd.index(str(cli.DEPLOY)) + 1:], tail)

    def test_launch_cmd(self):
        f = self.folder
        write(f, ".claude/agents/coordinator.md")
        write(f, ".pi/prompts/coordinator.md")
        cases = (("claude", "/coordinator", "", "sid", ["claude", "--agent", "coordinator", "--session-id", "sid"],
                  "idle as coordinator; pick the model (/model), then type: /coordinator"),
                 ("claude", "/vibecode", "", "", ["claude"], "idle as default"),
                 ("claude", "/coordinator", "Then read it.", "", ["claude", "--agent", "coordinator"],
                  "type: /coordinator Then read it."),
                 ("opencode", "/coordinator", "", "", ["opencode", str(f)],
                  "press Tab to the `coordinator` agent, pick the model (/models)"),
                 ("opencode", "/vibecode", "", "", ["opencode", str(f)],
                  "OpenCode: idle; pick the model (/models), then type: /vibecode"),
                 ("pi", "/coordinator", "Then read it.", "", ["pi", "--approve"],
                  "pi: idle; pick the model (/model), then type: /coordinator Then read it."),
                 # pi's setup chat: its extension puts `/vibecode` in the editor on the setup model; Enter starts it
                 ("pi", "/vibecode", "", "", ["pi", "--approve", "--provider", "claude-agent", "--model", "sonnet"],
                  "pi: the setup chat on sonnet; press Enter (or type your idea)"))
        for env, command, prompt, sid, argv, line in cases:
            with self.subTest(env=env, command=command):
                got, said = cli.launch_cmd(env, f, command, prompt, sid)
                self.assertEqual(got, argv)
                self.assertIn(line, said)

    def test_no_chat_opens_with_a_prompt(self):
        """The owner picks the model before anything is sent (2026-12-17): no argv the CLI builds holds a prompt."""
        f = self.folder
        deploy_kit(f, ("opencode", "claude", "pi"))
        for env in cli.ENVS:
            for command in ("/vibecode", "/coordinator", "/product"):
                for prompt in ("", cli.first_prompt()):
                    with self.subTest(env=env, command=command, prompt=bool(prompt)):
                        argv, said = cli.launch_cmd(env, f, command, prompt, "sid")
                        self.assertEqual(typed(argv, f), [])
                        self.assertIn("press Enter" if (env, command) == ("pi", "/vibecode") else f"then type: {command}",
                                      said)
            with self.subTest(env=env, resume=True):
                self.assertEqual(typed(cli.resume_cmd(env, f, "sid")[0], f), [])

    def test_resume_cmd(self):
        f = self.folder
        for env, argv in (("claude", ["claude", "--resume", "sid"]), ("pi", ["pi", "--approve", "-c"]),
                          ("opencode", ["opencode", str(f), "--continue"])):
            with self.subTest(env=env):
                self.assertEqual(cli.resume_cmd(env, f, "sid")[0], argv)

    def test_hop(self):
        self.assertEqual(cli.hop(self.folder), "/product")
        write(self.folder, "docs/workflow/lane-brief.md")
        self.assertEqual(cli.hop(self.folder), "/coordinator")
        (self.folder / "docs/workflow/lane-brief.md").unlink()
        self.assertEqual(cli.hop(self.folder, "pi"), "/coordinator")  # solo too: the owner 2026-12-18


class Start(Base):
    def test_fresh_folder_installs_runs_setup_then_the_coordinator(self):
        def setup_chat(cmd):
            if len(fake.launches) == 1:
                deploy_kit(self.folder, ("claude",))
        fake = Fake(self.folder, on_launch=setup_chat)
        rc, out = self.go(fake, cli.start, self.folder, "claude")
        self.assertEqual(rc, 0, out)
        self.assertEqual(fake.deploys, [["--install", str(self.folder), "--env", "claude"]])
        seat = self.seat()
        self.assertEqual(fake.launches, [["claude"], ["claude", "--agent", "coordinator", "--session-id",
                                                      seat["session"]]])
        self.assertEqual((seat["env"], seat["lane_host"]), ("claude", ""))
        self.assertIn("then type: /vibecode", out)
        self.assertIn("then type: /coordinator", out)
        self.assertFalse((self.folder / cli.HANDOVER).exists())

    def test_pi_setup_deployed_elsewhere_goes_on_there_as_a_fork(self):
        """review3 N6, the owner's try 2026-12-18: `vibecode` in his home folder, the setup deployed into another
        folder and the chat stayed home (no `hop`). Its extension hands {target, session} to `$VIBECODE_HANDOFF` and
        exits; the CLI forks that session into the target (pi 1.10.0 `--fork`): the same chat, now the coordinator."""
        start, target = self.folder / "home", self.folder / "proj"
        start.mkdir()

        def setup_chat(cmd):
            if len(fake.launches) == 1:
                deploy_kit(target, ("pi",))
                Path(os.environ["VIBECODE_HANDOFF"]).write_text(
                    json.dumps({"target": str(target), "session": "S.jsonl"}), encoding="utf-8")
        fake = Fake(start, versions=("pi",), on_launch=setup_chat)
        rc, out = self.go(fake, cli.start, start, "pi")
        self.assertEqual(rc, 0, out)
        self.assertEqual(fake.launches[1:], [["pi", "--approve", "--fork", "S.jsonl"]])
        self.assertEqual(fake.cwds, [str(start), str(target)])
        self.assertEqual(json.loads((target / cli.SEAT).read_text(encoding="utf-8"))["env"], "pi")
        self.assertFalse((start / cli.SEAT).exists())
        self.assertIn(f"pi: the setup deployed into {target}; the same chat goes on there", out)
        self.assertNotIn("VIBECODE_HANDOFF", os.environ)

    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_pi_setup_extension_moves_to_the_target_and_leaves_no_setup_file(self):
        """review3 N6: the setup's half of the move (pi-setup/index.ts), on node with a stub pi."""
        start, target, handoff = self.folder / "home", self.folder / "proj", self.folder / "handoff.json"
        ext = start / ".pi/extensions/vibecode-setup"
        ext.mkdir(parents=True)
        shutil.copy(cli.where.OLD / "pi-setup/index.ts", ext / "index.ts")
        write(ext, "claude-sub.ts", "export default () => {}\n")  # the kit's needs pi's packages
        write(start, ".pi/prompts/vibecode.md", "x")
        write(start, ".pi/agent/settings.json", "{}")  # a home folder's pi data: kept
        write(start, ".pi/vibecode-target", f"{target}\n")  # deploy.py's line for this setup
        write(target, "tools/work/kit.json", "{}")
        script = """const m = await import(new URL("file:///" + process.argv[1].replace(/\\\\/g, "/")).href)
const h = {}, sent = []
let down = 0
m.default({ on: (n, f) => (h[n] = f), registerCommand: () => {}, sendUserMessage: (t) => sent.push(t) })
const ctx = { cwd: process.cwd(), hasUI: true, ui: { notify: () => {}, setEditorText: () => {} }, shutdown: () => down++,
  sessionManager: { getEntries: () => [], getSessionFile: () => "S.jsonl" } }
await h.agent_settled({}, ctx)
console.log(JSON.stringify({ down, sent, setup: process.env.VIBECODE_SETUP }))"""
        strip = "--experimental-strip-types"  # a node older than 22.18 runs no .ts file without it
        done = subprocess.run(["node", strip, "--input-type=module", "-e", script, str(ext / "index.ts")], cwd=start,
                              env={**os.environ, "VIBECODE_HANDOFF": str(handoff)}, capture_output=True, text=True,
                              encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        got = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertEqual((got["down"], got["sent"]), (1, []), got)
        self.assertEqual(Path(got["setup"]).resolve(), start)
        self.assertEqual(json.loads(handoff.read_text(encoding="utf-8")), {"target": str(target), "session": "S.jsonl"})
        self.assertEqual((target / ".pi/vibecode-hop").read_text(encoding="utf-8"), "/coordinator\n")
        for gone in (".pi/prompts/vibecode.md", ".pi/extensions/vibecode-setup", ".pi/vibecode-target"):
            self.assertFalse((start / gone).exists(), gone)
        self.assertTrue((start / ".pi/agent/settings.json").is_file())

    def test_setup_left_unfinished_opens_no_coordinator(self):
        fake = Fake(self.folder)
        rc, out = self.go(fake, cli.start, self.folder, "opencode")
        self.assertEqual((rc, len(fake.launches)), (0, 1), out)
        self.assertIn("run `vibecode --env opencode` here again", out)

    def test_failed_install_stops(self):
        fake = Fake(self.folder, deploy_rc=2)
        rc, _ = self.go(fake, cli.start, self.folder, "opencode")
        self.assertEqual((rc, fake.launches), (2, []))

    def test_deployed_folder_upgrades_and_keeps_the_seat(self):
        deploy_kit(self.folder)
        fake = Fake(self.folder, deploy_rc=1)
        rc, out = self.go(fake, cli.start, self.folder, "opencode")
        self.assertEqual(fake.deploys, [["upgrade", str(self.folder), "--apply"]])
        self.assertIn("WARN the upgrade stopped (exit 1)", out)
        self.assertEqual(fake.launches, [["opencode", str(self.folder)]])
        self.assertEqual(self.seat()["env"], "opencode")
        self.assertFalse((self.folder / cli.HANDOVER).exists())

    def test_the_start_applies_within_the_kits_major_and_only_plans_across_one(self):
        """The record's version against the kit's (3.1.0 here): another major or no version runs deploy.py's plan
        (no `--apply`) and prints the line that applies it; no readable record runs nothing and prints that line with
        `<answers.json>`. The chat opens either way and the project's files stay as they were."""
        for i, (record, deploys) in enumerate((('{"version": "3.0.0", "answers": {}}', ["--apply"]),
                                               ('{"version": "2.3.0", "answers": {}}', []),
                                               ('{"version": "4.0.0", "answers": {}}', []), ('{"answers": {}}', []),
                                               ('{"version": "3.0.0"}', None), ("{", None), ("{}", None),
                                               (None, None))):
            with self.subTest(record=record):
                f = self.folder / str(i)
                deploy_kit(f)
                write(f, "tools/work/roles.json", "{}")  # still deployed with no record
                (f / cli.RECORD).unlink()
                if record is not None:
                    write(f, cli.RECORD, record)
                files = lambda: {p: p.read_bytes() for p in f.rglob("*") if p.is_file() and ".work" not in p.parts}
                before, fake = files(), Fake(f)
                with mock.patch.object(cli, "kit_version", lambda: "3.1.0"):
                    rc, out = self.go(fake, cli.start, f, "opencode")
                apply = cli.deploy_cmd(f, "opencode", upgrade=True)
                if deploys is None:
                    apply.insert(-1, "<answers.json>")
                self.assertEqual(fake.deploys, [] if deploys is None else [["upgrade", str(f)] + deploys], out)
                self.assertEqual((rc, fake.launches, files() == before), (0, [["opencode", str(f)]], True), out)
                stops = deploys != ["--apply"]
                self.assertEqual(("STOP " in out, "3.1.0" in out, cli.shown(apply) in out), (stops,) * 3, out)

    def test_deployed_folder_resumes_the_seats_chat(self):
        f = self.folder
        deploy_kit(f, ("opencode", "claude"))
        home = f / "claude-home"
        chat = home / "projects" / cli.re.sub(r"[^A-Za-z0-9]", "-", str(f)) / "s1.jsonl"
        for env, kept, new, want in (("claude", True, False, ["claude", "--resume", "s1"]),
                                     ("claude", False, False, None), ("claude", True, True, None),
                                     ("opencode", True, False, ["opencode", str(f), "--continue"]),
                                     ("opencode", True, True, ["opencode", str(f)])):
            with self.subTest(env=env, kept=kept, new=new):
                write(f, cli.SEAT, json.dumps({"env": env, "session": "s1", "since": SINCE}))
                chat.unlink(missing_ok=True)
                if kept:
                    write(chat.parent, chat.name)
                fake = Fake(f)
                with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(home)}):
                    rc, out = self.go(fake, cli.start, f, env, input, new)
                fresh = ["claude", "--agent", "coordinator", "--session-id", self.seat()["session"]]
                self.assertEqual((rc, fake.launches), (0, [want or fresh]), out)
                self.assertEqual(self.seat()["session"] == "s1", kept and not new)

    def test_deployed_folder_another_env_is_a_switch(self):
        deploy_kit(self.folder, ("opencode", "claude"))
        fake = Fake(self.folder)
        rc, out = self.go(fake, cli.start, self.folder, "claude")
        self.assertEqual(fake.deploys, [["upgrade", str(self.folder), "--apply"]])
        self.assertTrue((self.folder / cli.HANDOVER).is_file(), out)
        self.assertEqual(self.seat()["env"], "claude")

    def test_missing_env(self):
        for flag, versions, want in (("pi", ("opencode",), "pi is missing (`pi --version` does not run); get it: npm install"),
                                     (None, ("claude", "pi"), "opencode is missing (`opencode --version` does not run); get it: https://opencode.ai/docs/")):
            with self.subTest(flag=flag):
                rc, out = self.go(Fake(self.folder, versions=versions), cli.start, self.folder, flag)
                self.assertEqual(rc, 1)
                self.assertIn(want, out)


class Switch(Base):
    def test_switch_writes_handover_and_seat(self):
        deploy_kit(self.folder, ("opencode", "claude"))
        since = datetime.datetime.fromisoformat(SINCE)
        write(self.folder, cli.SEAT, json.dumps({"env": "opencode", "session": "ses_old", "since": SINCE}))
        write(self.folder, cli.NOW, "## Start\nreads\n## State\n| Role | Session |\n| builder | ses_b |\n## Rules\nx\n")
        ledger = [f"line {i}" for i in range(30)] + ["📌 [gate] bug: red", "📌 [ask] waits on you: pick",
                                                     "📌 [gate] done"]
        write(self.folder, cli.LEDGER, "\n".join(ledger) + "\n")
        old = lane(self.folder, "lane-a", since + datetime.timedelta(hours=1))
        write(self.folder, ".work/lanes/a.json", json.dumps({"id": "a", "dir": old[0], "session": "ses_lane"}))
        rec = lane(self.folder, "lane-b", since + datetime.timedelta(hours=1))  # claude_lane.py started it as pi
        write(self.folder, ".work/lanes/b.json", json.dumps({"id": "b", "env": "pi", "dir": rec[0], "session": "ses_b"}))
        fake = Fake(self.folder, lanes=[old, rec])
        rc, out = self.go(fake, cli.switch, self.folder, "claude")
        self.assertEqual(rc, 0, out)
        seat = self.seat()
        self.assertEqual((seat["env"], seat["lane_host"]), ("claude", "opencode"))
        text = (self.folder / cli.HANDOVER).read_text(encoding="utf-8")
        for part in ("opencode to claude", "`ses_old`", "| `lane-a` |", "| opencode |", "| `ses_lane` |", "| builder | ses_b |",
                     "📌 [ask] waits on you: pick", "line 29", "line 13"):
            self.assertIn(part, text)
        for gone in ("line 12\n", "## Rules"):
            self.assertNotIn(gone, text)
        row_b = next(x for x in text.splitlines() if x.startswith("| `lane-b` |"))
        self.assertIn("| pi |", row_b)  # the record's env, not the seat's timing
        pins = text.split("## Open pins")[1].split("\n## ")[0]
        self.assertEqual(pins.strip(), "📌 [ask] waits on you: pick")  # the gate pin closed with `done`
        argv = fake.launches[-1]
        self.assertEqual(argv, ["claude", "--agent", "coordinator", "--session-id", seat["session"]])
        self.assertIn(f"then type: /coordinator Then read `{cli.HANDOVER.as_posix()}`", out)
        self.assertIn("opencode stays lane_host of the worktrees started in it", out)
        self.assertIn("open pins: 1 ", out)
        self.assertIn("WARN claude's start text (.claude/agents/coordinator.md, .claude/commands/coordinator.md,"
                      " CLAUDE.md) does not name .work/seat-handover.md", out)
        write(self.folder, ".claude/agents/coordinator.md", "At start, read .work/seat-handover.md when it is there.")
        write(self.folder, cli.SEAT, json.dumps({"env": "opencode"}))
        rc, out = self.go(Fake(self.folder), cli.switch, self.folder, "claude")
        self.assertNotIn("start text", out)

    def test_switch_with_no_lanes_leaves_no_lane_host(self):
        deploy_kit(self.folder, ("opencode", "claude"))
        rc, out = self.go(Fake(self.folder), cli.switch, self.folder, "claude")
        self.assertEqual((rc, self.seat()["lane_host"]), (0, ""), out)
        self.assertIn("none (no worktree)", (self.folder / cli.HANDOVER).read_text(encoding="utf-8"))

    def test_switch_back_keeps_older_lanes_with_their_host(self):
        deploy_kit(self.folder, ("opencode", "claude"))
        since = datetime.datetime.fromisoformat(SINCE)
        write(self.folder, cli.SEAT, json.dumps({"env": "claude", "since": SINCE, "lane_host": "opencode"}))
        lanes = [lane(self.folder, "old", since - datetime.timedelta(hours=1)),
                 lane(self.folder, "new", since + datetime.timedelta(hours=1))]
        rc, out = self.go(Fake(self.folder, lanes=lanes), cli.switch, self.folder, "opencode")
        self.assertEqual((rc, self.seat()["env"], self.seat()["lane_host"]), (0, "opencode", "claude"), out)
        text = (self.folder / cli.HANDOVER).read_text(encoding="utf-8")
        self.assertIn("| `old` |", text)
        self.assertRegex(text, r"\| `new` \| [^|]+ \| claude \|")

    def test_switch_cli_upgrades_first_and_warns_on_gaps(self):
        deploy_kit(self.folder, ("opencode",))
        fake = Fake(self.folder)
        with mock.patch.object(cli.pathlib.Path, "cwd", return_value=self.folder):
            rc, out = self.go(fake, cli.main, ["switch", "claude"])
        self.assertEqual(fake.deploys, [["upgrade", str(self.folder), "--apply"]])
        self.assertIn("WARN claude lacks 5: .claude/agents/builder.md", out)
        self.assertEqual(rc, 0)
        with mock.patch.object(cli.pathlib.Path, "cwd", return_value=self.folder):
            rc, out = self.go(fake, cli.main, ["switch", "claude"])
        self.assertEqual((rc, out.strip()), (0, "the seat is claude already"))


class RealDeploy(unittest.TestCase):
    """The stop through the real deploy.py and this kit's VERSION, in a scratch HOME: a project recorded 2.3.0, one
    with no readable record, a start and a switch; the printed line is run as printed, in this OS's shell."""
    ANSWERS = {"PROJECT": "demo", "SCALE": "team", "REVIEWERS": "all", "TESTS": "unit", "VAULT": False,
               "M_REVIEW": "top/model", "M_INTEG": "mid/model", "M_HELPER": "small/model"}

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        home = cls.tmp / "home"
        env = {k: v for k, v in os.environ.items() if not k.startswith("OPENCODE")}
        cls.env = mock.patch.dict(os.environ, dict(env, HOME=str(home), USERPROFILE=str(home),
                                                   XDG_CONFIG_HOME=str(home / ".config")), clear=True)
        cls.env.start()
        (cls.tmp / "a.json").write_text(json.dumps(cls.ANSWERS), encoding="utf-8")
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(cli.DEPLOY), str(cls.tmp / "fresh"),
                               str(cls.tmp / "a.json")], capture_output=True, text=True, encoding="utf-8")
        assert done.returncode == 0, done.stdout + done.stderr

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_across_the_major_nothing_changes_until_the_printed_line_runs(self):
        shell = ([shutil.which("pwsh") or "powershell", "-NoProfile", "-Command"] if os.name == "nt" else ["sh", "-c"])
        for i, (verb, env, record) in enumerate((("start", "opencode", "2.3.0"), ("switch", "opencode", "2.3.0"),
                                                 ("start", "claude", "2.3.0"), ("start", "opencode", None),
                                                 ("start", "opencode", "{"), ("start", "opencode", "{}"))):
            with self.subTest(verb=verb, env=env, record=record):
                p = self.tmp / f"it's a \u2019case\u2019 {i}"  # the printed line quotes the space and each quote
                shutil.copytree(self.tmp / "fresh", p)
                rec = json.loads((p / cli.RECORD).read_text(encoding="utf-8"))
                if record is None:
                    (p / cli.RECORD).unlink()
                else:
                    (p / cli.RECORD).write_text(json.dumps(dict(rec, version=record)) if record[0] != "{" else record,
                                                encoding="utf-8")
                (p / "AGENTS.md").unlink()  # one kit file behind, so the apply shows
                files = lambda: {f: f.read_bytes() for f in p.rglob("*") if f.is_file() and ".work" not in f.parts}
                before, fake = files(), Fake(p, versions=("opencode", "claude"))
                fake.real = True
                write(p, cli.SEAT, json.dumps({"env": "claude" if verb == "switch" else env}))
                out = io.StringIO()
                with mock.patch.object(cli, "stranger", lambda *a: 0), mock.patch.object(cli, "run", fake), mock.patch.object(cli, "update_notice", lambda: None), \
                        mock.patch.object(cli.pathlib.Path, "cwd", return_value=p), contextlib.redirect_stdout(out), \
                        contextlib.redirect_stderr(out):
                    rc = cli.main(["switch", env] if verb == "switch" else ["--env", env])
                lines = out.getvalue().splitlines()
                self.assertEqual((rc, files() == before, len(fake.launches)), (0, True, 1), out.getvalue())
                stop = next(n for n, line in enumerate(lines) if line.startswith("STOP "))
                line = lines[stop + 1].strip().replace("'<answers.json>'", "'" + str(self.tmp / "a.json") + "'")
                done = subprocess.run(shell + [line], capture_output=True, text=True, encoding="utf-8",
                                      errors="replace")
                self.assertEqual(done.returncode, 0, line + "\n" + done.stdout + done.stderr)
                got = json.loads((p / cli.RECORD).read_text(encoding="utf-8"))
                self.assertEqual((got["version"], (p / "AGENTS.md").is_file()), (cli.kit_version(), True), done.stdout)
                warn = [n for n, line in enumerate(lines) if line.startswith("WARN claude lacks ")]
                self.assertEqual(len(warn), int(env == "claude"), out.getvalue())
                if warn:  # deployed for OpenCode: the second line writes the env's files
                    (self.tmp / "e.json").write_text(json.dumps(dict(got["answers"], ENV=env)), encoding="utf-8")
                    line = lines[warn[0] + 2].strip().replace("'<answers.json>'", "'" + str(self.tmp / "e.json") + "'")
                    done = subprocess.run(shell + [line], capture_output=True, text=True, encoding="utf-8",
                                          errors="replace")
                    self.assertEqual((done.returncode, cli.lacks(p)[env]), (0, []), line + done.stdout + done.stderr)


def git(at, *args):
    """git with no settings of the machine's and no repository of the caller's."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.autocrlf=false", "-c", "maintenance.auto=false",
                           "-c", "protocol.file.allow=always", *map(str, args)], cwd=at, env=env, capture_output=True)
    assert done.returncode == 0, done.stderr


KIT_PY = "import json, sys\nprint(json.dumps(sys.argv[1:]))\n"


def unlock(remove, path, error):
    """git's objects are read-only, which stops a removal on Windows."""
    os.chmod(path, 0o600)
    remove(path)


class NewCore(Base):
    """A project on the new core (tools/kit/manifest.json): the CLI opens there, and this kit writes nothing in it."""

    KINDS = [("whole", '{"version": "0.1.0", "files": {}}', False), ("half-written", '{"version": "0.', False),
             ("empty", "", False), ("both kits", "{}", True)]  # what the manifest holds, the old kit's files too
    RUNS = [  # argv, exit code, what starts ("": the project's folder), None: nothing
        ([], 0, ["opencode", ""]), (["--new"], 0, ["opencode", ""]), (["--env", "opencode"], 0, ["opencode", ""]),
        (["--env", "claude"], 0, ["claude"]), (["--env", "pi"], 0, ["pi"]),
        (["switch", "claude"], 1, None), (["switch", "opencode"], 1, None), (["status"], 1, None),
    ]

    def setUp(self):
        super().setUp()
        self.addCleanup(os.chdir, os.getcwd())

    def core(self, rel, manifest="{}", old=False):
        folder = self.folder / rel
        if old:
            deploy_kit(folder, cli.ENVS)
            write(folder, cli.SEAT, json.dumps({"env": "claude", "session": "s1"}))
        write(folder, "tools/kit/manifest.json", manifest)
        write(folder, "tools/kit/kit.py", KIT_PY)
        write(folder, ".git/HEAD", "ref: refs/heads/main\n")
        return folder.resolve()

    def lane(self, old_kit=False):
        """A core project and a worktree of it whose branch is from before the core."""
        project, lane = self.folder / "it's a core" / "app", self.folder / "lanes" / "old"
        project.mkdir(parents=True)
        git(project, "init", "-q", "-b", "main")
        if old_kit:
            deploy_kit(project, cli.ENVS)
            write(project, cli.SEAT, json.dumps({"env": "claude", "session": "s1"}))
        write(project, "src/x", "")
        git(project, "add", "-A")
        git(project, "commit", "-q", "-m", "x")
        git(project, "worktree", "add", "-q", "-b", "old", lane)
        write(project, "tools/kit/manifest.json", "{}")
        write(project, "tools/kit/kit.py", KIT_PY)
        git(project, "add", "-A")
        git(project, "commit", "-q", "-m", "core")
        return project.resolve(), lane.resolve()

    def test_the_hidden_folder_is_where_the_chat_opens(self):
        project = (self.folder / "guest").resolve()
        home = project / ".vibecode"
        for folder, *files in ((project, "src/x"), (home, "tools/kit/manifest.json", "tools/kit/kit.py", "jobs/a/src/x")):
            write(folder, ".git/HEAD", "ref: refs/heads/main\n")
            for name in files:
                write(folder, name, "{}")
        for at in (project, project / "src", home, home / "jobs/a"):
            with self.subTest(at=at.name):
                rc, out, fake = self.vibecode(at, [])
                self.assertEqual((rc, fake.launches, fake.cwds, fake.deploys), (0, [["opencode", str(home)]], [str(home)], []), out)
                rc, out, fake = self.vibecode(at, ["status"])
                self.assertEqual((rc, fake.launches), (1, []))
                self.assertIn(cli.shown([sys.executable, "-I", "-X", "utf8", home / "tools/kit/kit.py", "status", project]), out)
        self.assertEqual(list(cli.projects().listed(self.home)), [str(project)])
        # after a restart: the chat that heard `Merged: ...`, no empty new one beside it (smoke 2026-12-24)
        now = lambda chat, at=home: json.dumps({"chat": chat, "folder": str(at)})
        for said, argv, more in ((now("ses_0aB"), [], ["--session", "ses_0aB"]), (now("ses_0aB"), ["--new"], []), (now(None), [], []), (now("--auto"), [], []),
                                 (now("ses_0aB", self.home), [], []), (now("ses_0aB", self.home / "gone"), [], []), ("{", [], []), ("[]", [], [])):
            with self.subTest(said=said, argv=argv):
                write(home, ".work/kit/now.json", said)
                rc, out, fake = self.vibecode(project, argv)
                self.assertEqual((rc, fake.launches), (0, [["opencode", str(home), *more]]), out)

    def test_a_folder_that_came_with_the_project_stays_shut(self):
        project = self.core("strange")
        cut = mock.Mock(wraps=cli.setup_new(), unfinished=mock.Mock(return_value=True), release=lambda run: "refs/tags/v3")
        with mock.patch.object(Fake, "shut", 1), mock.patch.object(cli, "setup_new", lambda: cut):
            for argv in [], ["--env", "claude"]:
                rc, out, fake = self.vibecode(project, argv)
                self.assertEqual((rc, fake.launches, fake.asked), (1, [], ["owner", "open", str(project)]), out)
        cut.write.assert_not_called()  # it would run the `kit.py` that lies there

    def test_the_clones_own_kit_opens_a_known_project_and_no_other(self):
        """The whole way down: a wall inside `core/kit.py` may refuse what `vibecode` asks it, and each side alone looks right."""
        project, fake = (self.folder / "his app").resolve(), Fake.__call__
        home = project / ".vibecode"
        for folder in project, home:
            folder.mkdir()
            git(folder, "init", "-q", "-b", "main")
        write(home, "tools/kit/manifest.json", "{}")
        write(home, "tools/kit/kit.py", KIT_PY)

        def real(one, cmd, cwd=None, capture=True):
            if "owner" not in cmd:
                return fake(one, cmd, cwd, capture)
            env = {**os.environ, "HOME": str(self.home), "USERPROFILE": str(self.home)}
            one.done = subprocess.run(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8")
            return one.done
        with mock.patch.object(Fake, "__call__", real):
            for known in False, True:
                if known:
                    write(home, ".git/vibecode-mine", "a word")
                    write(self.home, ".vibecode-yes", "made a word\n")
                for at in project, home:
                    with self.subTest(known=known, at=at.name):
                        rc, out, ran = self.vibecode(at, [])
                        self.assertEqual((rc, ran.launches), (0, [["opencode", str(home)]]) if known else (1, []), out + ran.done.stderr)
                        self.assertEqual("does not know this folder" in ran.done.stderr, not known, ran.done.stderr)

    @staticmethod
    def tree(folder):
        return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}

    def vibecode(self, at, argv, terminal=False, typed="\n\n"):
        os.chdir(at)
        fake = Fake(at, versions=cli.ENVS)
        with mock.patch.object(cli, "interactive", lambda: terminal), mock.patch("sys.stdin", io.StringIO(typed)):
            rc, out = self.go(fake, cli.main, list(argv))
        return rc, out, fake

    def check(self, project, at, argv, want, starts, terminal):
        before = self.tree(project)
        rc, out, fake = self.vibecode(at, argv, terminal)
        launched = [[x or str(project) for x in starts]] if starts else []
        self.assertEqual((rc, fake.launches, fake.cwds, fake.deploys),
                         (want, launched, [str(project)] * len(launched), []), out)
        self.assertEqual(self.tree(project), before, out)
        for never in ("/coordinator", "installs the kit"):
            self.assertNotIn(never, out)
        if not starts:
            self.assertEqual(len(out.strip().splitlines()), 1, out)
            self.assertIn("runs the new core", out)
            self.assertIn(cli.shown(self.status_of(project)), out)

    @staticmethod
    def status_of(project):
        return [sys.executable, "-I", "-X", "utf8", project / "tools/kit/kit.py", "status", project]

    def real_deploy(self, *mode):
        env = dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home),
                   XDG_CONFIG_HOME=str(self.home / ".config"))
        return subprocess.run([sys.executable, "-I", "-X", "utf8", str(cli.DEPLOY), *mode], env=env, timeout=300,
                              capture_output=True, text=True, encoding="utf-8", errors="replace")

    def test_a_lane_from_before_the_core(self):
        for old_kit in (False, True):
            with self.subTest(old_kit=old_kit):
                project, lane = self.lane(old_kit)
                before = self.tree(lane)
                for argv, want, starts in self.RUNS:
                    for terminal in (False, True):
                        with self.subTest(argv=argv, terminal=terminal):
                            self.check(project, lane, argv, want, starts, terminal)
                write(self.folder, "a.json", "{}")
                a, whole = str(self.folder / "a.json"), self.tree(project)
                for mode in ([str(lane), a], ["--install", str(lane)], ["upgrade", str(lane), "--apply"]):
                    with self.subTest(mode=mode[0]):
                        r = self.real_deploy(*mode)
                        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                        self.assertIn(cli.shown(self.status_of(project)), r.stderr)
                self.assertEqual((self.tree(lane), self.tree(project)), (before, whole))
                os.chdir(self.folder)  # Windows removes no folder a process stands in
                for folder in ("it's a core", "lanes"):
                    shutil.rmtree(self.folder / folder, onerror=unlock)

    def test_the_list_from_such_a_lane_holds_its_project(self):
        project, lane = self.lane()
        deploy_kit(project.parent / "other")
        write(project.parent / "other", ".git/HEAD", "ref: refs/heads/main\n")
        os.chdir(lane)
        self.assertEqual([(r["name"], r["base"], r["here"]) for r in cli.project_rows(lane)],
                         [("app", True, True), ("other", True, False)])
        rc, out, fake = self.vibecode(lane, [], terminal=True, typed="\n\n")
        self.assertEqual((rc, fake.launches, fake.cwds, fake.deploys),
                         (0, [["opencode", str(project)]], [str(project)], []), out)

    def test_the_printed_line_runs_from_elsewhere(self):
        project, lane = self.lane()
        (self.folder / "elsewhere").mkdir()
        write(self.folder, "a.json", "{}")
        shell = ([shutil.which("pwsh") or "powershell", "-NoProfile", "-Command"] if os.name == "nt" else ["sh", "-c"])
        said = {"status in a folder of it": self.vibecode(project / "src", ["status"])[1],
                "switch in a lane": self.vibecode(lane, ["switch", "claude"])[1],
                "deploy.py": self.real_deploy(str(project), str(self.folder / "a.json")).stderr}
        for name, out in said.items():
            with self.subTest(name):
                done = subprocess.run([*shell, out.split("run: ", 1)[-1].strip()], cwd=self.folder / "elsewhere",
                                      capture_output=True, text=True, encoding="utf-8", errors="replace")
                self.assertEqual((done.returncode, done.stdout.strip()), (0, json.dumps(["status", str(project)])),
                                 out + done.stderr)

    def test_every_option_writes_nothing(self):
        for name, manifest, old in self.KINDS:
            for i, (argv, want, starts) in enumerate(self.RUNS):
                for terminal in (False, True):
                    with self.subTest(kind=name, argv=argv, terminal=terminal):
                        project = self.core(f"{name} {i} {terminal}/app", manifest, old)
                        self.check(project, project, argv, want, starts, terminal)

    def test_a_folder_inside_the_project(self):
        project = self.core("p/app", old=True)
        (project / "src/deep").mkdir(parents=True)
        for argv, want, starts in self.RUNS:
            for terminal in (False, True):
                with self.subTest(argv=argv, terminal=terminal):
                    self.check(project, project / "src/deep", argv, want, starts, terminal)

    def test_the_kits_own_clone_is_never_what_enter_takes(self):
        """In a new home it stood first, and Enter opened it instead of the project (smoke 2026-12-24)."""
        kit, new, other = self.folder / "a kit", self.folder / "cafe", self.folder / "old"
        shutil.copytree(cli.HERE, kit / "machine/command", ignore=shutil.ignore_patterns("tests", "__pycache__"))
        deploy_kit(kit)
        new.mkdir()
        rows = lambda at: [r["name"] for r in cli.project_rows(at)]
        with mock.patch.object(cli, "HERE", kit / "machine/command"):
            os.chdir(new)
            self.assertEqual(rows(new), ["cafe", "a kit"])
            self.assertIsNone(cli.ask_project(cli.project_rows(new), ask=lambda _: ""))
            self.assertEqual(cli.ask_project(cli.project_rows(new), ask=lambda _: "2"), Path(os.path.realpath(kit)))
            deploy_kit(other)
            self.assertEqual(rows(new), ["old", "cafe", "a kit"])
            os.chdir(kit / "machine")
            self.assertEqual(rows(kit / "machine")[0], "a kit")  # who stands in it wants it

    def test_it_is_in_the_project_list_and_a_pick_opens_it(self):
        app, new = self.folder / "app", self.core("new", old=True)
        deploy_kit(app)
        os.chdir(app)
        self.assertEqual([(r["name"], r["env"], r["base"]) for r in cli.project_rows(app)],
                         [("app", "", True), ("new", "", True)])  # no seat of the old kit's is shown
        before = self.tree(app), self.tree(new)
        rc, out, fake = self.vibecode(app, [], terminal=True, typed="2\n\n")
        self.assertEqual((rc, fake.launches, fake.cwds, fake.deploys), (0, [["opencode", str(new)]], [str(new)], []), out)
        self.assertEqual((self.tree(app), self.tree(new)), before)

    def test_update_does_not_promise_to_bring_it_up(self):
        kit_update = cli.module(cli.HERE / "kit_update.py")
        for folder in (self.core("app", old=True), self.lane(old_kit=True)[1]):
            out = io.StringIO()
            with self.subTest(folder=folder.name), \
                    mock.patch.object(kit_update, "is_clone", lambda clone: True), \
                    mock.patch.object(kit_update, "git", lambda *a: subprocess.CompletedProcess(a, 0, "abc", "")), \
                    mock.patch.object(kit_update, "fetch", lambda *a: "no network"), \
                    mock.patch.object(kit_update, "show_copies", lambda *a: None), contextlib.redirect_stdout(out):
                kit_update.update(folder=folder, home=self.home)
                self.assertNotIn("`vibecode` here", out.getvalue())

    def test_the_real_deploy_writes_nothing_into_it(self):
        project = self.core("p/app", old=True)
        write(self.folder, "a.json", "{}")
        f, answers = str(project), str(self.folder / "a.json")
        env = dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home),
                   XDG_CONFIG_HOME=str(self.home / ".config"))
        for mode in ([f, answers], [f, answers, "--env", "pi"], ["--env", "claude", f, answers], ["--install", f],
                     ["--install", "--env", "pi", f], ["upgrade", f, "--apply"], ["--lite", f, answers],
                     [str(project / "src"), answers]):
            with self.subTest(mode=[x for x in mode if x not in (f, answers)]):
                before = self.tree(project)
                r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(cli.DEPLOY), *mode], env=env, timeout=300,
                                   capture_output=True, text=True, encoding="utf-8", errors="replace")
                self.assertEqual((r.returncode, self.tree(project) == before), (2, True), r.stdout + r.stderr)
                self.assertIn("runs the new core", r.stderr)


class Sign(unittest.TestCase):
    def test_the_owners_plugins_go_along(self):
        key, sign = "OPENCODE_CLI_CONFIG_CONTENT", (cli.where.TOP / "core/view/mark").as_posix()
        self.assertTrue((Path(sign) / "tui.js").is_file())
        for name, text, more, want in (
                ("no file", None, {}, [sign]), ("no plugins", '{"tabs": {"mode": "on"}}', {}, [sign]),
                ("his", '{"plugins": ["./a", {"package": "b"}]}', {}, ["./a", {"package": "b"}, sign]),
                ("comments", '{"plugins": ["./a"], // mine\n}', {}, None), ("no object", "[]", {}, None),
                ("set already", None, {key: "{}"}, "{}")):
            for var, rel in (("XDG_CONFIG_HOME", "opencode/cli.json"), ("OPENCODE_CONFIG_DIR", "cli.json")):
                with self.subTest(name, var=var), tempfile.TemporaryDirectory() as home:
                    if text is not None:
                        write(home, rel, text)
                    was = {"PATH": "x", var: home, **more}
                    got = cli.with_sign(was)
                    said = got.pop(key, None)
                    self.assertEqual(json.loads(said)["plugins"] if isinstance(want, list) else said, want)
                    self.assertEqual({**got, **more}, was)
                    self.assertEqual((Path(home) / rel).read_text(encoding="utf-8") if text else None, text)


class Install(Base):
    def test_install_puts_a_shim_that_resolves_on_path(self):
        home, other = self.folder / "home", self.folder / "sys"
        local, mine = home / ".local" / "bin", home / "tools"
        for d in (other, mine):
            d.mkdir(parents=True)
        for dirs, want, said in (([other, mine, local], local, "open a new terminal"),
                                 ([other, mine], mine, "open a new terminal"),
                                 ([other], local, "is not on PATH")):
            with self.subTest(want=want.name, said=said):
                local.mkdir(parents=True, exist_ok=True) if dirs[-1] == local else None
                rc, out = self.go(Fake(self.folder), cli.install, home, os.pathsep.join(map(str, dirs)))
                self.assertEqual(rc, 0, out)
                self.assertIn(said, out)
                shim = shutil.which("vibecode", path=os.pathsep.join(map(str, [*dirs, want])))
                self.assertIsNotNone(shim, out)
                self.assertEqual(Path(shim).parent, want)
                self.assertIn(str(cli.where.TOP / "bin"), Path(shim).read_text(encoding="utf-8"))
                Path(shim).unlink()
                if os.name == "nt":  # Git Bash's (Claude Code's shell): no `.cmd` by its bare name
                    bash = want / "vibecode"
                    self.assertIn((cli.where.TOP / "bin/vibecode.cmd").as_posix(), bash.read_text(encoding="utf-8"))
                    bash.unlink()

    def test_install_keeps_a_file_it_did_not_write(self):
        local = self.folder / ".local" / "bin"
        write(local, "vibecode.cmd" if os.name == "nt" else "vibecode", "mine")
        rc, out = self.go(Fake(self.folder), cli.install, self.folder, str(local))
        self.assertEqual(rc, 1)
        self.assertIn("no vibecode shim: left as it is", out)


class Hold(Base):
    def test_switch_refuses_while_work_runs(self):
        f = self.folder
        deploy_kit(f, ("opencode", "claude"))
        wt = lane(f, "lane-a", datetime.datetime.fromisoformat(SINCE))
        write(f, ".work/lanes/b1.json", json.dumps({"id": "b1", "pid": 4242, "dir": str(f / "wt" / "b1")}))
        write(f, ".work/lanes/b1.spec.json", "{}")
        back = str(f).replace("/", "\\")  # a command line with backslashes, where git prints `/`
        for name, procs, said in (
                ("claude_lane record", [(4242, "claude -p --agent builder")], "lane b1: pid 4242 in "),
                ("worktree process", [(77, f"node opencode run --dir {wt[0].replace('/', chr(92))}")],
                 "lane process: pid 77 in "),
                ("gate a shell here started", [(50, f"shell -c cd {back}\\; ls"),
                                               (88, 50, "python3 tools/ci/gate.py ship")], "gate or suites: pid 88"),
                ("suites named by path", [(89, f"python3 -m unittest discover -s {f.as_posix()}/scripts/tests")],
                 "gate or suites: pid 89")):
            with self.subTest(name):
                fake = Fake(f, lanes=[wt], procs=[procs])
                with mock.patch.object(cli.pathlib.Path, "cwd", return_value=f):
                    rc, out = self.go(fake, cli.main, ["switch", "claude"])
                self.assertEqual((rc, fake.deploys, fake.launches), (1, [], []), out)
                self.assertIn(said, out)
                self.assertIn("--wait", out)
                self.assertFalse((f / cli.HANDOVER).exists())
        quiet = [(4243, "claude -p"),  # a recorded lane whose pid ended
                 (90, f"python3 {f}-other/tools/ci/gate.py ship"), (91, "python3 tools/ci/gate.py ship"),  # not ours
                 "92\t1\tshell -c a", "", "  ", "b; c", "x 93 y"]  # a command line's breaks, as the lister gave them
        rc, out = self.go(Fake(f, lanes=[wt], procs=[quiet]), cli.hold, f, False)
        self.assertEqual((rc, out), (0, ""))
        with mock.patch.object(cli.pathlib.Path, "cwd", return_value=f):  # `vibecode --env claude`: refused, no deploy
            fake = Fake(f, lanes=[wt], procs=[[(77, f"node x {wt[0]}")]])
            rc, out = self.go(fake, cli.start, f, "claude")
        self.assertEqual((rc, fake.deploys), (1, []), out)

    def test_each_coordinator_start_text_names_the_handover(self):
        for kind in ("team", "solo"):
            with self.subTest(kind):
                text = (cli.where.OLD / "templates" / kind / "dot-opencode/commands/coordinator.md").read_text(
                    encoding="utf-8")
                self.assertIn(cli.HANDOVER.as_posix(), text)

    def test_wait_waits_then_moves(self):
        deploy_kit(self.folder, ("opencode", "claude"))
        naps = []
        gate = (88, f"python {self.folder}/tools/ci/gate.py ship")
        fake = Fake(self.folder, procs=[[gate], [gate], []])
        with mock.patch.object(cli.pathlib.Path, "cwd", return_value=self.folder), \
                mock.patch.object(cli.time, "sleep", naps.append):
            rc, out = self.go(fake, cli.main, ["switch", "claude", "--wait"])
        self.assertEqual((rc, naps), (0, [cli.WAIT_S, cli.WAIT_S]), out)
        self.assertEqual(self.seat()["env"], "claude")

    def test_other_projects_processes_are_not_counted(self):
        """A scratch deploy inside another repo has no lanes of its own; another project's process is never counted."""
        f = self.folder
        wt = lane(f, "board", datetime.datetime.fromisoformat(SINCE))
        other = f.parent / (f.name + "-other") / "wt" / "board"
        procs = [(48772, f"node {other}/helper.js"),
                 (48773, f"node {wt[0]}-other/helper.js"),
                 (48774, "node /other/tmp/proj/wt/a/helper.js")]
        with mock.patch.object(cli, "run", Fake(f, lanes=[wt], procs=[procs])):
            self.assertEqual(cli.live_work(f), [])
        self.assertFalse(cli.names("node /other/tmp/proj/wt/a/helper.js", "/tmp/proj/wt/a"))
        self.assertTrue(cli.names("node --dir=/tmp/proj/wt/a/run.js", "/tmp/proj/wt/a"))
        # nested folder with no .git of its own: `git worktree list` walks up to `f`, whose worktrees are not ours
        nested = f / ".work" / "live" / "p"
        nested.mkdir(parents=True)
        board_proc = [(48772, f"node {wt[0]}/helper.js")]
        with mock.patch.object(cli, "run", Fake(f, lanes=[wt], procs=[board_proc])):
            self.assertEqual(cli.lanes(nested), [])
            self.assertEqual(cli.live_work(nested), [])
            self.assertEqual(len(cli.live_work(f)), 1)  # `f` itself still counts its own worktree's process


class Status(Base):
    def test_lacks(self):
        deploy_kit(self.folder, ("opencode",))
        write(self.folder, ".claude/agents/coordinator.md")
        gaps = cli.lacks(self.folder)
        self.assertEqual(gaps["opencode"], [])
        self.assertEqual(gaps["claude"], [".claude/agents/builder.md", ".claude/commands/builder.md",
                                          ".claude/commands/coordinator.md", "CLAUDE.md"])
        self.assertEqual(gaps["pi"], [".pi/prompts/builder.md", ".pi/prompts/coordinator.md"])

    def test_status_names_seat_lanes_and_gaps(self):
        deploy_kit(self.folder, ("opencode",))
        since = datetime.datetime.fromisoformat(SINCE)
        write(self.folder, cli.SEAT, json.dumps({"env": "claude", "session": "s1", "since": SINCE,
                                                 "lane_host": "opencode"}))
        lanes = [lane(self.folder, "old", since - datetime.timedelta(hours=1)),
                 lane(self.folder, "new", since + datetime.timedelta(hours=1))]
        rc, out = self.go(Fake(self.folder, lanes=lanes), cli.status, self.folder)
        self.assertEqual(rc, 0)
        self.assertIn(f"seat: claude session s1 since {SINCE}", out)
        self.assertRegex(out, r"opencode \[lane_host\]: 1 lanes\n  old \(")
        self.assertRegex(out, r"claude \[seat\]: 1 lanes\n  new \(")
        self.assertIn("claude lacks 5: .claude/agents/builder.md", out)
        self.assertIn("opencode: every agent, command and context file", out)


if __name__ == "__main__":
    unittest.main()
