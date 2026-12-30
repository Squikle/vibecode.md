"""kit lesson: told at its act, counted up, asked after until a check stands on main. Invented data in scratch projects."""
import contextlib
import io
import os
import re
import shlex
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import common
from lesson import cli, fit, guards, rules, take

DAY = time.strftime("%Y-%m-%d")
TRIES = 24  # for a turn at the list, each `common.RETRY_S` long: only a list that nobody lets go of uses them up
FILED = "- Filed: 2026-01-02 10:00\n"
REGISTER = """# Lessons

## L1. [build:builder] Plug the kettle in before the test starts.
- Guard: `test_kettle_is_plugged` in `tests/test_tea.py`
- Seen: 3 times, last 2026-01-02

## L2. [build:reviewer] Count the cups by hand.

## L3. [build] Never pour over the cat.
- Guard: owed, `tools/pour.py cat-check` refuses it.

## L4. [start plan:architect] One kettle for each table.

## L5. [spawn merge] The old words for a start.

## L6. A teapot in `web/teapot.ts` is rinsed before `pourTeapot` runs.

## L7. [] Umbrellas dry in the corridor.
"""


def git(at, *args):
    return common.git(*args, cwd=at)


class World(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        self.main = Path(temp.name).resolve() / "pro ject"
        self.main.mkdir()
        os.chdir(self.main)
        git(self.main, "init", "-q", "-b", "main")
        self.put(".gitignore", ".work/\n")
        self.commit("x")

    def put(self, name, text, top=None):
        path = (top or self.main) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
        return path

    def commit(self, why, top=None):
        git(top or self.main, "add", "-A")
        git(top or self.main, "commit", "-q", "--allow-empty", "-m", why)

    def lane(self, name):
        at = self.main.with_name(name)
        git(self.main, "worktree", "add", "-q", "-b", name, str(at))
        return at

    def kit(self, *argv):
        """(exit code, what it says); a refusal's own code."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                code = cli.main(["lesson", *map(str, argv)])
            except common.Refused as e:
                return e.code, str(e)
        return code, out.getvalue()

    def at_once(self, count, act):
        """What `act(0)` to `act(count - 1)` give, run side by side. One that is refused because another holds the list tries again,
        as the refusal says; any other error ends the test."""
        def until_its_turn(n):
            for _ in range(TRIES - 1):
                with contextlib.suppress(common.Held):
                    return act(n)
            return act(n)
        with ThreadPoolExecutor(count) as pool:
            return list(pool.map(until_its_turn, range(count)))

    def in_git(self):
        self.put(".kit/kit.json", '{"lessons": "docs"}')
        self.commit("lessons in git")

    def register(self):
        return common.read(rules.place()) or ""

    def ids(self, text):
        return re.findall(r"(?m)^(L\d+[a-z]?) ", text)


class Told(World):
    def test_each_act_gets_exactly_its_own(self):
        self.put(".work/LESSONS.md", REGISTER)
        for word, want in (("build:builder", ["L1", "L3"]), ("build:reviewer", ["L3", "L2"]), ("build", ["L1", "L3", "L2"]),
                           ("start", ["L5", "L4"]), ("plan:architect", ["L4"]), ("plan:product", []), ("answer", [])):
            with self.subTest(word):
                code, text = self.kit("for", word)
                self.assertEqual((code, self.ids(text)), (0, want), text)
                act, _, role = word.partition(":")
                self.assertEqual(self.ids("\n".join(rules.told(act, role or None))), want)
        for word in ("brew", "build,plan", "build:Builder", ""):
            self.assertEqual(self.kit("for", word)[0], 2, word)

    def test_a_job_gets_the_few_that_fit_also_those_without_an_act(self):
        fill = "".join(f"\n## L{n}. [build] Keep the {word} shut.\n" for n, word in enumerate(
            "gate door window drawer cellar garage attic cupboard locker freezer oven hatch".split(), 20))
        self.put(".work/LESSONS.md", REGISTER + fill)
        self.put(".work/tea/brief.md", "# Teapot\nRinse the teapot: change `pourTeapot` in `web/teapot.ts`, only the teapot.\n")
        text = self.kit("for", "build:builder", "--job", "tea")[1]
        self.assertEqual(self.ids(text), ["L6", "L1"], text)  # L1 came back, so it is told whatever the job is
        self.assertIn("test_kettle_is_plugged", text)
        self.assertEqual(rules.told("build", "builder", "the teapot")[-1], "13 more for build:builder: `kit lesson for build:builder`")
        self.assertEqual(self.ids(self.kit("for", "design", "--about", "bake a loaf of rye bread")[1]), [])
        for argv in (("build", "--job", "../x"), ("build", "--job", "nope"), ("build", "--job", "tea", "--about", "x")):
            self.assertEqual(self.kit("for", *argv)[0], 2, argv)

    def test_a_project_without_a_list_and_a_text_without_a_word(self):
        self.assertEqual((rules.told("build", "builder"), rules.owed(), rules.told("build", None, "...")), ([], [], []))
        self.assertEqual(self.kit("owed")[0], 0)
        self.assertEqual(self.kit("check")[0], 0)
        self.assertEqual(self.kit()[0], 2)
        self.assertEqual(self.kit("--help")[0], 0)

    def test_of_two_about_one_thing_the_newer_is_told(self):
        there = rules.parse("## L1. Stop the kettle with `stop.py` first.\n## L9. Stop the kettle with `stop.py`, never by hand.\n"
                            + "".join(f"## L{n}. Fold the {w} napkin.\n" for n, w in enumerate("red blue green grey black white".split(), 20)))
        (_, x, _, same), = fit.best(there, "the kettle hangs: `stop.py` must stop the kettle", 3)
        self.assertEqual((x["id"], same), ("L9", ["L1"]))


    def test_a_rule_that_is_cut_says_so(self):
        """A model reads what it is told as the whole rule: one that ends at a full stop hides its "unless"."""
        whole, tail = "Wash each cup by hand before the guests come. " * 4, "Unless the water is cold, then wait for the kettle."
        for rule, cut in ((whole + tail, True), (whole.replace(".", ",") + tail, True), ("Wash the cups. Unless it is late.", False),
                          ("x" * rules.WIDE, False), ("x" * (rules.WIDE + 1), True), ("Wash the cup; " * 40, True)):
            with self.subTest(rule[:60], long=len(rule)):
                told = rules.sentence(rule)
                self.assertEqual(told.endswith(" ..."), cut, told)
                self.assertLessEqual(len(told), rules.WIDE)
                self.assertTrue(rule.startswith(told.removesuffix(" ...")), told)
        self.put(".work/LESSONS.md", f"# Lessons\n\n## L1. [build] {whole}{tail}\n- Guard: {whole}{tail}\n")
        self.assertRegex(self.kit("for", "build")[1], r"^L1 Wash .*come\. \.\.\. \(.*LESSONS\.md:3\) \| check: Wash .*come\. \.\.\.\n$")


class Filed(World):
    def test_add_again_guard_and_tag(self):
        self.assertEqual(self.kit("add", "Warm the  pot\nfirst.", "--act", "build:builder", "--act", "review", "--from", "a report")[0], 0)
        self.assertRegex(self.register(), r"(?m)^## L1\. \[build:builder review\] Warm the pot first\.\n- From: a report\n- Filed: " + DAY)
        for argv, says in ((("add", "Warm the pot first", "--act", "build"), "L1"), (("add", "x", "--act", "brew"), "brew"),
                           (("add", " ", "--act", "build"), "no rule"), (("add", "x"), "--act"), (("again", "L1"), "no guard"),
                           (("again", "L9", "--why", "x"), "L9"), (("again", "one", "--why", "x"), "one"), (("tag", "L1-3", "--act", "plan"), "L2"),
                           (("tag", "L1", "--act", "brew"), "brew"), (("guard", "L1", " "), "no check"), (("decline", "x", " "), "reason"),
                           (("owed", "--al"), "--al"), (("nope",), "nope")):
            with self.subTest(argv):
                before = self.register()
                code, text = self.kit(*argv)
                self.assertTrue(code and says in text, text)
                self.assertEqual(self.register(), before)
        self.kit("add", "Warm the pot first, the blue one", "--act", "build", "--new")
        self.kit("guard", "1", "`tests/test_a.py`")
        self.assertIn("3 times", self.kit("again", "l1", "--why", "it looks at tins", "--guard", "`tests/test_b.py`")[1]
                      + self.kit("again", "L1", "--why", "skipped on one system")[1])
        self.assertEqual(self.kit("tag", "L1-2", "--act", "plan")[0], 0)
        one, two = rules.parse(self.register())
        self.assertEqual((one["seen"], one["guard"], one["acts"], two["acts"]), (3, "`tests/test_b.py`", [("plan", None)], [("plan", None)]))
        self.assertEqual([t for k, t in one["rest"]], ["`tests/test_a.py`", "it looks at tins", "skipped on one system", "build:builder review"])

    def test_two_lanes_never_take_one_number(self):
        self.in_git()
        lanes = [self.lane("a"), self.lane("b")]
        for k, top in enumerate(lanes):
            os.chdir(top)
            self.assertIn(f"L{k + 1} filed", self.kit("add", f"Rule of {'cats' if k else 'dogs'}", "--act", "build")[1])
            self.assertEqual(self.ids("\n".join(rules.told("build"))), [f"L{k + 1}"])
        os.chdir(lanes[0])
        got = self.at_once(6, lambda n: rules.add(f"word{n} " * 3, ["build"], new=True))
        self.assertEqual(sorted(got), [f"L{n}" for n in range(3, 9)])
        self.assertEqual(len(rules.parse(common.read(lanes[0] / "docs/LESSONS.md"))), 7)
        self.kit("take", self.put("in/x.md", "- **40** Of an older list.\n"))
        os.chdir(lanes[1])
        self.assertIn("L41 filed", self.kit("add", "After the list", "--act", "build")[1])

    def test_a_private_list_is_one_for_all_lanes_and_keeps_its_last_states(self):
        lane = self.lane("a")
        os.chdir(lane)
        self.assertNotIn("Commit", self.kit("add", "Rule of dogs", "--act", "build")[1])
        for at in lane, self.main:  # the coordinator starts a lane from its own folder
            os.chdir(at)
            self.assertIn(self.main.as_posix() + "/.work/LESSONS.md:5", rules.told("build")[0])
        for n in range(12):
            self.kit("again", "L1", "--why", f"why {n}")
        self.assertEqual((git(self.main, "status", "--porcelain"), git(lane, "status", "--porcelain")), ("", ""))
        states = [common.read(x) for x in sorted((self.main / ".work/.LESSONS.before").iterdir())]
        self.assertEqual((len(states), "why 10" in states[-1], "why 11" in states[-1], "why 0" in states[0]), (10, True, False, True))
        self.put(".kit/kit.json", '{"lessons": "cloud"}')
        self.assertIn("cloud", self.kit("for", "build")[1])

    def test_git_never_gets_a_private_list(self):
        """Asked at every write: the list may come from another computer, and the line in .gitignore may go later."""
        text, tracked = "## L1. [build] Rule of dogs\n", lambda: git(self.main, "add", "-f", ".work/LESSONS.md")

        def lists():
            return sorted((x.name, x.read_bytes()) for x in (self.main / ".work").rglob("*LESSONS*") if x.is_file())
        cases = (("no line yet", "", None, None), ("a copied list", "", text, None), ("only the list is ignored", ".work/LESSONS.md\n", text, None),
                 ("all but the states", ".work/*LESSONS.md*\n", text, None),
                 ("all but what a killed write leaves", ".work/LESSONS.md\n.work/.LESSONS.before/\n", text, None), ("another folder", "work/\n", text, None), ("already tracked", ".work/\n", text, tracked))
        for name, ignore, there, first in cases:
            with self.subTest(name):
                self.put(".gitignore", ignore)
                (self.main / ".work/LESSONS.md").unlink(missing_ok=True)
                if there:
                    self.put(".work/LESSONS.md", there)
                first and first()
                before = lists() if there else []
                for argv in (("add", "Rule of cats", "--act", "build"), ("again", "L1", "--why", "x"), ("guard", "L1", "`a.py`"), ("tag", "L1", "--act", "plan"),
                             ("decline", "x", "y"), ("take", self.put("in/x.md", "- **7** Of an older list.\n"))) if there else (("add", "Rule of cats", "--act", "build"),):
                    code, said = self.kit(*argv)
                    self.assertTrue(code and ("--cached" if first else "`.work/` in") in said and said.strip().count("\n") == 0, said)
                if there:
                    self.assertEqual(lists(), before)
                    self.assertIn("--cached" if first else "`.work/` in", self.kit("check")[1])
        git(self.main, "rm", "-q", "--cached", ".work/LESSONS.md")
        self.assertEqual((self.kit("check"), self.kit("add", "Rule of cats", "--act", "build")[0]), ((0, "1 lessons, nothing to mend.\n"), 0))

    def test_when_git_cannot_say_nothing_is_written_and_the_line_says_why(self):
        real = common.run
        for name, word, code, says in (("the list of files fails", "ls-files", 128, "git did not answer: boom"), ("the ignore check fails", "check-ignore", 128, "git did not answer: boom"),
                                       ("it is killed", "check-ignore", -9, "git did not answer: exit -9"), ("it hangs", "ls-files", 124, "git did not answer: stopped after 60 s")):
            words = {128: "boom\nmore", -9: "", 124: "stopped after 60 s"}[code]

            def run(args, *more, **named):
                done = real(args, *more, **named)           # what it printed before it failed looks like a good answer
                return SimpleNamespace(returncode=code, stdout=done.stdout, stderr=words) if word in args else done
            with self.subTest(name), mock.patch.object(common, "run", run):
                got, said = self.kit("add", "Rule of dogs", "--act", "build")
                self.assertTrue(got and says in said and ".gitignore" not in said and said.strip().count("\n") == 0, said)
                self.assertEqual(self.register(), "")

    def test_a_linked_folder_is_named_as_one(self):
        away = self.main.with_name("away")
        away.mkdir()
        if common.WIN:
            common.run(["cmd", "/c", "mklink", "/J", self.main / ".work", away], 30)
            self.addCleanup(lambda: os.rmdir(self.main / ".work"))
        else:
            os.symlink(away, self.main / ".work")
        code, said = self.kit("add", "Rule of dogs", "--act", "build")
        self.assertTrue(code and "`.work` is a link" in said and ".gitignore" not in said, said)
        self.assertEqual(self.register(), "")

    def test_a_hook_asks_the_main_tree_and_not_its_own_index(self):
        self.put(".work/LESSONS.md", "## L1. [build] Rule of dogs\n")
        lane = self.lane("a")
        git(self.main, "add", "-f", ".work/LESSONS.md")
        os.chdir(lane)
        with mock.patch.dict(os.environ, {"GIT_INDEX_FILE": git(lane, "rev-parse", "--path-format=absolute", "--git-path", "index")}):
            self.assertIn("--cached", self.kit("again", "L1", "--why", "x")[1])
        self.assertEqual(rules.named("L1")["seen"], 1)

    def test_to_git_and_back_loses_nothing(self):
        def there():
            return {x["id"]: (x["seen"], x["guard"], x["acts"]) for x in rules.parse(self.register())}
        self.put(".work/LESSONS.md", "".join(f"## L{n}. [build] Rule of {word}\n- Guard: `{word}.py`\n{FILED}\n" for n, word in enumerate(("dogs", "cats", "owls", "fish"), 1)))
        self.put(".kit/kit.json", '{"lessons": "docs"}')
        self.kit("take", ".work/LESSONS.md")
        self.kit("again", "L1", "--why", "it slept"), self.kit("again", "L1", "--why", "it ate", "--guard", "`bone.py`")
        self.kit("guard", "L2", "`milk.py`"), self.kit("tag", "L2", "--act", "review:reviewer")
        self.put("docs/LESSONS.md", self.register().replace("Rule of owls", "Owls first") + "- What: a note of the hand\n")
        self.kit("add", "A fifth one", "--act", "plan")
        want = there()
        self.put(".kit/kit.json", "{}")
        self.kit("guard", "L4", "`net.py`"), self.kit("tag", "L4", "--act", "docs")      # newer here than there
        want["L4"] = there()["L4"]
        code, text = self.kit("check")
        self.assertEqual(code, 1)
        self.assertRegex(text, r"docs.LESSONS\.md holds 1 lessons that nobody is told and 3 with another count, check, act or note \(L1-2, L4\).*kit lesson take")
        self.assertIn("1 lessons taken, 4 were here, 3 of them brought up to date: L1-2, L4", self.kit("take", "docs/LESSONS.md")[1])
        self.assertEqual(there(), want)
        self.assertIn("- Missed " + DAY + ": it slept", self.register())
        self.assertIn("- Guard before: `cats.py`", self.register())
        before = self.register()
        self.assertEqual(self.kit("check"), (0, "5 lessons, nothing to mend.\n"))
        self.assertIn("0 lessons taken, 5 were here;", self.kit("take", "docs/LESSONS.md")[1])
        self.assertEqual(self.register(), before)
        self.kit("again", "L5", "--why", "newer here"), self.put(".kit/kit.json", '{"lessons": "docs"}')
        self.assertIn("another count, check, act or note (L4-5)", self.kit("check")[1])      # and the other way round
        self.kit("take", ".work/LESSONS.md")
        self.assertEqual((self.kit("check")[0], there()["L5"][0], there()["L4"]), (0, 2, want["L4"]))

    def test_what_check_advises_ends_its_red(self):
        value = "hG7" + "kQ2pLz9w"
        old = self.put("docs/LESSONS.md", f"## L1. [build] Rule of dogs\n{FILED}\n## L2. [no act] A title\n\n## L3. [build] The login has password: {value} today\n"
                                          f"\n## L4. [build] Rule of owls\n{FILED}\n## L5. [start] Rule of fish\n")
        self.kit("take", old)
        self.assertNotIn("take", self.kit("check")[1])                      # a masked rule, a title with a bracket
        text = self.register().replace("Rule of dogs", "Dogs that sleep stay asleep")
        text = re.sub(r"## L5\. .*\n(?:- .*\n)*", "", text).replace("Rule of owls\n", "Owls and fish\n- Also: L5\n")
        self.put(".work/LESSONS.md", text)                                  # one reworded, two made one
        self.assertIn("1 lessons that nobody is told", self.kit("check")[1])     # the one made one with another by hand: in doubt it is new
        self.assertIn("1 lessons taken, 4 were here", self.kit("take", old)[1])
        self.assertNotIn("take", self.kit("check")[1])
        self.assertIn("0 lessons taken, 5 were here", self.kit("take", old)[1])
        self.put("docs/LESSONS.md", "- **12** Of an older form.\n")
        for argv in (("check",), ("owed",), ("for", "build"), ("add", "Rule of bees", "--act", "build"), ("again", "L99", "--why", "x")):
            self.assertIn("1 lessons that nobody is told", self.kit(*argv)[1], argv)
        self.assertEqual(sum("nobody is told" in x for x in rules.told("build")), 1)
        self.assertIn("## L13. [build] Rule of bees", self.register())      # the old list's number is not given out
        self.kit("take", "docs/LESSONS.md")
        self.assertNotIn("nobody is told", self.kit("check")[1] + self.kit("owed")[1])

    def test_a_list_of_the_same_name_from_elsewhere_is_another_one(self):
        for name in ("one", "two"):
            self.kit("take", self.put(f"{name}/LESSONS.md", f"## L1. [build] Rule of {name}\n", self.main.with_name("elsewhere")))
        self.assertEqual([x["rule"] for x in rules.lessons()], ["Rule of one", "Rule of two"])

    def test_a_number_twice_in_one_file_mixes_nothing(self):
        rows = ["- **4** Rule of dogs. Check: `dogs.py`.", "- **4** Rule of cats. Check: `cats.py`.", "- **4, 6** Rule of owls. Check: `owls.py`."]
        def held():
            return {x["rule"]: x["guard"] for x in rules.lessons()}
        want = {"Rule of dogs.": "`dogs.py`.", "Rule of cats.": "`cats.py`.", "Rule of owls.": "`owls.py`."}
        self.kit("take", self.put("in/x.md", "\n".join(rows)))
        self.assertEqual(held(), want)
        self.put(".work/LESSONS.md", self.register().replace("Rule of cats.", "Cats sleep."))      # one of them reworded
        rows += ["- **4** Rule of fish. Check: `fish.py`.", "- **6** Rule of bees. Check: `bees.py`."]   # and the file grew
        want = {**want, "Cats sleep.": want["Rule of cats."], "Rule of fish.": "`fish.py`.", "Rule of bees.": "`bees.py`."}
        for taken in 3, 0:  # cats or fish, which is the one that sleeps? nobody can say: both are filed
            self.assertIn(f"{taken} lessons taken, {5 - taken} were here;", self.kit("take", self.put("in/x.md", "\n".join(rows)))[1])
            self.assertEqual(held(), want)

    def move(self, to):
        """The setting changed, and what stood in the other place taken: what `take` says."""
        was = rules.place()
        self.put(".kit/kit.json", '{"lessons": "docs"}' if to == "docs" else "{}")
        return self.kit("take", was)[1]

    def test_lessons_of_another_project_are_new_wherever_they_once_stood(self):
        for at, theirs in (("docs", "docs/LESSONS.md"), (".work", ".work/LESSONS.md")):   # C2, C: ours is in the place that theirs came from
            with self.subTest(at):
                (self.main / ".work/LESSONS.md").unlink(missing_ok=True), (self.main / "docs/LESSONS.md").unlink(missing_ok=True)
                self.put(".kit/kit.json", '{"lessons": "docs"}' if at == "docs" else "{}"), self.put(".work/kit/lesson.json", "{}")
                self.kit("add", "Sweep the yard", "--act", "build", "--guard", "`yard.py`"), self.kit("add", "Lock the shed", "--act", "build")
                other = self.put("LESSONS.md", f"## L1. [review] Boil the eggs in the yard\n- Guard: `eggs.py`\n- From: {theirs}, line 3\n\n"
                                               f"## L2. [review] Salt the shed\n- From: {theirs}, line 7\n", self.main.with_name("other"))
                before = self.register()
                self.assertIn("2 lessons taken, 0 were here", self.kit("take", other)[1])
                self.assertTrue(self.register().startswith(before.rstrip("\n")))
                self.assertEqual([x["rule"] for x in rules.lessons()], ["Sweep the yard", "Lock the shed", "Boil the eggs in the yard", "Salt the shed"])

    def test_a_repeat_counted_in_either_place_counts(self):
        def seen():
            x, = rules.lessons()
            return x["seen"], sorted(text for label, text in x["rest"] if label.startswith("Missed"))
        self.kit("add", "Rule of dogs", "--act", "build")
        self.move("docs")
        self.kit("again", "L1", "--why", "it slept")
        self.put(".kit/kit.json", "{}")
        self.kit("again", "L1", "--why", "it ate")
        self.assertIn("another count", self.kit("check")[1])                                     # D: two there, two here, three in all
        self.kit("take", "docs/LESSONS.md")
        self.assertEqual(seen(), (3, ["it ate", "it slept"]))

    def test_a_copy_from_a_second_computer_brings_its_own_repeats(self):                         # D2
        def seen():
            x, = rules.lessons()
            return x["seen"], sorted(text for label, text in x["rest"] if label.startswith("Missed"))
        self.kit("add", "Rule of dogs", "--act", "build")
        copy = self.put("LESSONS.md", self.register() + "- Seen: 2 times, last 2026-02-03\n- Missed 2026-02-03: it slept\n", self.main.with_name("second"))
        for why in "it slept", "it ate", "it ate":                                               # one reason on two days, one twice on one day
            self.kit("again", "L1", "--why", why)
        self.assertIn("1 of them brought", self.kit("take", copy)[1])
        want = (5, ["it ate", "it ate", "it slept", "it slept"])
        for _ in range(2):                                                                       # and round and round: nothing is counted twice
            self.assertEqual(seen(), want)
            self.assertIn("0 lessons taken, 1 were here;", self.kit("take", copy)[1])
            self.move("docs")
            self.assertEqual((seen(), self.kit("check")[0]), (want, 0))
            self.assertIn("0 lessons taken, 1 were here;", self.move("private"))

    def test_a_reason_that_looks_like_a_password_is_not_counted_at_each_move(self):
        self.kit("add", "Rule of dogs", "--act", "build"), self.kit("again", "L1", "--why", "it said password: " + "hG7" + "kQ2pLz9w")
        for to in ("docs", "private") * 3:
            self.move(to)
        self.assertEqual((rules.named("L1")["seen"], self.kit("check")[0]), (2, 0))

    def test_a_number_alone_makes_no_two_lessons_one(self):
        for name, first, later, taken in (
                ("B, used again", "1. Feed the dogs at six\n", "1. Buy the ladder before the paint. Check: `ladder.py`\n", "1 lessons taken, 0 were here"),
                ("F, a line split", "- **4, 5** Feed the dogs. Check: `dogs.py`\n", "- **4** Feed the dogs. Check: `dogs.py`\n- **5** Hear the owls. Check: `owls.py`\n", "1 lessons taken, 1 were here")):
            with self.subTest(name):
                self.put(".work/LESSONS.md", "# Lessons\n")
                self.kit("take", self.put("now.md", first))
                was = rules.lessons()[0]
                self.assertIn(taken, self.kit("take", self.put("now.md", later))[1])
                there = {x["rule"]: x["guard"] for x in rules.lessons()}
                self.assertEqual((len(there), there[was["rule"]]), (2, was["guard"]))
        docs = f"## L1. [build] Feed the dogs\n{FILED}\n## L2. [build] Hear the owls\n{FILED}"     # and the kit's own list in its other place
        both = ["Feed the dogs", "Hear the owls"]
        for name, now, when, want in (("no word shared", "Buy a ladder", FILED, [*both, "Buy a ladder"]), ("a word shared", "Dogs eat first", FILED, both),
                                      ("its number is another one's now", "Hear the dogs", FILED, [*both, "Hear the dogs"]),
                                      ("filed at another time", "Dogs eat first", FILED.replace("10:00", "10:01"), [*both, "Dogs eat first"]),
                                      ("one without the line", "Dogs eat first", "", [*both, "Dogs eat first"]), ("both without it", "Dogs eat first", None, [*both, "Dogs eat first"])):
            with self.subTest(name):
                first = docs if when is not None else docs.replace(FILED, "")
                self.put(".kit/kit.json", "{}"), self.put(".work/LESSONS.md", "# Lessons\n"), self.put("docs/LESSONS.md", first)
                self.kit("take", "docs/LESSONS.md")
                self.put("docs/LESSONS.md", first.replace("Feed the dogs", now).replace(FILED, when or "", 1) + ("\n## L3. [build] Feed the dogs\n" if "another one" in name else ""))
                self.assertEqual("In other words here" in self.kit("take", "docs/LESSONS.md")[1], name == "a word shared")
                self.assertEqual(([x["rule"] for x in rules.lessons()], self.kit("check")[0]), (want, 0))

    def test_two_computers_lists_stay_apart(self):
        """Each has its own `.work/LESSONS.md` from L1 on. One moved its list to docs, the other pulls that and takes its own."""
        docs = "".join(f"## L{n}. [build] {rule}\n- Guard: `{n}.py`\n- From: .work/LESSONS.md, line {n}\n{FILED}\n" for n, rule in ((1, "Run the tests on the small kettle first"), (2, "Close the garden gate")))
        self.put("docs/LESSONS.md", docs), self.put(".kit/kit.json", '{"lessons": "docs"}')
        self.put(".work/LESSONS.md", "".join(f"## L{n}. [plan] {rule}\n- Guard: `goats.py`\n- Filed: 2026-01-05 09:00\n\n" for n, rule in (
            (1, "Never commit before the tests are green"), (2, "A gate left open lets the goats out"))))
        self.assertIn("2 lessons taken, 0 were here", self.kit("take", ".work/LESSONS.md")[1])
        self.assertTrue(self.register().rstrip("\n").startswith(docs.rstrip("\n")))
        self.assertEqual([x["id"] for x in rules.lessons()], ["L1", "L2", "L3", "L4"])
        self.assertIn("0 lessons taken, 2 were here;", self.kit("take", ".work/LESSONS.md")[1])

    def test_one_here_answers_for_one_there(self):
        moved = "- From: .work/LESSONS.md, line 1\n"
        for name, docs, mine, taken in (
                ("one number twice there", f"## L3. [build] Dry the cups\n{FILED}\n## L3. [review] Count the cups\n{FILED}", "", 2),
                ("one was renumbered there", f"## L3. [build] Dry the cups\n{FILED}\n## L4. [review] Count the cups\n{moved.strip()}, there L3\n{FILED}", "", 2),
                ("one renumbered, and here under its own", f"## L4. [review] Count the cups\n{moved.strip()}, there L3\n{FILED}", f"## L3. [review] Count the cups\n{FILED}", 0),
                ("reworded twice", f"## L1. [build] Feed the dogs\n{moved}{FILED}\n## L2. [build] Cats sleep\n{moved.strip()}, there L1\n{FILED}", f"## L1. [build] Cats sleep, feed them late\n{FILED}", 1),
                ("two like the one here", f"## L1. [build] Feed the dogs\n{moved}{FILED}\n## L1. [build] Cats sleep\n{moved}{FILED}", f"## L1. [build] Cats sleep, feed them late\n{FILED}", 1),
                ("the minute and a word, another number", f"## L2. [build] Hear the owls\n{moved}{FILED}", f"## L1. [build] Hear the dogs\n{FILED}", 1),
                ("it got this number there, and here a stranger has it", f"## L2. [build] Hear the owls\n{moved.strip()}, there L1\n{FILED}", f"## L2. [build] Hear the dogs\n{FILED}", 1),
                ("the minute, the number and a word, but none was made from the other", f"## L1. [build] Hear the owls\n{FILED}", f"## L1. [build] Hear the dogs\n{FILED}", 1)):
            with self.subTest(name):
                self.put("docs/LESSONS.md", docs), self.put(".work/LESSONS.md", mine), self.put(".work/kit/lesson.json", "{}")
                for new in taken, 0:
                    text = self.kit("take", "docs/LESSONS.md")[1]
                    self.assertIn(f"{new} lessons taken, {docs.count('## ') - new} were here;", text)
                    self.assertNotIn("word for word", text)
                    self.assertEqual((len(rules.lessons()), self.kit("check")[0]), (mine.count("## ") + taken, 0))

    def test_the_count_is_the_same_whichever_way_it_goes(self):
        lists = {".work/LESSONS.md": "- Seen: 3 times\n- Missed 2026-01-01: a\n- Missed 2026-01-02: b\n", "docs/LESSONS.md": "- Seen: 5 times\n"}
        for first in "docs", "private":                                                          # five without a reason there, two with one here
            with self.subTest(first):
                for path, rows in lists.items():
                    self.put(path, "## L1. [build] Rule of dogs\n" + rows)
                self.put(".kit/kit.json", "{}" if first == "docs" else '{"lessons": "docs"}')
                for to in (first, "private" if first == "docs" else "docs") * 2:
                    self.move(to)
                    self.assertEqual((rules.named("L1")["seen"], self.register().count("- Missed"), self.kit("check")[0] if to != first else 0), (7, 2, 0))
        self.put(".kit/kit.json", "{}")
        self.kit("take", self.put("n.md", "- **4** Feed the cats. Seen: 2 times\n")), self.kit("again", "L4", "--why", "a"), self.kit("again", "L4", "--why", "b")
        for _ in range(2):
            self.kit("take", self.put("n.md", "- **4** Feed the cats. Seen: 4 times\n"))
            self.assertEqual(rules.named("L4")["seen"], 6)

    def test_a_number_that_a_line_has_gained_is_given_to_nobody(self):
        for row in "- **4** Feed the dogs\n", "- **4, 5** Feed the dogs\n":
            self.kit("take", self.put("n.md", row))
        self.assertIn("L6 filed", self.kit("add", "Another one", "--act", "build")[1])

    def test_a_number_twice_here_stops_a_take(self):
        self.put(".kit/kit.json", '{"lessons": "docs"}')
        two = "## L3. [build] Dry the cups\n- Guard: `dry.py`\n\n## L3. [review] Count the spoons\n- Guard: `count.py`\n"
        self.put("docs/LESSONS.md", two), self.put(".work/LESSONS.md", "## L3. [review] Count the spoons\n- Guard: `new.py`\n- Guard before: `count.py`\n")
        code, text = self.kit("take", ".work/LESSONS.md")
        self.assertTrue(code and "L3 is there twice: docs/LESSONS.md:1, docs/LESSONS.md:4" in text and "next free number" in text and text.strip().count("\n") == 0, text)
        self.assertEqual(self.register(), two)
        self.put("docs/LESSONS.md", two.replace("L3. [review]", "L4. [review]"))
        self.kit("take", ".work/LESSONS.md")
        self.assertEqual([x["guard"] for x in rules.lessons()], ["`dry.py`", "`new.py`"])

    def test_the_same_rule_with_another_story_is_its_own_lesson(self):
        log = "Look at the log first."
        fall = f"## 5. The fall\n- What: the jar fell\n- Rule: {log}\n\n## 6. The flood\n- What: the bath ran over\n- Rule: {log}\n"
        code, text = self.kit("take", self.put("n.md", fall))                                    # A
        self.assertIn("L6: same rule as L5, another story", text)
        self.assertEqual(text.count("same rule as"), 1)
        self.assertIn("L6: 2 times", self.kit("again", "L6", "--why", "x")[1])
        self.assertIn("L7 filed", self.kit("add", "Paint the door", "--act", "build")[1])
        self.assertIn("- Same rule as: L5\n", self.register())
        self.assertIn("0 lessons taken, 2 were here;", self.kit("take", "n.md")[1])

    def test_the_same_rule_three_times_in_the_other_place(self):                                 # A2
        log = "Look at the log first."
        three = "".join(f"## L{n}. [{act}] {log}\n- What: {what}\n\n" for n, act, what in ((1, "build", "kitchen"), (2, "review", "bath"), (3, "build", "garden")))
        self.put(".work/LESSONS.md", three)
        self.move("docs")
        self.assertEqual([(x["id"], x["raw"]) for x in rules.lessons()], [("L1", "build"), ("L2", "review"), ("L3", "build")])
        for to in "private", "docs":
            self.assertIn("0 lessons taken, 3 were here;", self.move(to))
        (self.main / "docs/LESSONS.md").unlink(), self.put(".kit/kit.json", '{"lessons": "docs"}')
        self.kit("add", "Paint the door", "--act", "build", "--from", "x"), self.kit("take", ".work/LESSONS.md")
        self.assertEqual([len(re.findall("Same rule as", rules._block(x, "1", "x", (), str))) for x in rules._own(self.register())[0]], [0] * 4)

    def test_two_lines_of_one_file_that_look_alike(self):
        for name, rows, want in (("no rule at all", "## 5.\n- Guard: `a.py`\n\n## 6.\n- Guard: `b.py`\n", 2), ("only a sign differs", "- **5** Keep it < 5\n- **6** Keep it > 5\n", 2),
                                 ("word for word", "- **5** Dry the cups. Check: `a.py`\n- **6** Dry the cups. Check: `b.py`\n", 1)):
            with self.subTest(name):
                self.put(".work/LESSONS.md", "# Lessons\n"), self.put(".work/kit/lesson.json", "{}")
                text = self.kit("take", self.put("n.md", rows))[1]
                self.assertEqual(([x["id"] for x in rules.lessons()], "L6 is L5 here, word for word" in text), (["L5", "L6"][:want], want == 1), text)
                self.assertTrue("a.py" in self.register() and "b.py" in self.register() or "sign" in name)
                self.assertEqual(self.kit("add", "Something else", "--act", "build")[1][:3], "L7 ")

    def test_changed_on_both_sides_both_hold(self):
        def changed(text, guard, act):
            self.kit("guard", "L1", f"`{guard}.py`"), self.kit("tag", "L1", "--act", *act.split())
            return self.register()
        self.put(".work/LESSONS.md", "## L1. [build] Rule of dogs\n- Guard: `old.py`\n")
        self.move("docs")
        changed("", "docs", "plan")
        self.put(".kit/kit.json", "{}")
        changed("", "mine", "review")
        text = self.kit("take", "docs/LESSONS.md")[1]
        self.assertIn("Changed here and there: L1", text)
        for to in "private", "docs", "private":                                                  # both hold in either place, and it is said once
            x, = rules.lessons()
            self.assertEqual((x["guard"], {a for a, _ in x["acts"]}), ("`mine.py`", {"review", "plan"}))
            self.assertIn("- Guard before: `docs.py`", self.register())
            self.assertNotIn("Changed here and there", self.move("docs" if to == "private" else "private"))
            self.assertEqual(self.kit("check")[0], 0)

    def test_what_only_one_side_knows(self):
        first = "## L1. [build] Rule of dogs\n"
        for name, here, there, want in (
                ("acts made fewer there", "## L1. [build plan] Rule of dogs\n", first + "- Acts before: build plan\n", ("build", "", 1)),
                ("acts made more there", first, "## L1. [build review] Rule of dogs\n", ("build review", "", 1)),
                ("a count without its reasons", first, first + "- Seen: 5 times\n", ("build", "", 5)),
                ("one reason twice on one day", first + "- Seen: 2 times\n- Missed 2026-02-03: it ate\n", first + "- Seen: 4 times\n" + "- Missed 2026-02-03: it ate\n" * 3, ("build", "", 4)),
                ("a check, none here", first, first + "- Guard: `a.py`\n", ("build", "`a.py`", 1))):
            with self.subTest(name):
                self.put(".work/LESSONS.md", here)
                file = self.put("in/LESSONS.md", there)
                text = self.kit("take", file)[1]
                self.assertTrue("1 of them brought up to date: L1" in text and "Changed here and there" not in text, text)
                x, = rules.lessons()
                self.assertEqual(((x["raw"], x["guard"], x["seen"]), self.register().count("it ate")), (want, there.count("it ate")))
                before = self.register()
                self.assertIn("0 lessons taken, 1 were here;", self.kit("take", file)[1])
                self.assertEqual(self.register(), before)
        twins = "## L1. [build] Rule of dogs\n- Guard: `a.py`\n\n## L2. [plan] Rule of dogs\n- Guard: `b.py`\n"     # made so by hand: each is itself
        self.put(".work/LESSONS.md", twins)
        self.assertIn("0 lessons taken, 2 were here;", self.kit("take", self.put("in/LESSONS.md", twins))[1])
        self.assertEqual(self.register(), twins)

    def test_every_count_at_once(self):
        self.put(".work/LESSONS.md", REGISTER)
        self.at_once(8, lambda n: rules.again("L2", f"why {n}"))
        self.assertEqual(rules.named("L2")["seen"], 9)

    def test_a_list_in_the_other_place_is_named_and_can_be_taken(self):
        old = self.put("docs/LESSONS.md", REGISTER + "\n## Declined\n- x (declined: y)\n")
        self.assertIn("7 lessons that nobody is told", self.kit("check")[1])
        self.assertIn("7 lessons that nobody is told", self.kit("for", "build")[1])
        self.kit("take", old)
        self.assertNotIn("nobody is told", self.kit("check")[1])
        want, got = rules.parse(REGISTER), rules.parse(self.register())
        self.assertEqual([[x[k] for k in ("id", "acts", "rule", "guard", "seen")] for x in got],
                         [[x[k] for k in ("id", "acts", "rule", "guard", "seen")] for x in want])
        self.assertIn("- x (declined: y)", self.register())

    def test_check_names_what_nobody_filed(self):
        self.put(".work/LESSONS.md", REGISTER.replace("[build:reviewer]", "[brew]") + "\n## L3. [build] Another three.\n")
        report = self.put(".work/tea/report.md", "- lesson candidate: Dry the spoons | check: `tests/test_dry.py`\n- Lesson candidate: Never pour over the cat.\n"
                                                 "- lesson candidate: <one line>\n")
        self.put(".work/tea/review-1.md", "lesson candidate: Air the room\n")
        old = self.put(".work/old/report.md", "- lesson candidate: Long gone\n")
        os.utime(old, (time.time() - 40 * 86400,) * 2)
        self.put(".work/coordinator-log.md", f"{DAY} 10:00 LESSON Weigh the sugar\n")
        code, text = self.kit("check")
        self.assertEqual(code, 1)
        for want in ("L2: brew", "L3 is there twice", "2 without an act", "L6-7", "report.md:1: not filed: Dry the spoons", "review-1.md:1: not filed: Air the room", "Weigh the sugar"):
            self.assertIn(want, text)
        self.assertNotRegex(text, "Long gone|not filed: Never pour|one line")
        self.kit("decline", "Dry the spoons", "they dry alone")
        self.kit("add", "Weigh the sugar", "--act", "build")
        self.kit("add", "Air the room", "--act", "build", "--guard", "`tests/test_air.py`")
        self.assertNotIn("not filed", self.kit("check")[1])
        self.assertLess(self.register().index("Weigh the sugar"), self.register().index("## Declined"))
        self.assertTrue(report.is_file())

    def test_the_command_that_declines_does_it_as_it_is_printed(self):
        long = "Dry the spoons before the forks, for the drawer sticks when it is wet, unless the oven is on"
        for text in ("Dry the spoons", long, long + ". And the knives; " * 20, "Say \"dry\" and `wet` in $HOME of C:\\cups, not \u201csoaked\u201d, " + long,
                     "\"Dry\" comes first", "Dry `touch ran` first", "Dry $(touch ran) first, at $HOME", "--dry is no option", "\u0421\u0443\u0448\u0438 \u043b\u043e\u0436\u043a\u0438 " + long):
            with self.subTest(text[:50]):
                self.put(".work/LESSONS.md", REGISTER)
                self.put(".work/tea/report.md", f"- lesson candidate: {text}\n")
                command = re.search(r"`kit lesson (decline \"[\w ]+\") \"<why>\"`$", self.kit("check")[1].splitlines()[-1])  # a shell runs what stands in `` or $()
                self.assertTrue(command, self.kit("check")[1])
                self.assertEqual(self.kit(*shlex.split(command[1]), "they dry alone")[0], 0)
                self.assertNotIn("not filed", self.kit("check")[1])


class Owed(World):
    def test_a_check_counts_when_it_stands_on_main(self):
        self.put("tests/test_tea.py", "def test_kettle_is_plugged(): pass\n# lesson 1's guard\n")
        self.put("tools/pour.py", "ACTS = ('milk', \"tea\")\n" + "\n" * 60 + "refuse_cold()\n")
        self.put("tools/watch.py", "say('WATCH[cold-tea]')\n")
        self.put("docs/how.md", "warm-cups test_only_in_a_doc\n")
        self.put("docs/specs/done/old-batch.md", "x")
        self.commit("Merge warm-pot: the pot")
        sha = git(self.main, "rev-parse", "--short=9", "HEAD")
        lane = self.lane("side")
        self.put("tests/test_side.py", "def test_side(): pass\n", lane)
        self.commit("side", lane)
        table = (
            ("words, but the code names it", "held"),  # the first, for `lesson 1's guard`
            ("`test_kettle_is_plugged`", "held"), ("tests/test_tea.py", "held"), ("`tests/test_tea.py:1`", "held"),
            ("`tests/test_tea.py:99`", "missing"), ("`tools/pour.py:62` `refuse_cold`", "held"), ("`tools/pour.py:2` (`refuse_cold`)", "missing"),
            ("`pour.py tea`", "held"), ("`python tools/pour.py cat`", "missing"), ("owed, `pour.py cat` refuses it", "missing"),
            ("owed, `pour.py tea` does it", "there"), ("to-do in `tools/pour.py`", "promised"), ("candidate, `tools/new.py`", "missing"),
            ("`WATCH[cold-tea]`", "held"), ("owed: `WATCH[hot-tea]`", "missing"), ("lane `warm-pot`", "held"), ("row `cold-pot`", "missing"),
            ("fixed-by old-batch", "held"), ("fixed-by nobody", "missing"), (f"commit `{sha}`", "held"), ("commit `0123abc`", "missing"),
            ("`tests/test_side.py`", "missing"), ("test_only_in_a_doc", "missing"), ("`docs/how.md`", "words"), ("`docs/gone.md`", "missing"),
            ("the coordinator looks", "words"), ("owed", "promised"), ("none", "none"),
            ("none yet; to-do: a line in the watch", "promised"), ("none owed", "none"), ("commit `%s` 'warm-cups'" % sha, "held"),
            ("commit `%s` 'cold-cups'" % sha, "missing"), ("", "none"), ("`.work/x.py` and `~/y.py`", "words"),
            ("`kit lesson`", "held"), ("`kit brew`", "missing"))
        self.put(".work/LESSONS.md", "".join(f"## L{n}. [build] Rule {n}\n" + (f"- Guard: {guard}\n" if guard else "")
                                            for n, (guard, _) in enumerate(table, 1)))
        got = {x["id"]: x["state"] for x in guards.judge(rules.lessons(), self.main)}
        for n, (guard, want) in enumerate(table, 1):
            with self.subTest(guard):
                self.assertEqual(got[f"L{n}"], want)

    def test_the_most_repeated_first_and_words_only_once_they_failed(self):
        self.put(".work/LESSONS.md", "## L1. [build] A\n- Guard: owed\n\n## L2. [build] B\n- Guard: somebody looks\n- Seen: 4 times\n\n"
                                    "## L3. [build] C\n- Guard: somebody looks\n\n## L4. [build] D\n\n## L5. [build] E, the same as lesson 4\n- Also: L40\n\n"
                                    "## L6. [build] F repeats L40 and L4\n- Guard: `gone.py`\n")
        self.commit("lessons")
        self.assertEqual(self.ids("\n".join(rules.owed())), ["L2", "L4", "L5", "L6", "L1"])
        code, text = self.kit("owed", "--all")
        self.assertEqual((code, self.ids(text)), (0, ["L2", "L4", "L5", "L6", "L1", "L3"]))
        self.assertIn("gone.py", text)


OTHER = """# Notes
- 7 2026-01-05 Read the label. Guard: owed, `label.py`.
- **8, 9** Shut the lid. Check: `lid.py:3`
  Seen: 3 times, x
- 9 addendum: also at night
- Repeats 8: once more
- **(2026-01-06)** A line without a number.
## 10. The fall (2026-01-07)
- What: it fell.
- Rule: Tie the jar to the shelf.
- Guard: none

## Index
| 11 | done long ago |
"""


class Taken(World):
    def test_each_number_once_and_twice_adds_nothing(self):
        self.put(".work/LESSONS.md", "# Lessons\n\n## L8. [build] Something else.\n\n## Declined\n- x (declined: y)\n")
        file = self.put(".work/notes.md", OTHER)
        code, text = self.kit("take", file)
        self.assertEqual(code, 0)
        self.assertIn("L11 is none: done long ago", text)
        there = {x["id"]: x for x in rules.parse(self.register())}
        self.assertEqual({n: (x["also"], x["rule"]) for n, x in there.items()}, {
            "L8": ([], "Something else."), "L7": ([], "2026-01-05 Read the label."), "L9": (["L8"], "Shut the lid."),
            "L10": ([], "Tie the jar to the shelf."), "L12": ([], "(2026-01-06) A line without a number.")})
        self.assertEqual((there["L7"]["guard"], there["L7"]["filed"], there["L9"]["guard"], there["L9"]["seen"]),
                         ("owed, `label.py`.", "2026-01-05", "`lid.py:3`", 4))
        self.assertIn("also at night", str(there["L9"]["rest"]))
        self.assertIn("it fell.", str(there["L10"]["rest"]))
        self.put(".work/notes.md", OTHER.replace("Read the label", "Read every label") + "- **8** One more clash.\n")
        text = self.kit("take", file)[1]                      # 8 stands under `Also` here, and says something else; 7 is reworded: in doubt new
        self.assertTrue("2 lessons taken, 3 were here;" in text and "L7 is another lesson here, so it is L13 now" in text and "so it is L14 now" in text, text)
        before = self.register()
        self.assertIn("0 lessons taken, 5 were here", self.kit("take", file)[1])
        self.assertEqual(self.register(), before)
        self.assertIn("L15 filed", self.kit("add", "A new one of mine", "--act", "build")[1])
        self.put("in/two.md", "- **8** A clash.\n")
        self.assertIn("so it is L31 now", self.kit("take", "in/two.md", self.put("in/more.md", "- **30** Of another file.\n"))[1])
        self.assertIn("L30", [x["id"] for x in rules.lessons()])
        self.assertIn("1 lessons taken", self.kit("take", self.put("in/two.md", "- **8** A clash, reworded.\n"))[1])

    def test_a_password_stays_out_and_a_sentence_stays_whole(self):
        value = "hG7" + "kQ2pLz9w"
        file = self.put("in/x.md", f"- **1** The login has password: {value} today.\n- **2** The last pass: green, and a key is missing.\n"
                                   f"- **3** pass: {value}\n")
        text = self.kit("take", file, "--act", "build:builder")[1]
        self.assertIn("L1, L3", text)
        self.assertNotIn(value, self.register())
        self.assertIn("[build:builder] The last pass: green, and a key is missing.", self.register())

    def test_forms(self):
        for text, want in (("## L3. [build] A rule\n", [(["3"], "A rule")]), ("12. A rule\n", [(["12"], "A rule")]),
                           ("- **4 (2026-01-01)** A rule\n", [(["4"], "(2026-01-01) A rule")]),
                           ("## Known mistakes\n- One\n- Two\n  more\n## Other\n- no\n", [([], "One"), ([], "Two more")]),
                           ("- **6** One\n```\n## 7. in code\nRule: x\n```\nafter\n| 8 | a cell |\n", [(["6"], "One ``` ## 7. in code Rule: x ``` after | 8 | a cell |")]),
                           ("- **6** Rule (sharper now): Two\n", [(["6"], "Two (sharper now)")]),
                           ("## 5. Head\n- Repeats 2026-01-01 in spirit\n", [(["5"], None)]), ("just words\n", [])):
            with self.subTest(text):
                got = [(x["ids"], x["rule"]) for x in take.read(text)[0]]
                self.assertEqual([(i, r if w is not None else None) for (i, r), (_, w) in zip(got, want)] if len(got) == len(want) else got, want)
        for text, want in (("Guard to-do: x", "owed: x"), ("-> guard to-do: x", "owed: x"), ("Guard owed, built: x", "built: x"), ("Guard (to-do): x", "(to-do) x"),
                           ("Guard (the cook's): x", "(the cook's) x"), ("Guard now: x", "now: x"), ("Check owed: x", "owed: x"),
                           ("Guard owed (the cook): x", "owed: (the cook) x"), ("guard: none (to-do: x)", "none (to-do: x)")):
            self.assertEqual(take.read(f"- **1** A rule. {text}\n")[0][0]["guard"], want, text)
        self.kit("take", self.put("in/b.md", "## 9. [no act] A title\n"))
        self.assertEqual([(x["acts"], x["bad"], x["rule"]) for x in rules.parse(self.register())], [([], [], "[no act] A title")])
        self.assertIn("line 1", self.kit("take", self.put("in/t.md", "| 3 | a | b | c |\n\n- **4** x\n"))[1])
        for argv in (("in/none.md",), (self.put("in/y.md", "words"),), (self.put(".work/LESSONS.md", REGISTER),),
                     (self.put("in/z.md", OTHER), "--act", "brew")):
            self.assertTrue(self.kit("take", *argv)[0], argv)


if __name__ == "__main__":
    unittest.main()
