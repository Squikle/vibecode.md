"""kit find over an invented project: a small OpenCode database, docs in git, reports in `.work/`."""
import contextlib
import io
import json
import os
import re
import sqlite3
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import common
import selftest
from engine import opencode
from find import chats, cli, files, index, mask

NOW = int(time.time()) * 1000
HOUR = 3_600_000
KEY = "sk-" + "a1B2c3D4" * 4


def git(at, *args):
    subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args], cwd=at, check=True,
                   capture_output=True)


class World(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        self.top = Path(temp.name).resolve()
        self.main = self.repo("pro ject")
        self.other = self.repo("other")
        os.chdir(self.main)
        (self.top / "data/opencode").mkdir(parents=True)
        self.db = sqlite3.connect(self.top / "data/opencode/opencode.db")
        self.addCleanup(self.db.close)
        self.db.executescript("""
            create table session_v2 (id, parent_id, directory, title, metadata, agent, time_created, time_updated);
            create table session_message (id, session_id, type, seq, time_created, time_updated, data);
            create table session_part (message_id, session_id, ordinal, type, time_created, time_updated, data);""")
        patch = mock.patch.dict(os.environ, {"XDG_DATA_HOME": str(self.top / "data")})
        patch.start()
        self.addCleanup(patch.stop)

    def repo(self, name):
        at = self.top / name
        at.mkdir()
        git(at, "init", "-q", "-b", "main")
        self.put(at / ".gitignore", ".work/\n")
        git(at, "add", "-A")
        git(at, "commit", "-q", "-m", "x")
        return at

    def put(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))

    def session(self, sid, folder=None, parent=None, agent="builder", title="A chat"):
        self.db.execute("insert into session_v2 values (?,?,?,?,null,?,?,?)",
                        (sid, parent, str(folder or self.main), title, agent, NOW, NOW))
        self.db.commit()

    def say(self, sid, kind, text, hours=1, **data):
        """One message, `hours` ago; its id."""
        n = self.db.execute("select count(*) from session_message").fetchone()[0] + 1
        when = NOW - int(hours * HOUR)
        body = data if kind == "assistant" else {"text": text, **({"files": [], "agents": []} if kind == "user" else {}), **data}
        self.db.execute("insert into session_message values (?,?,?,?,?,?,?)",
                        (f"msg_{n}", sid, kind, n, when, when, json.dumps(body)))
        if kind == "assistant":
            self.part(f"msg_{n}", sid, "text", when, text=text)
        self.db.commit()
        return f"msg_{n}"

    def part(self, message, sid, kind, when, **data):
        n = self.db.execute("select count(*) from session_part").fetchone()[0]
        self.db.execute("insert into session_part values (?,?,?,?,?,?,?)",
                        (message, sid, n, kind, when, when, json.dumps(data)))
        self.db.commit()

    def find(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(["find", *argv])
        self.assertEqual(code, 0, out.getvalue())
        return out.getvalue()

    def ids(self, *argv):
        """The hit ids, best first."""
        return [line.rsplit(" | ", 1)[1] for line in self.find(*argv).splitlines() if re.match(r"\d+\. ", line)]


class Order(World):
    def test_owner_before_agent_before_code_and_new_before_old(self):
        self.session("ses_a")
        text = "the lamp shall be green"
        want = [self.say("ses_a", kind, text + end, hours) for kind, end, hours in (
            ("user", ".", 2), ("user", "!", 2000), ("assistant", "?", 2), ("assistant", ";", 2000), ("synthetic", ",", 2))]
        self.say("ses_a", "user", "the lamp is broken", 1)
        self.assertEqual(self.ids("green lamp", "--in", "chats")[:5], want)

    def test_what_the_owner_quotes_of_an_agent_is_shown_as_the_agents(self):
        self.session("ses_a", agent="coordinator")
        long = "The zebra stands in the green field and looks at us. " + "It eats the grass that grows there. " * 60 + "At night the quagga sleeps."
        self.say("ses_a", "assistant", f"**Now:** {long}", 3, agent="writer")
        self.find("zebra")  # what the agent wrote is in the index already
        self.say("ses_a", "user", f"'{long}' no okapi", 2)
        by = "[the agent writer wrote, "
        for word, more in (("zebra", "'The zebra stands"), ("quagga", "quagga sleeps.'] no okapi")):  # the end of it lies in another piece
            with self.subTest(word):
                hit = next(x for x in self.find(word, "--in", "chats").split("\n\n")[0].split("\n") if by in x)
                self.assertIn(more, hit)
                self.assertLess(hit.index(by), hit.index(more))
        self.assertIn(by, self.find("--show", self.ids("okapi")[0]))
        self.say("ses_a", "user", "'it stands in no message of an agent' okapi two", 1)
        self.assertIn("   'it stands in no message of an agent' okapi two\n", self.find("okapi two"))
        self.session("ses_b")
        self.say("ses_b", "user", "the gnu sleeps at noon", 9)
        self.say("ses_a", "assistant", "Noted: the gnu sleeps at noon.", 0.9, agent="writer")
        self.say("ses_a", "user", "'the gnu sleeps at noon' okapi three", 0.8)
        self.assertIn("   'the gnu sleeps at noon' okapi three\n", self.find("okapi three"))  # their own words, from another chat
        asked = self.say("ses_a", "assistant", "The okapi wears a red hat. Which one?", 0.7, agent="writer")
        self.part(asked, "ses_a", "tool", NOW, name="question", state={"input": {"questions": [{"question": "Which emu?"}]}, "metadata": {"answers": [["not 'The okapi wears a red hat' but okapi four"]]}})
        self.assertRegex(self.find("okapi four"), r"not \[the agent writer wrote, [\d :-]+: 'The okapi wears a red hat'\] but okapi four")

    def test_a_word_of_two_parts(self):
        self.session("ses_a")
        apart = self.say("ses_a", "user", "short and long term storage", 1)
        whole = self.say("ses_a", "user", "the short-term storage", 2)
        self.say("ses_a", "user", "short", 1)
        self.assertEqual(self.ids("short-term"), [whole, apart])

    def test_the_harness_is_not_the_owner(self):
        self.session("ses_a", agent="coordinator")
        self.session("ses_child", parent="ses_a")
        want = {self.say(sid, kind, text, **more): (text, who) for sid, kind, text, more, who in (
                ("ses_a", "user", "zebra one", {}, "owner"),
                ("ses_a", "user", "polished", {"metadata": {"promptPolish": {"original": "zebra raw"}}}, "owner"),
                ("ses_a", "user", "zebra three <system-reminder>quagga</system-reminder>", {}, "owner"),
                ("ses_a", "user", "<system-reminder>zebra four</system-reminder>", {}, "code"),
                ("ses_a", "user", "[watch]\nWATCH[x]: zebra five", {}, "code"),
                ("ses_a", "user", '<background-result kind="shell">zebra six</background-result>', {}, "code"),
                ("ses_a", "user", "zebra seven", {"metadata": {"automation": {}}}, "code"),
                ("ses_a", "synthetic", "zebra eight", {}, "code"),
                ("ses_child", "user", "zebra nine", {}, "code"),
                ("ses_a", "assistant", "zebra ten", {}, "agent coordinator"))}
        got = self.find("zebra", "-n", "20").splitlines()
        for hit, (text, who) in want.items():
            with self.subTest(text):
                self.assertIn(f"| {who}", next(line for line in got if line.endswith(f"| {hit}")))
        self.assertNotIn("owner", self.find("quagga"))


class Sources(World):
    def test_only_this_project(self):
        lane = self.main.with_name("pro ject-wt") / "gone"
        rows = (
                ("ses_a", self.main, None, True), ("ses_sub", self.main / "sub", None, True),
                ("ses_gone", lane, None, True), ("ses_home", self.top, "ses_a", True),
                ("ses_other", self.other, None, False), ("ses_otherchild", self.other, "ses_a", False),
                ("ses_nowhere", self.top, None, False), ("ses_lost", self.top / "old-wt" / "x", "ses_a", False))
        if not (loose := selftest.loose(self.top)):  # then these stand in another project, the one around the temp folder
            rows = [x for x in rows if x[0] not in ("ses_home", "ses_nowhere", "ses_lost")]
        for sid, folder, parent, _ in rows:
            self.session(sid, folder, parent)
            self.say(sid, "assistant", f"narwhal {sid}")
        got = self.find("narwhal", "-n", "20")
        for sid, _, _, ours in rows:
            with self.subTest(sid):
                self.assertEqual(f'" {sid} |' in got, ours)
        self.assertEqual("left out: 1 child chat " in got, loose, got)

    def test_docs_and_reports_name_their_line(self):
        self.put(self.main / "docs/look.md", "# Look\n\nplain\n\n## Lamp\n\nThe okapi lamp is green.\n")
        self.put(self.main / "docs/.env", "okapi=1\n")
        self.put(self.main / "docs/secrets.md", "okapi\n")
        git(self.main, "add", "-A")
        git(self.main, "commit", "-q", "-m", "x")
        self.put(self.main / "docs/new.md", "okapi, not in git\n")
        self.put(self.main / ".work/lamp/report.md", "one\n\nthe okapi report\n")
        for folder in ("vault/x", "clone/.git", "lamp/node_modules", "page/.obsidian"):
            self.put(self.main / ".work" / folder / "a.md", "okapi copy\n")
        self.put(self.main / ".work/page/b.md", "okapi copy\n")
        self.put(self.main / ".work/lamp/pack-1.md", "okapi copy\n")
        self.assertEqual(sorted(self.ids("okapi")), [".work/lamp/report.md:3", "docs/look.md:7"])
        self.assertEqual(self.ids("okapi", "--in", "reports"), [".work/lamp/report.md:3"])

    def test_a_doc_is_found_however_long_it_grows_and_a_big_log_is_named(self):
        def ends_with_okapi(name, size):
            end = f"\n\nthe okapi wish of {name}\n"
            return ("a line of filler\n\n" * (size // 18 + 1))[:size - len(end)] + end
        self.put(self.main / "docs/plan.md", ends_with_okapi("git", files.BIG + 1))
        git(self.main, "add", "-A")
        git(self.main, "commit", "-q", "-m", "x")
        for name, size in (("docs/plan.md", files.BIG + 1), ("lamp/edge.md", files.BIG), ("lamp/log.md", files.BIG + 1)):
            self.put(self.main / ".work" / name, ends_with_okapi(name, size))
        found = lambda: {hit.rpartition(":")[0] for hit in self.ids("okapi", "-n", "20")}
        self.assertEqual(found(), {"docs/plan.md", ".work/lamp/edge.md"})
        self.assertIn("left out, over 1 MB: .work/docs/plan.md, .work/lamp/log.md\n", self.find("okapi"))
        self.put(self.main / ".kit/kit.json", json.dumps({"docs_folder": ".work/docs/"}))  # docs that git never sees
        self.assertEqual(found(), {"docs/plan.md", ".work/docs/plan.md", ".work/lamp/edge.md"})
        self.assertIn("left out, over 1 MB: .work/lamp/log.md\n", self.find("okapi"))
        for unfit in ("", ".", ".work/", ".work/kit", "../other", 7):  # no folder that docs may stand in: it makes no doc of a log
            with self.subTest(docs_folder=unfit):
                self.put(self.main / ".kit/kit.json", json.dumps({"docs_folder": unfit}))
                self.assertEqual(found(), {"docs/plan.md", ".work/lamp/edge.md"})

    def test_since_and_count(self):
        self.session("ses_a")
        new, old = self.say("ses_a", "user", "the ibex", 2), self.say("ses_a", "user", "an ibex", 100)
        self.assertEqual(self.ids("ibex"), [new, old])
        self.assertEqual(self.ids("ibex", "--since", "1"), [new])
        self.assertEqual(self.ids("ibex", "-n", "1"), [new])

    def test_a_source_that_cannot_be_read_is_never_nothing_found(self):
        self.put(self.main / ".work/lamp/report.md", "a tapir\n")
        self.session("ses_a")
        self.say("ses_a", "user", "a tapir too")
        self.assertIn("NOTHING FOUND", self.find("unheard"))
        self.db.execute("alter table session_message rename to gone")
        self.db.commit()
        got = self.find("tapir")
        self.assertIn("NOT READ chats", got)
        self.assertIn("a tapir too", got)  # what an earlier call read still answers
        self.assertNotIn("NOTHING FOUND", self.find("unheard"))
        index.place().unlink()
        for argv in (["unheard"], ["tapir", "--in", "chats"]):
            with self.subTest(argv), self.assertRaisesRegex(common.Refused, "chats") as e:
                self.find(*argv)
            self.assertEqual(e.exception.code, 2)


class Index(World):
    def test_each_call_takes_in_what_is_new_and_drops_what_is_gone(self):
        self.session("ses_a")
        self.say("ses_a", "user", "first gecko", 5)
        last = self.say("ses_a", "assistant", "second gecko", 4)
        report = self.main / ".work/lamp/report.md"
        self.put(report, "a gecko report\n")
        self.assertEqual(len(self.ids("gecko")), 3)
        self.part(last, "ses_a", "text", NOW, text="a late gecko part")
        self.assertIn("late", self.find("late gecko"))
        new = self.say("ses_a", "user", "third gecko", 1)
        self.put(report, "nothing here any more\n")
        self.assertEqual(sorted(self.ids("gecko")), ["msg_1", "msg_2", "msg_3"])
        self.db.execute("delete from session_message where id in (?, ?)", (last, new))  # two were taken back
        self.db.commit()
        self.say("ses_a", "user", "fourth gecko", 0)
        self.assertEqual(sorted(self.ids("gecko")), ["msg_1", "msg_2"])
        self.assertNotIn("second", self.find("gecko"))
        self.db.execute("delete from session_v2")
        self.db.commit()
        self.assertEqual(self.ids("gecko"), [])

    def test_only_the_changed_is_read_again(self):
        for sid in ("ses_a", "ses_b"):
            self.session(sid)
            self.say(sid, "user", "a lynx")
        self.find("lynx")
        self.say("ses_b", "user", "one lynx more")
        with mock.patch.object(opencode, "messages", wraps=opencode.messages) as read:
            self.find("lynx")
        self.assertEqual([c.args[0] for c in read.call_args_list], ["ses_b"])

    def test_a_broken_or_old_index_is_built_again(self):
        self.session("ses_a")
        self.say("ses_a", "user", "a lynx")
        self.find("lynx")
        good = index.place().read_bytes()
        for name, harm in (("no database", lambda: index.place().write_bytes(b"x" * 5000)),
                           ("half", lambda: index.place().write_bytes(good[:4096] + b"\0" * (len(good) - 4096))),
                           ("empty", lambda: index.place().write_bytes(b""))):
            with self.subTest(name):
                harm()
                self.assertEqual(self.ids("lynx"), ["msg_1"])

    def test_two_calls_at_once(self):
        for n in range(30):
            self.session(f"ses_{n}")
            self.say(f"ses_{n}", "user", f"a lynx {n}")
        kit = [*common.kit_cmd()[:-1], "-c", "import sys; sys.path.insert(0, sys.argv[1]); from find import cli; "
               "sys.exit(cli.main(['find', 'lynx', '-n', '3']))", str(Path(cli.__file__).parents[1])]
        done = []
        calls = [threading.Thread(target=lambda: done.append(common.run(kit, 60))) for _ in range(3)]
        [c.start() for c in calls], [c.join() for c in calls]
        self.assertEqual([(d.returncode, d.stdout.count("| owner |")) for d in done], [(0, 3)] * 3, done)

    def test_while_another_call_builds(self):
        self.session("ses_a")
        self.say("ses_a", "user", "a lynx")
        with mock.patch.object(common, "lock", side_effect=common.Held("held", "later", 3)):
            with self.assertRaises(common.Refused) as e:
                self.find("lynx")
            self.assertEqual(e.exception.code, 3)
        self.find("lynx")
        with mock.patch.object(common, "lock", side_effect=common.Held("held", "later", 3)):
            self.assertIn("NOT UP TO DATE", self.find("lynx"))


class Output(World):
    def test_a_key_is_masked_in_the_answer_and_in_the_index(self):
        self.session("ses_a", title=f"use {KEY}")
        hit = self.say("ses_a", "user", f"my puffin key is {KEY} ok")
        for got in (self.find("puffin"), self.find("--show", hit)):
            self.assertIn("puffin", got)
            self.assertNotIn(KEY[:12], got)
        self.assertNotIn(KEY.encode(), b"".join(p.read_bytes() for p in index.place().parent.glob("find.sqlite*")))

    def test_what_looks_like_a_key(self):
        for text, gone in ((f"x {KEY} y", KEY), ("EXAMPLE_API_KEY=abcd1234efgh5678", "abcd1234efgh5678"),
                           ('"password": "hunter22"', "hunter22"),
                           ("Bearer " + "abcdef0123456789xyz", "abcdef0123456789xyz"),
                           ("https://me:" + "pa55word@example.com", "pa55word"), ("ghp_" + "a1" * 15, "a1a1"),
                           ("-----" + "BEGIN PRIVATE KEY-----\nabc\n-----END PRIVATE KEY-----", "abc"),
                           ("aB3" * 14, "aB3aB3"), ("eyJhbGciOi." + "eyJzdWIiOjE.c2lnbmF0dXJl", "eyJzdWIi")):
            with self.subTest(text):
                self.assertNotIn(gone, mask.mask(text))
        for text in ("head 0123456789abcdef0123456789abcdef01234567", "msg_f29c7237c7001tAZfmFbcl847Xu", "120k tokens: 30",
                     "docs/2026-12-21-Some-long-name-of-a-page.md", "test_a_very_long_name_of_a_test_2"):
            with self.subTest(text):
                self.assertEqual(mask.mask(text), text)

    def test_long_texts_stay_short(self):
        self.session("ses_a", title="t" * 500)
        for n in range(40):
            self.say("ses_a", "user", f"{'word ' * 900} heron {n} {'more ' * 900}")
        got = self.find("heron", "-n", "40")
        self.assertLess(len(got), 6000)
        self.assertIn("heron", got.splitlines()[1])
        hit = self.ids("heron")[0]
        self.assertLess(len(self.find("--show", hit)), 6000)
        self.assertIn("heron", self.find("--show", hit))

    def test_show_gives_the_messages_around(self):
        self.session("ses_a")
        said = [self.say("ses_a", "user" if n % 2 else "assistant", f"number {n}", 10 - n) for n in range(9)]
        got = self.find("--show", said[4])
        self.assertEqual([n for n in range(9) if f"number {n}" in got], [2, 3, 4, 5, 6])
        self.put(self.main / ".work/lamp/report.md", "\n\n".join(f"line {n}" for n in range(9)))
        got = self.find("--show", ".work/lamp/report.md:9")
        self.assertEqual([n for n in range(9) if f"line {n}" in got], [2, 3, 4, 5, 6])

    def test_wrong_arguments(self):
        for argv in ([], ["x", "--in", "mail"], ["x", "-n", "0"], ["x", "--since", "-1"], ["x", "--what"],
                     ["x", "--show", "msg_1"], ["--show", "msg_unknown"], ["..."]):
            with self.subTest(argv), self.assertRaises(common.Refused) as e:
                self.find(*argv)
            self.assertEqual(e.exception.code, 2)


class Chunks(unittest.TestCase):
    def test_a_file_in_pieces(self):
        text = "# A\nintro\n\n## B\n\n| k | v |\n|---|---|\n| one | 1 |\n```\n# no heading\n```\ntail"
        self.assertEqual([(line, head, body) for line, head, body in files.pieces(text)], [
            (2, "A", "intro"), (6, "A > B", "| k | v |"), (8, "A > B", "| one | 1 |"),
            (9, "A > B", "```\n# no heading\n```\ntail")])

    def test_a_long_message_in_pieces(self):
        text = "a" * 3000 + "\n\n" + "short\n\n" * 10 + "word " * 600
        got = chats.pieces(text)
        self.assertLessEqual(max(map(len, got)), chats.PIECE)
        self.assertEqual("".join("".join(got).split()), "".join(text.split()))
