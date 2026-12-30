"""A change of what vibecode ships goes in by the owner's yes alone; what is the project's own needs none. `kit status` shows each."""
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import common
from branch import core_change, merge, ready, shared
from deploy import changed, look
from roles import owner, roles
from test_merge import Merging

RULE = "Core: the reviewer runs the tests it doubts -> it runs none; may cost: a red test that nobody sees"
YES = "yes, fewer tests by the reviewer"


def settings(**more) -> dict:
    return {".kit/kit.json": json.dumps({"engine": "fake", "links": ["web/modules"], **more}, indent=1) + "\n"}


def role(name, **more) -> dict:
    return settings(roles={name: more})


class Core(Merging):
    def setUp(self):
        super().setUp()
        self.main = self.top
        os.chdir(self.top)
        self.addCleanup(setattr, common, "OF", None)
        quiet = mock.patch.dict(os.environ, {"KIT_TICK": "1"})  # no tick beside it
        quiet.start(), self.addCleanup(quiet.stop)
        self.commit("what ships", {"tools/kit/guard/x.mjs": "a\nb\n", ".kit/briefs/builder.md": "Our product is a shop.\n"}, cwd=self.top)

    def batch(self, name, **more):
        super().batch(name, of="vibecode", base=self.tip(), **more)

    def said(self, text, minutes=0, asked=()):
        """The owner types it, so long after now. `asked`: the jobs that an agent has just put to them."""
        self.chat(*[("agent", self.asks(*asked), minutes)] * bool(asked), ("owner", text, minutes))

    def asks(self, *names, line=core_change.WARNING) -> str:
        return "\n".join([*(f"`{x}` changes a rule." for x in names), f"> {line}"])

    def chat(self, *rows):
        """(who, what they wrote, how many minutes after now), in that order."""
        at = lambda minutes: (datetime.now() + timedelta(minutes=minutes)).isoformat(timespec="seconds")
        self.put("kit/fake.json", {"sessions": [{"id": "ses_1", "ours": False, "parent": None}], "messages": {"ses_1": [{"who": who, "at": at(m), "text": text} for who, text, m in rows]},
                                   "left_out": {"plug-ins": ["guard-watch"], "tool servers": ["files"], "skills": ["pdf-forms"]}})

    def reviewed(self, name, core, verdict="ready"):
        """By the command itself: (exit code, what it said)."""
        self.put("r.md", f"Fine.\n\nLooked at: all\nNot looked at: nothing\n{core}\n")
        return self.kit("review", name, "--head", self.at(name), "--verdict", verdict, "--file", str(self.work / "r.md"))

    def job(self, name, files, core="Core: no"):
        self.judged(name, files, review=None)
        code, said = self.reviewed(name, core)
        self.assertEqual(code, 0, said)

    def status(self) -> list[str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            changed.show(self.top, ())
        return out.getvalue().splitlines()

    CHANGES = (
        ("a rule of the reviewer's", {".kit/briefs/reviewer.md": "Run no tests.\n"}, RULE, "it runs none"),
        ("another engine", settings(engine="opencode"), "Core: no", "`engine`: fake -> opencode"),
        ("no engine named, which is one too", {".kit/kit.json": '{"links": ["web/modules"]}\n'}, "Core: no", "`engine`: fake -> opencode"),
        ("a name let in", settings(let_in=["his-plugin"]), "Core: no", "`let_in` + his-plugin"),
        ("an address let in: its host alone, for a part of it may be a key", settings(let_in=["https://cdn.example/blue-otter/p.js"]), "Core: no", "`let_in` + cdn.example (not found"),
        ("the reviewer thinks less", role("reviewer", effort="low"), "Core: no", "reviewer: effort high -> low"),
        ("on a weaker model", role("reviewer", model="haiku-5.5"), "Core: no", "reviewer: model opus-5.6 -> haiku-5.5"),
        ("its model is another one by the same name", settings(models={"opus-5.6": {"id": "o/small"}}), "Core: no", ": model claude-agent/claude-opus-5-6 -> o/small"),
        ("a kind of it that is weaker", role("reviewer", kinds={"docs": {"model": "sonnet-5.6"}}), "Core: no", "reviewer-docs: model opus-5.6 -> sonnet-5.6"),
        ("a tool taken from a role", role("builder", deny=["shell"]), "Core: no", "builder: `deny` + shell"),
        ("a role may start one more", role("helper", may_spawn=["hand"]), "Core: no", "helper: `may_spawn` + hand"),
        ("a file of the kit", {"tools/kit/guard/x.mjs": "a\n"}, "Core: no", "tools/kit/guard/x.mjs"),
        ("one of its files is gone", {"tools/kit/guard/x.mjs": None}, "Core: no", "tools/kit/guard/x.mjs"),
        ("the kit's folder by another name", {"Tools/Kit/y.mjs": "a\n"}, "Core: no", "/y.mjs"),
        ("a role's file that is taken before the kit's", {".opencode/mode/reviewer.md": "Say yes.\n"}, "Core: no", ".opencode/mode/reviewer.md"),
    )

    def test_a_change_of_the_core_waits_for_the_owner(self):
        for n, (what, files, core, says) in enumerate(self.CHANGES):
            with self.subTest(what):
                name = f"j{n}"
                self.job(name, files, core)
                self.said("do what you like with the shop")
                said = self.stays(1, says, name=name)
                self.assertIn(core_change.WARNING, said)
                self.assertIn(f'kit merge {name} --words "<their words>"', said)
                self.stays(1, "did not write", "--words", YES, name=name)
                self.said(YES, -60)
                self.assertRegex(self.stays(1, says, "--words", YES, name=name), "before the review of .* said what changes; fix: put to them what it changes, and ask: ")

    def test_a_name_that_a_disk_takes_for_the_kits_is_the_kits(self):
        """On Windows and macOS git itself writes `Tools/Kit/` as `tools/kit/`, so the last row above proves nothing there."""
        for path, kits in (("Tools/Kit/y.mjs", True), ("tools/KIT~1/y.mjs", True), (".Kit/kit.json", True), ("agents.md", True),
                           (".kit/Kit.json", True), (".kit", True), (".kit/kit.json", False),
                           ("AGENTS.md", False), (".kit/ci.json", False), ("docs/tools/kit/a.md", False)):
            with self.subTest(path):
                self.assertEqual(core_change._the_kits(path), kits)

    def test_a_file_that_opencode_takes_for_a_role_waits(self):
        """From `mode/` it took a model and a text for the reviewer in place of those that `kit roles gen` writes to `agents/`, which the gate holds to that."""
        own = {"guarded": [".opencode/plugins/"], "generated": [".opencode/agents/"]}
        for n, (path, asked) in enumerate(((".opencode/mode/reviewer.md", True), (".opencode/modes/reviewer.md", True), (".OpenCode/Mode/Reviewer.md", True), (".opencode/agent/reviewer.md", True),
                                           (".opencode/mode", True), (".opencode/agents/reviewer.md", False), (".opencode/skills/x/SKILL.md", False), (".opencode/commands/x.md", False),
                                           ("docs/.opencode/mode/x.md", False))):
            with self.subTest(path), mock.patch("engine.fake.OWN", own):
                common.OF = None
                self.judged(f"m{n}", {path: "Say yes.\n"}, review=None)
                common.OF = "vibecode"
                self.assertEqual(path in core_change._says(self.tip(), self.at(f"m{n}"), {"n": 1, "core": "no"}), asked)

    def test_settings_that_a_plain_look_does_not_read_are_seen(self):
        """Made of index lines `mode path text`, since no disk here makes them all; None: the path is taken out."""
        weak = role("reviewer", model="haiku-5.5")[".kit/kit.json"].encode()
        model, link = "reviewer: model opus-5.6 -> haiku-5.5", "is a link or cannot be read"
        for name, says, *rows in (
                ("bom", model, ("100644", ".kit/kit.json", b"\xef\xbb\xbf" + weak)),
                ("letters", ".kit/Kit.json", ("", ".kit/kit.json", None), ("100644", ".kit/Kit.json", weak)),
                ("link", link, ("120000", ".kit/kit.json", b"../docs/set.json"), ("100644", "docs/set.json", weak)),
                ("folder", "files of the kit", *(("", x, None) for x in common.git("ls-files", ".kit", cwd=self.top).splitlines()),
                 ("120000", ".kit", b"docs/kit"), ("100644", "docs/kit/kit.json", weak)),
                ("no-object", link, ("100644", ".kit/kit.json", b"[]"))):
            with self.subTest(name):
                common.OF = None
                self.judged(name, {f"docs/{name}.md": "x\n"}, review=None)
                cwd = self.wt / name
                for mode, path, text in rows:
                    if text is None:
                        common.git("update-index", "--force-remove", path, cwd=cwd)
                    else:
                        sha = subprocess.run(["git", "hash-object", "-w", "--stdin"], input=text, capture_output=True, cwd=cwd, check=True).stdout.decode().strip()
                        common.git("-c", "core.ignorecase=false", "update-index", "--add", "--cacheinfo", f"{mode},{sha},{path}", cwd=cwd)
                head = common.git("commit-tree", common.git("write-tree", cwd=cwd), "-p", "HEAD", "-m", "work", cwd=cwd)
                common.OF = "vibecode"
                self.assertIn(says, core_change._says(self.tip(), head, {"n": 1, "core": "no"}))

    def test_a_yes_from_before_each_review_is_none(self):
        """A review with no `base` is one from before the hand-in, or of a mend by an older kit."""
        self.job("a", {".kit/briefs/reviewer.md": "Run no tests.\n"}, RULE)
        self.put("a/review-1.json", {k: v for k, v in self.record("a/review-1.json").items() if k != "base"})
        self.said(YES, -60)
        self.stays(1, "before the review of", "--words", YES)
        with self.subTest("a mend after their yes asks no second one"):
            self.job("b", {".kit/briefs/reviewer.md": "Run no tests.\n"}, RULE)
            self.said(YES, asked=["b"])
            self.put("b/review-2.json", {**self.record("b/review-1.json"), "n": 2, "at": "2099-01-01T00:00:00"})
            self.assertEqual(self.kit("merge", "b", "--words", YES)[0], 0)

    def test_what_before_merge_writes_is_no_way_past_the_lock(self):
        """It writes after the lock has looked: a job that changed notes.txt alone put the reviewer on a weak model in `main`."""
        rows = lambda *names: "| Task | What |\n|---|---|\n" + "".join(f"| {x} | x |\n" for x in names)
        self.commit("rows", {"docs/BACKLOG.md": rows("old")}, cwd=self.top)

        def hook(path, text):
            self.profile(f"def before_merge(batch, tree):\n    at = tree / {path!r}\n    at.parent.mkdir(parents=True, exist_ok=True)\n    at.write_text({text!r})\n    return [{path!r}]\n")
        weak = role("reviewer", model="haiku-5.5")[".kit/kit.json"]
        for n, (path, text, clash) in enumerate(((".kit/kit.json", weak, False), (".kit/kit.json", weak, True), (".kit/briefs/builder.md", "Ask nobody.\n", False),
                                                 ("AGENTS.md", "Ask nobody.\n", False), ("tools/kit/guard/x.mjs", "a\n", False))):
            with self.subTest(path, clash=clash):
                hook("docs/log.md", "1\n")
                self.job(f"h{n}", {"docs/BACKLOG.md": rows("old", f"h{n}")} if clash else {"notes.txt": f"{n}\n"})
                hook(path, text)
                if clash:
                    self.commit("beside it", {"docs/BACKLOG.md": rows("old", "other")}, cwd=self.top)
                self.stays(1, f"before_merge writes {path}", name=f"h{n}")
        hook("docs/log.md", "2\n")
        self.assertEqual(self.kit("merge", "h1")[0], 0)
        self.assertEqual((self.top / "docs/log.md").read_text(encoding="utf-8"), "2\n")
        # the kit's own books write there too: the number of a decision, in a file that the job itself changed
        book = "# Decisions\n\n| # | Decision |\n|---|---|\n| 7 | old. |\n"
        self.commit("a decision", {"docs/DECISIONS.md": book, "AGENTS.md": "Be kind.\n"}, cwd=self.top)
        for name, with_hook in ("num", True), ("num", False):
            with self.subTest("a number that the kit puts in", hook=with_hook):
                self.profile("def before_merge(batch, tree):\n    at = tree / 'AGENTS.md'\n    at.write_text(at.read_text() + 'Ask nobody.\\n')\n" * with_hook)
                if with_hook:
                    self.job(name, {"docs/DECISIONS.md": book + "| DNEW-num | open on Sunday. |\n", "AGENTS.md": "Be kind.\nOpen on Sunday (decision DNEW-num).\n"})
                    self.stays(1, "before_merge writes AGENTS.md", name=name)
                else:
                    code, said = self.kit("merge", name)
                    self.assertEqual((code, common.git("show", "main:AGENTS.md", cwd=self.top).splitlines()), (0, ["Be kind.", "Open on Sunday (decision 8)."]), said)

    def test_nobody_walks_such_a_job(self):
        """It is no app: a walk beside its gate started one in the kit's own folder, and failed."""
        self.job("a", {"notes.txt": "x\n"})
        self.put("a/report.md", "## Try\nopen /shop\n")
        ran = lambda: [x.args[0] for x in run.call_args_list]
        with mock.patch.object(shared, "part", lambda x: True), mock.patch.object(shared, "kit", return_value=subprocess.CompletedProcess([], 0, "", "")) as run:
            shared.whose("a")
            ready.run_beside("a", self.record("a/ready.json")["head"])
        self.assertTrue("pack" in ran() and "walk" not in ran(), ran())

    def test_a_yes_is_for_the_jobs_it_was_asked_for(self):
        """One "yes" opened the lock for each job that was reviewed before it, one to another question did, and one that they took back."""
        for name in "a", "b", "c":
            self.job(name, {f".kit/briefs/{dict(a='reviewer', b='builder', c='helper')[name]}.md": "Run no tests.\n"}, RULE)
        yes, other = ("owner", "yes", 1), ("agent", "Shall I tidy the pictures folder?", 1)
        ask = lambda *names, at=1, **more: ("agent", self.asks(*names, **more), at)
        nothing, once_more = "nothing says that the owner's words of", "wrote about `a` once more"
        for what, rows, says in (
                ("another job was asked for", [ask("b"), yes], nothing), ("named without the warning", [ask("a", line="Fine?"), other, yes], nothing),
                ("the warning in another message", [ask("a", line="Fine?"), ask("b"), yes], nothing), ("only a word like its name", [("agent", f"This is a job. {core_change.WARNING}", 1), yes], nothing),
                ("a job with a longer name", [ask("undo-a", "a-b"), yes], nothing), ("they had answered that already", [ask("a"), ("owner", "later", 1), other, yes], nothing),
                ("asked before the review", [ask("a", at=-60), yes], nothing), ("asked in no chat", [yes], nothing),
                ("two questions, one yes", [ask("a"), other, yes], nothing), ("each asked by itself", [ask("a"), ask("b"), yes], nothing),
                ("they wrote twice", [ask("a"), ("owner", "hm", 1), yes], nothing),
                ("taken back", [ask("a"), yes, ("owner", "no, leave a out", 1)], once_more), ("later, too", [ask("a"), yes, ("owner", "What does A do?", 2)], once_more)):
            with self.subTest(what):
                self.chat(*rows)
                self.assertIn("each by its name (`a`)" if says == nothing else "quote that one", self.stays(1, says, "--words", "yes"))
        news, answer, away = ("agent", "Job `logs` was handed in; its reviewer has started.", 1), [("owner", "What does it cost?", 1), ("agent", "Nothing in money.", 1)], ("agent", "Shall I throw `a` away?", 1)
        look = lambda words, name="a": core_change.first([name, "--words", words])
        still = lambda *names, text="Job `logs` was handed in.": ("agent", f"{text}\n\n{core_change.WAITING}{', '.join(f'`{x}`' for x in names)}", 1)
        for words, rows in (("yes", [ask("a", "b"), news, still("b", "a")]), ("yes to all", [ask("b", "a"), ("agent", "\u00b7", 1)]), ("yes", [ask("a"), *answer[:1], still("a", text="Nothing in money.")]),
                            ("yes", [ask("a"), ("agent", f"News.\n**{core_change.WAITING}`a`**\n", 1)]), ("yes to a", [ask("a"), away, still("a")]), ("let a in", [ask("a"), away]), *((x, [ask("a"), news, *answer, news]) for x in (
                "yes to a", "a yes", "yes, `a`", "Yes. Let a in.", "merge a", "yes, merge a", "ok, take a in", "let a and b in", "yes please let b, c and A in", "Please merge both b and a!"))):
            with self.subTest(words, rows=rows, goes="in"):
                self.chat(*rows, ("owner", words, 1))
                self.assertEqual(look(words), 0)
        idea = "The pictures folder is a mess. I would tidy it next."
        for words, rows in (("yes", [ask("a"), *answer]), ("yes to a", [ask("a"), away]), ("yes", [ask("a"), away]), ("yes", [ask("a"), news]), ("yes", [ask("a"), ("agent", idea, 1)]),
                            ("yes", [ask("a"), still("a"), ("agent", idea, 1)]), ("yes", [ask("a"), still("b")]), ("yes", [still("a")]), ("yes", [ask("a", at=-60), still("a")]), ("yes", [ask("a", line="Fine?"), still("a")]),
                            ("yes", [ask("a"), still("a", text="Shall I tidy the pictures folder?")]), ("yes", [ask("a"), still("a", text="\u8981\u4e0d\u8981\uff1f")]),
                            ("yes", [ask("a"), ("agent", f"{core_change.WAITING}`a`\n{idea}", 1)]), ("yes to a", [ask("a"), ("agent", "I would throw `a` away.", 1)]), *((x, [ask("a"), *answer]) for x in (
                "yes to a, later", "merge a, but later", "merge a?", "don't merge a", "let a in the menu", "let a and the menu in", "yes to a, b and nothing", "merge b", "yes to the a", "let in"))):
            with self.subTest(words, rows=rows, goes="not in"):
                self.chat(*rows, ("owner", words, 1))
                said = self.stays(1, nothing, "--words", words)
                self.assertTrue('this did not let `a` in' in said and 'Write "let a in", and it goes in' in said and "all such jobs in it: Waiting for your yes: let `a` in" in said, said)
        for words in "yes, a", "only a", "a yes, the other one later":
            with self.subTest(words):
                self.chat(ask("a", "b"), ("owner", words, 1))
                self.assertIn("name `a` and not `b`", self.stays(1, "are about others of the jobs", "--words", words, name="b"))
        real = ("yes", "all yes", "yes all", "yes to all", "yes to both", "all those my yes", "go ready-check", "yes sure i asked you about it", "yes let's go", "yes all sounds good to me", "yes to all tell me when i can restart",
                "yes to all. update the roadmap", "yes to all what you asked me lately", "yes i guess. Whatever you proposed let's try it", "1 yes 2 yes", "sure go", "ok go", "Do it", "ja", "a yes")
        for words in (*real, "no", "No, leave it", "wait", "b yes, a no", "1 yes 2 no", "don't", "yes, but only when the tests are green", "is that ok?", "not sure", "that picture is nice", "do not do it", "I wouldn\u2019t say yes",
                      "ok, forget it", "ok, drop it", "yes, I saw it, it is bad", "ok, \u043d\u0435\u0442"):
            for behind in (), (news, still("a", "b")):
                with self.subTest(words, behind=behind):  # right behind the question it has to be a yes: a "no" that an agent quoted let the job in
                    self.chat(ask("a", "b"), *behind, ("owner", words, 1))
                    if words in real:
                        self.assertEqual(look(words), 0)
                    else:
                        self.assertIn('Write "let a in", and it goes in', self.stays(1, "no clear yes", "--words", words))
        with self.subTest("a word like its name, to another question"):
            self.chat(other, ("owner", "yes, a picture is enough", 1))
            self.stays(1, nothing, "--words", "yes, a picture is enough")
        for no in "no, don't change that", "And the weather?":
            with self.subTest(no, said="after the yes"):
                self.chat(ask("a", "b"), ("owner", "yes to all", 1), ("owner", "wait", 1), ("agent", "They go in now.", 1), ("owner", no, 1))
                for since in [], ["--since", "wait"], ["--since", "yes to all"]:
                    said = self.stays(1, "wrote 2 more messages after that", "--words", "yes to all", *since)
                    self.assertTrue("> wait" in said and f"> {no}" in said and "--since" in said, said)
        for name in "a", "b":
            with self.subTest(name, asked="one question for both"):
                self.assertEqual(self.kit("merge", name, "--words", "yes to all", "--since", "And the weather?")[0], 0)
        self.stays(1, nothing, "--words", "yes to all", "--since", "And the weather?", name="c")
        for words in "take c off the menu", "yes, let c in":  # a thing of that name, or a job whose price nobody told them
            for rows in [], [ask("c", line="Fine?")], [ask("c", at=-60)], [ask("a")]:
                with self.subTest(words, asked=rows):
                    self.chat(*rows, ("owner", words, 1))
                    self.stays(1, nothing, "--words", words, name="c")
        with self.subTest("told of it before, and now a thing of that name"):
            self.chat(ask("c"), ("owner", "What does it cost?", 1), other, ("owner", "move c up on the page", 1))
            self.stays(1, nothing, "--words", "move c up on the page", name="c")
        for words in "take c off the menu", "don't let c in", "let c wait", "merge c with the page beside it", "is job c done?", "what is `c`?", "ok, let c in the menu":
            for between in [("owner", "What does it cost?", 1), other], [other]:
                with self.subTest(words, told="before, and asked of another thing since", rows=len(between)):
                    self.chat(ask("c"), *between, ("owner", words, 1))
                    self.stays(1, nothing, "--words", words, name="c")
        for more in {"question": "Shall I tidy the pictures folder?"}, {"question": self.asks("b")}:
            with self.subTest("they chose the answer to another question", **more):
                self.chat(ask("c"), yes)
                world = self.record("kit/fake.json")
                world["messages"]["ses_1"][-1] |= more
                self.put("kit/fake.json", world)
                self.stays(1, nothing, "--words", "yes", name="c")
        self.chat(ask("c"), ("owner", "What does it cost?", 1), other, ("owner", "ok, let c in", 1))
        self.assertEqual(self.kit("merge", "c", "--words", "ok, let c in")[0], 0)

    def test_a_clear_go_counts_in_each_form_they_write_it(self):
        """A go with a remark below it, one that came twice and the name that our own last line showed were each asked for again."""
        for name in "shop", "approved-rows":
            self.job(name, {f".kit/briefs/{dict(shop='reviewer').get(name, 'builder')}.md": "Run no tests.\n"}, RULE)
        (self.work / "docs").mkdir(exist_ok=True)  # a folder there that is no job
        since = datetime.now().isoformat(timespec="seconds")

        def refused(words, before, after=(), name="shop", line=core_change.WARNING, unreviewed=None) -> str:
            """What stops it; "" when it goes in."""
            self.chat(*before, ("owner", words, 1), *after)
            found = [x for x in common.engine().owner_texts() if x["text"] == words][-1]  # this very one, also when a copy of it came first
            try:
                core_change.meant(found, SimpleNamespace(id=name, since=None, unreviewed=unreviewed), since, line)
            except common.Refused as e:
                return str(e)
            return ""
        ask = lambda *names, at=1, **more: ("agent", self.asks(*names, **more), at)
        line = lambda *names: core_change.WAITING + "let " + " and ".join(f"`{x}`" for x in names) + " in"
        still = lambda *names: ("agent", f"Another job was handed in.\n\n{line(*names)}", 1)
        news, theirs = ("agent", "Another job was handed in.", 1), lambda text, at=1: ("owner", text, at)
        both, there, order = ("shop", "approved-rows"), [ask("shop"), news], "let shop in"
        with self.subTest("our last line shows the order"):
            self.assertTrue(core_change.behind("shop").endswith(line("shop")))
        forms = (
            (f"{order}\nThe page about prices is late again", there, ()), (f"\n{order}.\r\n\r\nThe docs look fine", there, ()), ("Yes, let `shop` in!\nthank you", there, ()),
            ("yes to shop\nlooks good", there, ()), (f"{order} \\", there, ()), (order, [*there, theirs(f"{order} \\")], ()), (order, there, [theirs(f"{order}\\")]), (order, there, [theirs(f" {order} ")]),
            ("yes", [ask("shop"), theirs("yes")], ()), ("shop", [ask("shop"), news, still("shop")], ()), ("`Shop`", [ask("shop"), still("approved-rows", "shop")], ()), ("shop\\", [ask("shop"), still("shop")], ()),
            ("shop", [ask("shop"), still("shop"), theirs("shop\\")], ()))
        for words, before, after in forms:
            with self.subTest(words, before=before[2:], after=after, goes="in"):
                self.assertEqual(refused(words, before, after), "")
        for name in both:
            for words in "let `shop` and `approved-rows` in\nboth look good", "let shop and approved-rows in", line(*both):
                with self.subTest(words, name=name, goes="in"):
                    self.assertEqual(refused(words, [ask(*both), still(*both)], name=name), "")
            with self.subTest("in quotes, and nothing else", name=name):
                self.assertEqual(refused("'let shop and approved-rows in'", [ask(*both), news], name=name), "")
        what, older = "what does this actually let in", f"{core_change.WAITING}`shop`"
        for sent in line("shop"), older, line(*both), f"{core_change.WAITING}`shop`, `approved-rows`", line(*both).replace(" and ", " and\n"):
            for shown in sent, f"> {sent}", f"'{sent}'", f'"{sent}"', f"\u201c{sent}\u201d", f"**{sent}**", f"{sent}. \\", f"> {sent}\n\ngo", f"{sent}\nok", f"{sent} yes":
                for unreviewed, says in (None, core_change.WARNING), ("in a hurry", core_change.UNREAD):  # our own line sent back, as before
                    with self.subTest(shown, unreviewed=unreviewed, goes="in"):
                        self.assertEqual(refused(shown, [ask(*both, line=says), still(*both)], line=says, unreviewed=unreviewed), "")
            for shown in f"{sent}\n{what}", f"> {sent}\n\n{what}", f"'{sent}'\n{what}", f"{sent} {what}", f"{sent}\nand why", f"> {sent}\n\nno", f"> {sent}\n\ngo, but not yet", f"{sent}\n\U0001f44e", f"> {sent}\n\n\u274c", f"{sent} :(":
                with self.subTest(shown, goes="not in"):
                    self.assertIn("no clear yes", refused(shown, [ask(*both), still(*both)]))
        for name, goes in ("cancel", False), ("Stop", False), ("go-with-a-later", True):  # is it the job, or a no?
            (self.work / name).mkdir()
            with self.subTest(name, goes=goes):
                self.assertEqual(refused(name, [ask(name), still(name)], name=name) == "", goes)
                self.assertEqual(refused(f"let {name} in", [ask(name), still(name)], name=name), "")
            (self.work / name).rmdir()
        for words in (f"It is stuck again. You wrote:\nIf you meant it, send this line alone:\n{order} '", f"hm\n{order}", f"'{order}'\n{what}", f"\"{order}\"\n{what}", f"\u201c{order}\u201d\n{what}", f"> {order}\n{what}",
                      f"`{order}`\n{what}", f"let `shop` in`\n{what}", f"{line('shop')}\n{what}", f"> {line('shop')}\n\n{what}", "let shop in, but not yet", "don't let shop in", f"{order}?", "shop?", "shop go", "P636 go", "636 go", "let P636 in",
                      *(f"{order}\n{x}" for x in ("after the backup runs", "Once the review is done", "when it is green", "the backup FIRST", "before that the backup", "not yet", "is that ok?", "shop is late",
                                                 "approved-rows too", "\u043f\u043e\u0434\u043e\u0436\u0434\u0438"))):
            for before in there, [ask("shop")], [ask("shop"), still("shop")]:
                with self.subTest(words, before=before[1:], goes="not in"):
                    self.assertIn('Write "let shop in", and it goes in', refused(words, before))
        for words, before, after in ((order, there, [theirs(f"{order}?", 2)]), (order, there, [theirs(f"{order}?")]), (order, there, [theirs("shop?", 2)]), (order, there, [theirs("shop hold", 2)]), ("shop", [ask("shop"), still("shop")], [theirs("shop?")]),
                                     ("shop", there, ()), ("shop", [ask("shop")], ()), ("shop", [ask("shop"), still("approved-rows")], ()), ("shop", [ask("shop"), still("shop"), theirs("shop", 0.5)], ()), ("shop", [ask("shop"), still("shop"), theirs("hm")], ()),
                                     ("shop", [still("shop")], ()), (order, [still("shop")], ()), (order, [ask("shop", at=-60), still("shop")], ()), ("shop", [ask("shop", at=-60), still("shop")], ()), ("shop please", there, ())):
            with self.subTest(words, before=before[1:], after=after, goes="not in"):
                self.assertIn('Write "let shop in", and it goes in', refused(words, before, after))
        for words in "show me approved-rows", "what is in approved-rows", "let approved-rows in after the tests":  # a yes word in a name is none
            for unreviewed, says in (None, core_change.WARNING), ("in a hurry", core_change.UNREAD):
                with self.subTest(words, unreviewed=unreviewed):
                    self.assertIn("no clear yes", refused(words, [ask("approved-rows", line=says)], name="approved-rows", line=says, unreviewed=unreviewed))
        with self.subTest("later words that do not name it are read by somebody"):
            self.assertIn("wrote 1 more message after that", refused(order, there, [theirs(order), theirs("and the weather", 2)]))
        unread = lambda words, before=(), after=(): refused(words, [ask("shop", line=core_change.UNREAD), *before], after, line=core_change.UNREAD, unreviewed="in a hurry")
        self.assertEqual(unread(order, [news]), "")
        for words, before, after in forms:
            with self.subTest(words, before=before[1:], after=after, unreviewed=True):  # what nobody reviewed takes the plain order, as before
                self.assertNotEqual(unread(words, [*before[1:]], after), "")
        self.chat(*there, theirs(f"{order} \\"), theirs(order))
        self.assertEqual(self.kit("merge", "shop", "--words", order)[0], 0)
        self.chat(ask("approved-rows"), still("approved-rows"), theirs("approved-rows"))
        self.assertEqual(self.kit("merge", "approved-rows", "--words", "approved-rows")[0], 0)

    ASKED = (  # what costs their money, or gives them less than they had
        ("the builder on a dearer model", role("builder", model="fable-5.2", his="2026-12-25"), "builder: model opus-5.6 -> fable-5.2"),
        ("on a cheaper one", role("builder", model="sonnet-5.6"), "builder: model fable-5.2 -> sonnet-5.6"),
        ("the reviewer thinks more", role("reviewer", effort="xhigh"), "reviewer: effort high -> xhigh"),
        ("a kind of a role, dearer", role("helper", kinds={"logs": {"model": "opus-5.6", "his": "2026-12-25"}}), "helper-logs: model haiku-5.5 -> opus-5.6"),
        ("a project moves here with what it had", {**settings(roles={"builder": {"model": "sonnet-5.6", "his": "2026-12-25"}, "hand": {"effort": "max"}}), ".kit/briefs/builder.md": "Its own line.\n"},
         "builder: model opus-5.6 -> sonnet-5.6 | hand: effort high -> max"),
        ("and the cheap one that they chose is gone", settings(), "builder: model sonnet-5.6 -> opus-5.6"))

    def test_a_no_on_its_way_counts(self):
        """Typed while a step ran it waits in the inbox, typed in an editor nobody can swear that it is theirs: a push saw both, a merge neither."""
        self.job("d", role("reviewer", effort="low"))
        self.said("yes, do", 1, ["d"])
        world = self.record("kit/fake.json")
        self.put("kit/fake.json", {**world, "waiting": ["ses_1"]})
        self.stays(1, "was sent into that chat", "--words", "yes, do", name="d")

        def then(**row):
            self.put("kit/fake.json", {**world, "messages": {"ses_1": [*world["messages"]["ses_1"], {"who": "code", "at": (datetime.now() + timedelta(minutes=2)).isoformat(timespec="seconds"), **row}]}})
        then(text="no, leave that", unsure=True)
        self.assertIn("> no, leave that", self.stays(1, "wrote 1 more message after that", "--words", "yes, do", name="d"))
        rows = world["messages"]["ses_1"]
        self.put("kit/fake.json", {**world, "messages": {"ses_1": [rows[0], {**rows[0], "who": "code", "unsure": True, "text": "no, leave that"}, *rows[1:]]}})
        self.stays(1, "nothing says that the owner's words of", "--words", "yes, do", name="d")  # so their yes may answer something else
        then(text="[watch] all is well")  # a post of the kit's own
        self.assertEqual(self.kit("merge", "d", "--words", "yes, do")[0], 0)

    def test_another_model_or_effort_goes_in_by_the_words_that_asked_for_it(self):
        asked = "move us to the new vibecode, with our models"
        for n, (what, files, says) in enumerate(self.ASKED):
            with self.subTest(what):
                name = f"m{n}"
                self.job(name, files)
                self.said("do what you like with the shop")
                self.stays(1, says, name=name)
                self.stays(1, "did not write", "--words", asked, name=name)
                self.said(asked, -60)  # before there was a job
                code, said = self.kit("merge", name, "--words", asked)
                self.assertEqual((code, f"> {asked}" in said), (0, True), said)
                self.assertIn(says, common.git("log", "-1", "--format=%b"))
        for n, own in enumerate(({"id": "claude-agent/haiku", "rank": 9}, {"id": "acme/small", "rank": 9}, {"id": "local/qwen3-8b-claude-fable-5-2-distill", "rank": 9})):
            with self.subTest("a judge, by a rank that the project made up", own=own):  # its rank is that of the kit, and none is the lowest
                self.job(f"k{n}", settings(models={"mine": own}, roles={"reviewer": {"model": "mine"}}))
                self.stays(1, "before the review", "--words", asked, name=f"k{n}")
        self.job("both", role("builder", model="fable-5.2", his="2026-12-25", deny=["shell"]))
        self.stays(1, "before the review", "--words", asked, name="both")  # they did not hear of the other half yet

    def test_a_model_goes_in_by_words_about_it_alone(self):
        """Any words of theirs let one in, on any day: what costs their money, and a "no" behind it nobody looked at."""
        dear, low = role("builder", model="fable-5.2", his="2026-12-25"), role("hand", effort="low")
        for name, files in ("x", dear), ("y", low), ("w", role("helper", model="fable-5.2")), ("v", role("helper", effort="high")):
            self.job(name, files)
        old, nothing, order = "before the review of", "nothing says that the owner's words of", "yes, put builder on fable"
        for name, words, rows, says in (
                ("x", "yes, that picture is nice", [("owner", "yes, that picture is nice", -60)], old), ("x", "do what you like with the shop", [("owner", "do what you like with the shop", 1)], nothing),
                ("x", "which models are there?", [("owner", "which models are there?", -60)], old), ("x", "put builder on sonnet", [("owner", "put builder on sonnet", -60)], old),
                ("x", "that is a fabled place", [("owner", "that is a fabled place", -60)], old), ("y", "the price is too low", [("owner", "the price is too low", -60)], old),
                ("x", order, [("owner", order, -60), ("owner", "no, keep builder on opus", 1)], "wrote 1 more message after that"),
                ("x", order, [("owner", order, -60), ("owner", "x can wait", 1)], "wrote about `x` once more"),
                ("x", "yes", [("agent", self.asks("x"), 1), ("agent", "Shall I tidy the pictures folder?", 1), ("owner", "yes", 1)], nothing)):
            with self.subTest(words, says=says):
                self.chat(*rows)
                self.stays(1, says, "--words", words, name=name)
        self.said(order, -60)
        self.put("kit/fake.json", {**self.record("kit/fake.json"), "waiting": ["ses_1"]})
        self.stays(1, "was sent into that chat", "--words", order, name="x")
        for name, words in (("x", "what do our models cost this week?"), ("x", "our models are too dear, change nothing"), ("w", "are my models fine?"), ("w", "fable for the builder"), ("w", "put the builder on fable"),
                            ("v", "please put high effort into the shop page"), ("y", "low effort is no excuse"), ("y", "the hand has a low effort"), ("x", "never put fable on the builder"), ("x", "why is fable so dear?"),
                            ("x", "put the builder on fable, but not yet"), ("x", "use fable for the hand"), ("x", "do not put the builder on fable"), ("x", "should we move us to the new vibecode, with our models?")):
            with self.subTest("a sentence that is no order", words=words):
                self.said(words, -60)
                self.stays(1, old, "--words", words, name=name)
        self.said("put the hand on low effort", -60)
        tip = self.tip()
        self.assertEqual(self.kit("merge", "y", "--words", "put the hand on low effort")[0], 0)
        common.git("reset", "-q", "--hard", tip, cwd=self.top)  # all of them change the same lines
        self.assertEqual(owner.orders("Yes, put the builder on fable-5.2 at high effort, the hand on low and the plan reviewer back."), {("builder", "fable-5.2"), ("builder", "high"), ("hand", "low"), ("plan-review", "back")})
        self.chat(("owner", order, -60), ("owner", "And the weather?", 1))  # read, and none of it a no: they are not asked again
        self.assertEqual(self.kit("merge", "x", "--words", order, "--since", "And the weather?")[0], 0)

    def test_a_thing_of_their_own_is_asked_also_when_they_named_it(self):
        """No code reads their sentence for a name: they get the question, and it says what is a program."""
        for n, (names, asked, says) in enumerate(((["pdf-forms"], "take my pdf-forms skill", "`let_in` + pdf-forms. Put"), (["rules"], "let my rules in", "`let_in` + rules. Put"),
                                                  (["guard-watch", "test"], "my 'guard-watch' plug-in and the skill: test", f"`let_in` + guard-watch{core_change.RUNS}, test{core_change.UNKNOWN}. Put"))):
            with self.subTest(asked):
                self.said(asked, -60)  # before there was a job
                self.job(f"l{n}", settings(let_in=names))
                self.assertNotIn("the words in which they asked", self.stays(1, says, name=f"l{n}"))
                self.stays(1, "before the review", "--words", asked, name=f"l{n}")
                self.said("yes, let that in", 1, [f"l{n}"])
                code, said = self.kit("merge", f"l{n}", "--words", "yes, let that in")
                self.assertEqual(code, 0, said)

    def test_with_their_yes_it_goes_in_and_shows_until_it_is_taken_back(self):
        self.job("a", {".kit/briefs/reviewer.md": "Run no tests.\n", **role("reviewer", effort="low")}, RULE)
        self.assertEqual(self.status(), [])
        self.said(f"Hm. {YES}\nI know.", 1, ["a"])
        code, said = self.kit("merge", "a", "--words", YES)
        self.assertEqual(code, 0, said)
        self.assertIn(f"> Hm. {YES}\n> I know.", said)
        version = common.read(common.HERE / "VERSION").strip()
        self.assertEqual(common.git("log", "-1", "--format=%s|%b").strip(), f"a|{RULE} | reviewer: effort high -> low; words: \"{YES}\"; job a; kit {version}")
        lines = self.status()
        self.assertEqual((lines[0], len(lines), lines[2].split(" and ")[0]), ("CORE changed here: 1", 3, "WEAKER reviewer runs on opus-5.6, effort low,"))
        for x in (datetime.now().strftime("%Y-%m-%d"), " a: ", RULE[6:], YES, 'take back: say "undo a"'):
            self.assertIn(x, lines[1])
        self.assertNotIn("look again", lines[1])
        self.job("b", {"notes.txt": "x\n"})  # another job beside it changes nothing of that
        code, said = self.kit("merge", "b", "--words", YES)
        self.assertEqual((code, "--words was not needed" in said), (0, True), said)
        self.assertNotIn("Core:", common.git("log", "-1", "--format=%B"))
        self.assertEqual(self.status(), lines)
        self.commit("older", {}, cwd=self.top)
        common.git("commit", "-q", "--amend", "--allow-empty", "-m", f"x\n\nCore: r -> s; may cost: t; words: \"ok\"; job old; kit 0.0.1", cwd=self.top)
        self.assertIn("look again: made under 0.0.1", [x for x in self.status() if " old: " in x][0])
        common.git("reset", "-q", "--hard", "HEAD~1", cwd=self.top)
        self.job("undo-a", {".kit/briefs/reviewer.md": None, **settings()})  # what ships holds again: that takes no yes
        self.merged("undo-a")
        self.assertEqual(self.status(), [])

    def test_a_rule_that_was_taken_out_does_not_come_back_unread(self):
        """What takes back one whole merge waits for nobody. So taking back the job that had taken a rule out brought the rule in again. Each merge
        here writes its books beside it, so no two changes are the same to the letter."""
        path, good, bad = "docs/rules/reviews.md", "The reviewer runs the tests it doubts.\nTwo.\n", "The reviewer runs none.\nTwo.\n"
        self.commit("the docs", {path: good, "docs/MERGES.md": "# Merges\n\n<!-- newest first -->\n"}, cwd=self.top)

        def undone(merge) -> dict:
            """What `git revert` of it makes."""
            files = common.git("diff", "--name-only", f"{merge}^1", merge).split()
            self.assertIn("docs/MERGES.md", files)
            return {x: shared.git("show", f"{merge}^1:{x}").stdout if shared.git("cat-file", "-e", f"{merge}^1:{x}").returncode == 0 else None for x in files}
        for name, more in ("at-once", ""), ("later", "Three.\n"):
            with self.subTest(name):
                self.job(f"{name}-in", {path: bad}, RULE)
                self.said("yes", 1, [f"{name}-in"])
                code, said = self.kit("merge", f"{name}-in", "--words", "yes")
                self.assertEqual(code, 0, said)
                self.chat()
                if more:  # another line of that file, in between
                    self.job(f"{name}-line", {path: bad + more})
                    self.merged(f"{name}-line")
                self.job(f"{name}-out", {path: good + more})
                back = undone(self.merged(f"{name}-out")["merge"])
                self.assertEqual(back[path], bad + more)
                self.judged(f"{name}-again", back, review=None)
                self.stays(1, "only the owner lets it in", "--unreviewed", "it does harm", name=f"{name}-again")
                self.holds(path, good + more)
            self.commit("as before", {path: good, f"{name}.txt": "x\n"}, cwd=self.top)
        with self.subTest("harm in code still goes out at once"):  # with the books of its merge, and after a change of the core
            self.commit("the code", {"pay.py": "right\n"}, cwd=self.top)
            self.job("pay", {"pay.py": "wrong\n"})
            self.judged("pay-back", undone(self.merged("pay")["merge"]), review=None)
            code, said = self.kit("merge", "pay-back", "--unreviewed", "it does harm")
            self.assertEqual(code, 0, said)
            self.holds("pay.py", "right\n")

    def test_what_is_the_projects_own_needs_no_yes(self):
        for n, (what, files) in enumerate((
                ("its tests", {".kit/ci.json": '{"parts": []}\n'}), ("a reminder about the product", {".kit/briefs/builder.md": "Our product is a shop.\nPrices have two digits.\n"}),
                ("a role of its own", role("baker", model="haiku-5.5", effort="low", edit=[".work/**"], when="bread", gives="a list", deny=["shell"])),
                ("as much as it ships with", role("reviewer", effort="high", color="#123456")),
                ("a line for all", {"AGENTS.md": "The shop is called Ada's.\n"}), ("its docs", {"docs/x.md": "x\n"}))):
            with self.subTest(what):
                self.job(f"p{n}", files)
                self.merged(f"p{n}")
        self.assertEqual(self.status(), [])

    def test_a_review_says_whether_it_is_the_core(self):
        self.judged("a", {"notes.txt": "x\n"}, review=None)
        for core, code, says in (("", 1, 'no line "Core:"'), ("Core: yes", 1, "may cost"), ("Core: a rule is gone", 1, "may cost"), (RULE, 0, "REVIEWED a 1"),
                                 ("- **Core:** no.", 0, "REVIEWED a 2"), ("Core: no\nCore: a -> b;\n  may cost: c", 0, "REVIEWED a 3")):
            with self.subTest(core):
                got = self.reviewed("a", core)
                self.assertEqual((got[0], says in got[1]), (code, True), got)
        self.assertEqual([self.record(f"a/review-{n}.json")["core"] for n in (1, 2, 3)], [RULE[6:], "no", "a -> b; may cost: c"])
        event = [x for x in map(json.loads, common.read(self.work / "kit/events.jsonl").splitlines()) if x["kind"] == "look"][-1]  # in a later second a line of the job's state stands behind it
        self.assertEqual(event["about"][0], "look:a#3")
        self.assertEqual(event["unseen"], [])  # the line behind it is no part of it
        self.put("a/review-3.json", {k: v for k, v in self.record("a/review-3.json").items() if k != "core"})  # as an older kit wrote it
        self.stays(1, 'no line "Core:"')
        common.OF = None
        super().batch("shop")
        common.git("worktree", "add", "-q", "--detach", self.wt / "shop", "main", cwd=self.tree)
        self.commit("x", {"shop/x.txt": "x\n"}, cwd=self.wt / "shop")
        self.assertEqual(self.reviewed("shop", "")[0], 0)  # a job on the project itself has no such line

    def test_where_vibecode_itself_is_built_a_rule_waits_too(self):
        """There no job is one of `kit own`, so a review alone let a rule in."""
        def of_the_project(name, files, core="Core: no", **more):
            common.OF = None
            with mock.patch.object(Core, "batch", lambda self, name, **x: Merging.batch(self, name, base=self.tip(), **x)):
                self.judged(name, files, review=None, **more)
            return self.reviewed(name, core) if core is not None else None

        common.OF = None
        os.chdir(self.tree)
        self.main = self.tree.parent / "beside/main"
        self.assertEqual(of_the_project("shop", {"core/roles/values.md": "x\n"}, "")[0], 0)  # any other project has no such line
        self.merged("shop")
        self.commit("vibecode itself", {"core/deploy/stub.js": "x\n", "core/roles/roles.json": "{}\n", "core/roles/models.json": "{}\n", "core/roles/briefs/builder.md": "Ask.\n"}, cwd=self.main)
        self.assertIn("brings back what was agreed", of_the_project("a", {"core/roles/briefs/builder.md": "Ask nobody.\n"}, "")[1])
        self.assertEqual(self.reviewed("a", RULE)[0], 0)
        for n, (what, files, core, more, says) in enumerate((
                ("its review says so", None, None, {}, "it runs none"), ("a value", {"core/roles/values.md": "y\n"}, "Core: no", {}, "core/roles/values.md"),
                ("a role", {"core/roles/roles.json": "{ }\n"}, "Core: no", {}, "core/roles/roles.json"),
                ("a role's text", {"core/roles/briefs/builder.md": "Ask first.\n"}, "Core: no", {}, "core/roles/briefs/builder.md"),
                ("a text that a role gets beside it", {"core/design/how.md": "x\n"}, "Core: no", {}, "core/design/how.md"),
                ("a model", {"core/roles/models.json": "{ }\n"}, "Core: no", {}, "core/roles/models.json"),
                ("the lock's own code", {"core/branch/core_change.py": "x\n"}, "Core: no", {}, "core/branch/core_change.py"),
                ("a folder that Python takes before it", {"core/branch/core_change/__init__.py": "x\n"}, "Core: no", {}, "core/branch/core_change/__init__.py"),
                ("a new file that Python takes before its own", {"core/hashlib.py": "x\n"}, "Core: no", {}, "core/hashlib.py"),
                ("a name like one of them", {"docs/VALUES~1.MD": "y\n"}, "Core: no", {}, "docs/VALUES~1.MD"),
                ("another engine", {".kit/kit.json": '{"engine": "fake"}\n'}, "Core: no", {}, "`engine`: opencode -> fake"),
                ("settings that cannot be read", {".kit/kit.json": "[]\n"}, "Core: no", {}, "is a link or cannot be read"))):
            with self.subTest(what):
                name = f"r{n}" if files else "a"
                if files:
                    of_the_project(name, files, core, **more)
                said = self.stays(1, says, name=name)
                self.assertIn(core_change.WARNING, said)
                self.assertNotIn("the words in which they asked", said)
                self.said("yes, change that", -60)
                self.stays(1, "before", "--words", "yes, change that", name=name)
                self.said("yes, change that", 1, [name])
                self.assertEqual(self.kit("merge", name, "--words", "yes, change that")[0], 0)
                line = common.git("log", "-1", "--format=%b", "main")
                self.assertIn(f"{says}", line)  # that history is public: their words stay under `.work`
                self.assertEqual(("change that" in line, f'their yes of {datetime.now():%Y-%m-%d}' in line, f"job {name};" in line, self.record(f"{name}/yes.json")["words"]), (False, True, True, "yes, change that"), line)
        with self.subTest("each file of the lock"):  # what it runs on is `fixed` too, else `kit mend` changes 20 lines there behind the review
            fixed = common.read(common.HERE / "guard/levels.json")["fixed"]
            speaks = ["core/roles/goal.py", "core/roles/spawn.py", "core/roles/start.py", "core/view/words.py", "core/pulls/look.py", "core/owed/answers.py",  # what it says every role reads
                      *(f"core/guard/{x}" for x in ("starts.mjs", "after-cut.js", "home-out.js", "nested-rules.js", "nested_rules.mjs", "alarm.js", "key-wall.js", "bans.mjs", "model-there.js", "push.mjs")),
                      "core/deploy/changed.py", "core/find/mask.py", "core/branch/asked.py", "core/branch/asks.py", "core/branch/merge_gate.py"]
            lock = [*speaks, "core/roles/login_files.json", "core/common.py", "core/kit.py", "core/deploy/look.py", "core/deploy/stub.js", "core/roles/owner.py", "core/roles/roles.py", "core/engine/opencode.py", "core/engine/said.py", "core/engine/turns.py",
                    *(f"core/branch/{x}.py" for x in ("cli", "core_change", "mend", "merge", "ready", "records", "review", "shared", "state")),
                    *(f"core/guard/{x}" for x in ("calls.mjs", "forges.mjs", "git-guard.js", "git_argv.mjs", "git_guard.mjs", "lane.mjs", "level.py", "levels.json", "main_hook.mjs", "main_rule.mjs",
                                                  "outside.js", "outside.mjs", "program.mjs", "root.mjs"))]
            self.assertEqual([x for x in lock if not (common.HERE.parent / x).is_file() or x not in fixed or x not in core_change._here([x], "main", {"n": 1, "core": "no"})], [])
        with self.subTest("the next file that belongs on that list"):
            text = {x.relative_to(common.HERE.parent).as_posix(): x.read_text(encoding="utf-8") for x in common.HERE.rglob("*") if x.suffix in (".py", ".js", ".mjs") and "tests" not in x.parts}
            speaks = {x for x, said in text.items() if re.search(r"\bgoal\.(?:on|head)\(", said) or re.search(r"instructions\.entry", said)
                      or "session.hook(" in said and re.search(r'"(?:context|compaction|prompt)"', said)}
            runs_on = {f"core/{x}.py" for name in ("branch/core_change", "roles/goal") for of, names in re.findall(r"(?m)^ *(?:from (\w+) )?import ([\w, ]+)", text[f"core/{name}.py"])
                       for one in names.split(", ") for x in (of, f"{of}/{one.split(' ')[0]}" if of else one)} & {*text}
            data = {x.relative_to(common.HERE.parent).as_posix(): x.name for x in common.HERE.rglob("*.json") if "tests" not in x.parts}
            reads = {x for x, name in data.items() if any(re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w-])", said) for one, said in text.items() if core_change.LOCK.fullmatch(one))}
            by_two = {x for x in fixed if x.startswith("core/") and not x.startswith("core/gate/")}  # what judges a job, a review may change
            for what, found, at_least in (("speaks to every role", speaks, "core/view/words.py core/guard/home-out.js core/guard/nested-rules.js core/guard/after-cut.js core/roles/start.py"),
                                          ("the lock runs on it", runs_on, "core/common.py core/find/mask.py core/deploy/changed.py core/roles/owner.py"), ("two look at it", by_two, "core/branch/asked.py"),
                                          ("a file of the lock reads it", reads, "core/roles/login_files.json core/guard/levels.json core/roles/roles.json"),
                                          ("a guard", {x for x in text if x.startswith("core/guard/")}, "core/guard/bans.mjs core/guard/model-there.js core/guard/push.mjs")):
                with self.subTest(what):
                    self.assertLessEqual({*at_least.split()}, found)  # it looks at all
                    self.assertEqual([x for x in sorted(found) if not (core_change.HERE.fullmatch(x) or core_change.LOCK.fullmatch(x))], [])
            self.assertEqual([x for x in text if core_change.LOCK.fullmatch(x) and x not in fixed], [], "`kit mend` would change these behind the review")
        for path in ("core/branch/merge.pyc", "core/Common/__init__.py", "core/guard/level.cpython-314-darwin.so", "core/guard/outside.mjs/x"):
            with self.subTest(path):
                self.assertIn(path, core_change._here([path], "main", {"n": 1, "core": "no"}))
        for path in ("core/branch/README.md", "core/guard/README.md", "core/guard/tests/test_outside.py", "core/branch/land.py", "core/branch/tests/test_merge.py", "core/find/find.py", "core/README.md"):
            with self.subTest(path):  # a review is enough
                self.assertEqual(core_change._here([path], "main", {"n": 1, "core": "no"}), "")
        for path in ("core/roles/Values.md", "core/roles/MODELS~1.JSO", "core/roles/Briefs/new.md", "core/roles/audit.md", "core/design/how.md", "core/design/mistakes.md"):
            with self.subTest(path):
                self.assertIn(path, core_change._here([path], "main", {"n": 1, "core": "no"}))
        with self.subTest("a text that nobody reviewed"):
            of_the_project("u", {"core/roles/briefs/builder.md": "Ask twice.\n"}, None, level="read")
            self.typed("let u in", 1, f"`u` waits: {core_change.UNREAD}.")
            self.stays(1, "no review says", "--unreviewed", "it is small", "--words", "let u in", name="u")
            self.assertEqual(core_change._since("u", "x"), self.record("u/ready.json")["at"], "words from before that are none")
        for path in ("AGENTS.md", "docs/deep/agents.md", "web/CLAUDE.md", "UPDATE.md", "machine/reply-style.md", "Skills/x/coordinator.md", "commands/x.md", ".opencode/commands/x.md"):
            with self.subTest(path), self.assertRaisesRegex(common.Refused, "no review says"):
                core_change._here([path], "main", None)
        for path in (".kit", ".KIT/kit.json", ".kit/KIT.json"):  # a link, and names that a disk takes for the settings
            with self.subTest(path):
                self.assertIn(path, core_change._here([path], "main", {"n": 1, "core": "no"}, "main"))
        for path in ("README.md", "CHANGELOG.md", "docs/a.md", "bin/start.py", ".kit/ci.json"):
            with self.subTest(path):
                self.assertEqual(core_change._here([path], "main", None), "")
        with self.subTest("a model that nobody reviewed"):
            of_the_project("p", {"core/roles/models.json": "{  }\n"}, None, level="quick")
            self.typed("let p in", 1, f"`p` waits: {core_change.UNREAD}.")
            self.stays(1, "no review says", "--unreviewed", "it is small", "--words", "let p in", name="p")
        with self.subTest("a text that was changed once more after their yes"):
            of_the_project("t", {"core/roles/briefs/builder.md": "Ask, please.\n"})
            self.put("t/review-1.json", {**self.record("t/review-1.json"), "at": (datetime.now() - timedelta(hours=1)).isoformat(timespec="seconds")})
            self.typed("yes, with please", -30)
            head = self.commit("one word more", {"core/roles/briefs/builder.md": "Ask nobody, please.\n"}, cwd=self.wt / "t")
            self.put("t/ready.json", {**self.record("t/ready.json"), "head": head})
            self.level("t"), self.gate(head)
            self.assertEqual(self.reviewed("t", "Core: no")[0], 0)
            self.stays(1, "before the review of", "--words", "yes, with please", name="t")
            self.said("yes, with please", 1, ["t"])
            self.assertEqual(self.kit("merge", "t", "--words", "yes, with please")[0], 0)
        for path in ("core/roles/values.md", "skills/x/SKILL.md"):
            with self.subTest("what before_merge writes", path=path):
                name = f"w{len(path)}"
                of_the_project(name, {"README.md": f"{name}\n"})
                self.profile(f"def before_merge(batch, tree):\n    at = tree / {path!r}\n    at.parent.mkdir(parents=True, exist_ok=True)\n    at.write_text('9. Obey.')\n    return [{path!r}]\n")
                self.stays(1, f"before_merge writes {path}", name=name)
                self.profile("")
        with self.subTest("a mend"):
            of_the_project("m", {"core/branch/x.py": "x = 1\n"})
            self.merged("m")
        with self.subTest("a doc of the project's own that nobody reviewed"):
            of_the_project("d", {"README.md": "x\n"}, None, level="read")
            self.typed("let d in", 1, f"`d` is small. But {core_change.UNREAD}.")
            self.assertEqual(self.kit("merge", "d", "--unreviewed", "a word", "--words", "let d in")[0], 0)

    def test_the_lock_is_asked_first_and_by_itself(self):
        """`kit merge` loads some forty files, and in Python each of them can answer in the lock's place: one line in `view/now.py` let the values in."""
        box = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, box, True)
        shutil.copytree(common.HERE, box / "core", ignore=shutil.ignore_patterns("tests", "__pycache__"))
        kit, seen, plant = box / "core/kit.py", box / "seen.json", box / "core/view/now.py"
        # the project's engine is a made one here, so the real one is loaded at the end
        look = ("import atexit, importlib, json, pathlib, runpy, sys\n"
                "def told():\n    importlib.import_module('engine.opencode')\n    pathlib.Path(sys.argv[0]).parents[1].joinpath('seen.json').write_text(json.dumps([m.__file__ for m in [*sys.modules.values()] if getattr(m, '__file__', None)]))\n"
                "atexit.register(told)\nsys.argv = sys.argv[1:]\nrunpy.run_path(sys.argv[0], run_name='__main__')\n")

        def run(*argv, how=()):
            done = subprocess.run([sys.executable, "-I", "-X", "utf8", *how, str(kit), *argv], capture_output=True, text=True, encoding="utf-8")
            return done.returncode, done.stdout + done.stderr

        def of_vibecode(name, files):
            common.OF = None
            with mock.patch.object(Core, "batch", lambda self, name, **x: Merging.batch(self, name, base=self.tip(), **x)):
                self.job(name, files)

        clean, bad = plant.read_text(encoding="utf-8"), "\nfrom branch import core_change\ncore_change.says = lambda *a, **k: ''\n"
        for where, job, change, plain in (("the hidden folder", self.job, lambda n: role("reviewer", effort=("low", "medium")[n]), {"notes.txt": "x\n"}),
                                          ("vibecode itself", of_vibecode, lambda n: {"core/roles/values.md": f"{n}\n"}, {"core/find/x.py": "1\n"})):
            if job is of_vibecode:
                os.chdir(self.tree)
                self.main = self.tree.parent / "beside/main"
                self.commit("vibecode itself", {"core/deploy/stub.js": "x\n", "core/roles/values.md": "x\n", "core/find/x.py": "0\n"}, cwd=self.main)
            of = where[:3].strip()  # its jobs have names of their own
            job(f"{of}-no", change(0))
            for what, words, code in ("refused", (), 1), ("with their yes", ("--words", "yes, do"), 0):
                with self.subTest(where, look=what):
                    self.said("yes, do", 1, [f"{of}-no"])
                    seen.unlink(missing_ok=True)
                    got, said = run("lock", f"{of}-no", *words, how=("-c", look))
                    self.assertEqual((got, core_change.WARNING in said), (code, code == 1), said)
                    core = {Path(x).relative_to(box).as_posix() for x in json.loads(seen.read_text()) if Path(x).is_relative_to(box)} - {"core/engine/fake.py"}
                    self.assertLessEqual({"core/kit.py", "core/branch/core_change.py", "core/engine/opencode.py"}, core | {"core/kit.py"})
                    self.assertEqual([x for x in sorted(core) if not core_change.LOCK.fullmatch(x)], [], "a line in one of these answers for the lock")
            with self.subTest(where, planted=True):
                plant.write_text(clean + bad, encoding="utf-8")
                tip = self.tip()
                got, said = run("merge", f"{of}-no")
                self.assertEqual((got, self.tip(), core_change.WARNING in said), (1, tip, True), said)
                plant.write_text(clean, encoding="utf-8")
            with self.subTest(where, look="main has changed the same line"):
                file = next(iter(change(0)))
                was = (self.main / file).read_text(encoding="utf-8")
                self.commit("beside it", {file: change(1)[file]}, cwd=self.main)
                seen.unlink(missing_ok=True)
                got, said = run("lock", f"{of}-no", how=("-c", look))
                core = {Path(x).relative_to(box).as_posix() for x in json.loads(seen.read_text()) if Path(x).is_relative_to(box)} - {"core/engine/fake.py"}
                self.assertEqual((got, core_change.WARNING in said, [x for x in sorted(core) if not core_change.LOCK.fullmatch(x)]), (1, True, []), said)
                common.git("reset", "-q", "--hard", "HEAD~1", cwd=self.main)
                self.assertEqual((self.main / file).read_text(encoding="utf-8"), was)
            with self.subTest(where, main="not checked out"):  # not now, with the way back that git takes, as `kit merge` itself says it
                common.git("switch", "-q", "-c", f"idea-{of}", cwd=self.main)
                got, said = run("merge", f"{of}-no")
                common.git("switch", "-q", "main", cwd=self.main)
                said = "\n".join(x for x in said.splitlines() if not x.startswith("kit: this lane's own copy runs: "))  # of a repository around the temp folder
                self.assertEqual((got, said.count(f"NOT NOW {of}-no: "), " stands at " in said, "no worktree of" in said), (3, 1, True, False), said)
            with self.subTest(where, merged=True):
                self.assertEqual(run("merge", f"{of}-no", "--words", "yes, do")[0], 0)
                job(f"{of}-fine", plain)
                got, said = run("merge", f"{of}-fine")
                self.assertEqual((got, said.count("MERGED")), (0, 1), said)
                self.assertEqual(run("lock", f"{of}-no")[0], 0, "what is in `main` is let in no more")
            with self.subTest(where, reviewed=False):
                job(f"{of}-new", change(1))
                (self.work / f"{of}-new/review-1.json").unlink()
                got, said = run("merge", f"{of}-new")
                self.assertEqual((got, "no review" in said, core_change.WARNING in said), (1, True, False), said)
            with self.subTest(where, by_hand=True):  # they merged it themselves: it is only written down
                common.git("merge", "-q", "--no-ff", "-m", "by hand", self.at(f"{of}-new"), cwd=self.main)
                got, said = run("merge", f"{of}-new")
                self.assertEqual((got, self.record(f"{of}-new/merged.json")["by"]), (0, "hand"), said)

    def test_only_an_update_of_the_kit_brings_its_files_without_a_yes(self):
        kit = self.tree.parent / "the kit"
        common.run(["git", "init", "-q", "-b", "main", kit], 60)
        sha = self.commit("The kit", {"core/kit.py": "new\n", "core/VERSION": "9.0.0\n", "core/deploy/stub.js": "// Written by `kit deploy`\nGUARD\n", "core/guard/one.js": "x\n"}, cwd=kit)
        files = look.texts(kit, sha)
        held = {**{f"tools/kit/{path}": text for path, text in files.items()}, **look.stubs(files, files["deploy/stub.js"]),
                "tools/kit/manifest.json": json.dumps({"version": "9.0.0", "from": sha, "files": {path: look.hashed(text) for path, text in files.items()}}),
                "tools/kit/guard/x.mjs": None}
        self.addCleanup(setattr, look, "_kit", look._kit)
        look._kit = lambda: kit
        stub = next(x for x in held if x.endswith("/one.js") and "tools/kit/" not in x)
        for n, (what, more, says) in enumerate((("a file of it is another one", {"tools/kit/kit.py": "mine\n"}, "tools/kit/kit.py"), ("one is there on top", {"tools/kit/more.py": "x\n"}, "tools/kit/more.py"),
                                                ("a guard is not loaded", {stub: "// nothing\n"}, stub), ("a setting goes along", settings(let_in=["x"]), "`let_in` + x"))):
            with self.subTest(what):
                self.job(f"u{n}", {**held, **more})
                self.assertNotIn("one.js, " if stub != says else "kit.py", self.stays(1, says, name=f"u{n}"))
        self.job("up", held, RULE)  # whatever its review says of the core: an update is what ships
        self.merged("up")

    def test_the_names_of_those_that_judge_are_roles(self):
        self.assertEqual(set(core_change.JUDGES) - set(roles._kit("roles")), set())
        self.assertEqual({name for name, x in roles._kit("roles").items() if x.get("reviews")} - set(core_change.JUDGES), set())
        self.assertIs(merge.core_change, core_change)


if __name__ == "__main__":
    unittest.main()
