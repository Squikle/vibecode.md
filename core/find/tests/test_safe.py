"""kit find: what must stay out of the answer, and what must never be lost from it. Invented data only.

An example key is put together at run time: written whole, a scanner of the repository takes it for a real one."""
import json
import os
import random
import re
import sqlite3
import string
import time
import unittest
from unittest import mock

import common
from engine import said
from find import chats, files, index, mask, rank
from find.tests.test_find import HOUR, KEY, NOW, World, git
from habits.calls import hide

HEX, MIX = "5f4dcc3b5aa765d61d8327deb882cf99", "4eC39HqLyjWDarjtT1zdp7dc"
SLASH = "wJalrXUtnFEMI" + "/K7MDENG/bPxRfiCYzzzzzzKEY1"
BEGIN, END = "-----" + "BEGIN", "-----" + "END"
QUESTION = "Some context first. " * 80 + "I would delete the emu database right now. " + "More text here. " * 80


def link(at, to):
    """False: this Windows user may make no links to files."""
    at.parent.mkdir(parents=True, exist_ok=True)
    if common.WIN and to.is_dir():
        import _winapi
        _winapi.CreateJunction(str(to), str(at))
        return True
    try:
        os.symlink(to, at, target_is_directory=to.is_dir())
    except OSError:
        return False
    return True


class Files(World):
    def test_a_link_counts_only_when_it_ends_in_this_project(self):
        self.put(self.other / "docs/plan.md", "a wombat of the other project\n")
        self.put(self.top / "outside/.env", "a wombat of a login file\n")
        lane = self.main.with_name("pro ject-wt") / "one"
        git(self.main, "worktree", "add", "-q", str(lane))
        self.put(lane / "notes/own.md", "a wombat of a lane\n")
        self.put(self.main / "docs/sub/plan.md", "own\n")
        self.put(self.main / "docs/inner.env", "a wombat of a login file inside\n")
        git(self.main, "add", "-A")
        git(self.main, "commit", "-q", "-m", "x")
        (self.main / "docs/sub/plan.md").unlink()
        (self.main / "docs/sub").rmdir()
        for at, to in (("docs/sub", self.other / "docs"), (".work/j", self.other / "docs"), (".work/lane", lane / "notes")):
            self.assertTrue(link(self.main / at, to))
        made = [link(self.main / at, to) for at, to in ((".work/a/linked.md", self.other / "docs/plan.md"), (".work/a/env.md", self.top / "outside/.env"),
                                                        (".work/a/inner.md", self.main / "docs/inner.env"))]
        self.assertEqual(self.ids("wombat", "-n", "20"), [".work/lane/own.md:1"])
        self.assertIn("a link out of this project: docs/sub/plan.md", self.find("wombat"))
        if not all(made):
            self.skipTest("this account may make no link to a file: folders were looked at, files not")

    def test_private_names_stay_out(self):
        names = ("logins.md", "my-logins.old.md", "secrets.txt.md", "credentials.md", "passwords.md", "api-keys.md",
                 "id_ed25519.md", f"{KEY}.md")
        for n, name in enumerate((*names, "login-screen.md", "tokens.md")):
            self.put(self.main / ".work/a" / name, f"router admin wombat {n}\n")
        self.assertEqual(sorted(self.ids("wombat", "-n", "20")), [".work/a/login-screen.md:1", ".work/a/tokens.md:1"])
        self.assertNotIn(KEY, self.find("wombat"))
        self.assertNotIn(KEY.encode(), index.place().read_bytes())

    def test_a_dead_link_or_a_vanished_file_ends_nothing(self):
        for n in "abcxyz":
            self.put(self.main / f".work/{n}/r.md", f"numbat {n}\n")
            self.put(self.main / f".work/{n}.md", f"a numbat {n}\n")
        dead = link(self.main / ".work/m.md", self.main / ".work/nowhere.md")
        real = os.scandir

        class Gone:
            """An entry whose file goes away between the listing and the look at it."""
            def __init__(self, entry):
                self.entry, self.name, self.path = entry, entry.name, entry.path

            def __getattr__(self, name):
                return getattr(self.entry, name)

            def stat(self, **how):
                if self.name == "b.md":
                    raise FileNotFoundError(2, "gone")
                return self.entry.stat(**how)
        with mock.patch.object(files.os, "scandir", lambda at: [Gone(e) for e in real(at)]):
            got = self.find("numbat", "-n", "20")
        self.assertEqual(len(re.findall(r"\.md:1$", got, re.M)), 11)
        self.assertIn("gone, or a link to nothing: .work/b.md" + ", .work/m.md" * dead, got)
        self.assertEqual(len(self.ids("numbat", "-n", "20")), 12)

    def test_a_file_that_goes_before_it_is_read_is_named(self):
        for n in "ab":
            self.put(self.main / f".work/{n}.md", f"numbat {n}\n")
        real = common.read
        with mock.patch.object(common, "read", lambda at: None if str(at).endswith("a.md") else real(at)):
            got = self.find("numbat")
        self.assertIn(".work/b.md:1", got)
        self.assertRegex(got, r"NOT READ 1 of the reports: \.work/a\.md")


class Chats(World):
    def ask(self, sid, *pairs, hours=1):
        said = self.say(sid, "assistant", "", hours)
        self.part(said, sid, "tool", NOW, name="question", state={
            "input": {"questions": [{"question": q} for q, _ in pairs]}, "metadata": {"answers": [[a] for _, a in pairs]}})
        return said

    def test_a_question_is_the_agents_and_the_answer_the_owners(self):
        self.session("ses_a")
        self.ask("ses_a", (QUESTION, "No"), ("Which quoll colour?", "Teal please"))
        self.ask("ses_a", ("What is the key of the quokka?", HEX))
        for words, who, text in (("delete emu database", "agent builder", "delete the emu database"), ("no", "owner", "No"),
                                 ("quoll", "agent builder", "Which quoll"), ("teal", "owner", "Teal please")):
            with self.subTest(words):
                head, body = self.find(words).splitlines()[:2]
                self.assertIn(f"| {who} |", head)
                self.assertIn(text, body)
                self.assertLessEqual(len(body), 304)
        self.assertIn("the owner answered: No)", self.find("delete emu database"))
        self.assertIn("answers the agent's question: Which quoll colour?)", self.find("teal"))
        shown = self.find("--show", self.ids("teal")[0])
        self.assertRegex(shown, r"(?s)\| owner \| .*Which quoll colour.*Teal please")
        self.assertNotIn(HEX, self.find("quokka"))

    def test_small_words_of_a_question_do_not_count(self):
        self.assertEqual(rank.terms("Why can't all tests run, and should they?"), ["tests", "run"])
        self.assertEqual(rank.terms("must all"), ["must", "all"])  # nothing else to look for

    def test_no_usable_database_is_said_and_the_rest_is_searched(self):
        self.put(self.main / ".work/a.md", "numbat\n")
        self.assertIn("NOTHING FOUND in 0 chats, 0 docs, 1 reports", self.find("quokka"))
        self.db.execute("pragma locking_mode = exclusive")
        self.db.execute("begin exclusive")
        connect = sqlite3.connect
        with mock.patch.object(sqlite3, "connect", lambda *a, **k: connect(*a, **{**k, "timeout": 0.1})):
            self.assertRegex(self.find("numbat"), r"NOT READ chats: their database: database is locked; what stands here is of")
            index._wipe()
            for argv, said in ((["quokka"], "nothing in 0 docs, 1 reports; NOT READ chats: their database: database is locked; fix"),
                               (["quokka", "--in", "chats"], "^gate: NOT READ chats: their database: database is locked; fix")):
                with self.subTest(argv), self.assertRaisesRegex(common.Refused, said) as got:
                    self.find(*argv)
                self.assertEqual(got.exception.code, 2)
        self.db.close()
        (self.top / "data/opencode/opencode.db").unlink()
        self.assertRegex(self.find("numbat"), r"numbat\nNOT READ chats: no OpenCode database at .* \(start OpenCode once\)\n")

    def test_the_answer_to_a_question_for_a_password_is_hidden(self):
        self.session("ses_a")
        asks = ("What is the router password?", "Password?", "Which PIN has the door?", "Give me the API_KEY of the shop",
                "The secret of the vault?", "Which token shall I use?", "What is the wifi pass?", "Both keys, please")
        for n, question in enumerate(asks):
            self.ask("ses_a", (f"emu{n} {question}", f"zebra gnu{n}x"), hours=n + 1)
        self.ask("ses_a", ("How shall the keyboard look?", "zebra stripes"))
        said = self.say("ses_a", "assistant", "", 1)
        self.part(said, "ses_a", "tool", NOW, name="question", state={  # only the header names it
            "input": {"questions": [{"header": "Password", "question": f"emu{len(asks)} What shall I use?"}]},
            "metadata": {"answers": [["zebra gnu"]]}})
        for n, question in enumerate((*asks, "What shall I use?")):
            with self.subTest(question):
                got = self.find(f"emu{n}")
                self.assertIn(question, got)
                self.assertIn("(the owner answered: <masked>)", got)
        self.assertEqual(len(self.ids("zebra", "-n", "20")), 1)
        self.assertNotIn(b"gnu", b"".join(p.read_bytes() for p in index.place().parent.glob("find.sqlite*")))

    def test_a_reversal_is_no_repeat(self):
        self.session("ses_a")
        old, new, same = (self.say("ses_a", "user", text, hours) for text, hours in (
            ("For the hall we use the green lamp, as decided with Kim", 900), ("Don't use the green lamp", 3),
            ("DON'T use  the green\nlamp", 1)))
        got = self.ids("hall green lamp")
        self.assertEqual(sorted(got), sorted([old, same]))
        self.assertIn("1 repeat ", self.find("hall green lamp"))
        self.ask("ses_a", ("Merge the ibis branch?", "No"), hours=9)
        self.ask("ses_a", ("Merge the ibis branch?", "Yes"), hours=2)
        got = self.find("ibis branch", "--in", "chats")
        self.assertTrue("answered: No" in got and "answered: Yes" in got, got)

    def test_what_comes_late_into_an_older_message(self):
        self.session("ses_a")
        first = self.say("ses_a", "user", "the lamp is teal", 9)
        asked = self.say("ses_a", "assistant", "let me ask", 8)
        self.part(asked, "ses_a", "tool", NOW - 8 * HOUR, name="question", state={"input": {"questions": [{"question": "Hue?"}]}})
        taken = self.say("ses_a", "user", "a cuscus", 7)
        self.say("ses_a", "synthetic", "the last one", 6)
        self.assertEqual(self.ids("cuscus"), [taken])
        answer = json.dumps({"name": "question", "state": {"input": {"questions": [{"question": "Hue?"}]},
                                                          "metadata": {"answers": [["Chartreuse"]]}}})
        for name, word, sql, more in (
                ("answer", "chartreuse", "update session_part set data = ?, time_updated = ? where type = 'tool'",
                 (answer, NOW)),
                ("edit", "maroon", "update session_message set data = ?, time_updated = ? where id = ?",
                 (json.dumps({"text": "the lamp is maroon"}), NOW + 1, first))):
            with self.subTest(name):
                self.db.execute(sql, more)
                self.db.commit()
                self.assertEqual(len(self.ids(word)), 1)
        self.part(asked, "ses_a", "text", NOW - 7 * HOUR, text="the verdict: cassowary")
        self.assertEqual(self.ids("cassowary"), [asked])
        self.say("ses_a", "synthetic", "the newest", -1)
        self.assertEqual(self.ids("potoo"), [])
        self.part(asked, "ses_a", "text", NOW - 7 * HOUR, text="after the clock was set back: potoo")
        self.assertEqual(self.ids("potoo"), [asked])
        self.assertIn("NOTHING FOUND", self.find("teal"))
        self.db.execute("delete from session_message where id = ?", (taken,))
        self.db.commit()
        self.assertIn("NOTHING FOUND", self.find("cuscus"))

    def test_chats_of_a_removed_worktree(self):
        lanes = self.main.with_name("pro ject-wt")
        (lanes / "left/node_modules").mkdir(parents=True)
        self.put(lanes / "dead/.git", f"gitdir: {self.main / '.git/worktrees/dead'}\n")
        self.put(lanes / "empty/.git", "")
        self.repo("pro ject-wt/foreign")
        git(self.other, "worktree", "add", "-q", str(lanes / "theirs"))
        for name in ("left", "dead", "empty", "gone", "foreign", "theirs"):
            self.session(f"ses_{name}", lanes / name)
            self.say(f"ses_{name}", "user", f"quokka {name}")
            with self.subTest(name):
                self.assertEqual(f" ses_{name} |" in self.find("quokka", "-n", "20"), name not in ("foreign", "theirs"))

    def test_a_lane_that_is_gone_by_either_kit(self):
        """The older kit had its lanes beside the project, the hidden folder has its own. The chats of both are the project's."""
        git(self.main, "init", "-q", "-b", "main", ".vibecode")
        for sid, folder, own in (("ses_old", self.main.with_name("pro ject-wt") / "gone", True), ("ses_new", self.main / ".vibecode/jobs/gone", True), ("ses_his", self.top / "gone", False)):
            self.session(sid, folder)
            self.say(sid, "user", f"quokka {sid}")
            with self.subTest(sid):
                self.assertEqual(f" {sid} |" in self.find("quokka", "-n", "20"), own)
        git(self.top, "init", "-q", "-b", "main")  # the folder around them is a repository too: that lane is no part of it
        self.assertIn(" ses_old |", self.find("quokka", "-n", "20"))

    def test_a_broken_record_is_named_and_ends_nothing(self):
        self.session("ses_a")
        self.say("ses_a", "user", "a bilby")
        self.put(self.top / "odd/.git", "")
        self.session("ses_odd", self.top / "odd")
        here = str(self.main)
        for sid, folder, metadata in (("ses_null", None, None), ("ses_half", here, "{"), ("ses_list", here, "[1]")):
            self.db.execute("insert into session_v2 values (?,null,?,'t',?,'b',1,1)", (sid, folder, metadata))
        self.db.commit()
        got = self.find("bilby", "--in", "chats")
        self.assertIn("1. ", got)
        self.assertRegex(got, r"NOT READ 4 of the chats")
        self.assertNotIn("NOTHING FOUND", self.find("unheard"))

    def test_a_mention_of_a_marker_swallows_nothing(self):
        self.session("ses_a")
        for text in (f"the scanner looks for {BEGIN} PRIVATE KEY----- in a file.\n\nThe kakapo lamp shall be green",
                     f"from `{BEGIN} PRIVATE KEY-----` the kea rule to `{END} PRIVATE KEY-----`",
                     "why do I see <system-reminder> in my chat? And the kiwi lamp shall be blue",
                     "why <system-reminder>? The weka is red.\n<system-reminder>the plugin says takahe</system-reminder>"):
            self.say("ses_a", "user", text)
        self.put(self.main / ".work/r.md", f"It looks for `{BEGIN} PRIVATE KEY-----`.\n\nThe moa rule: not on Friday.\n")
        for word, who in (("kakapo", "owner"), ("kea", "owner"), ("kiwi", "owner"), ("weka", "owner"), ("moa", "written")):
            with self.subTest(word):
                self.assertIn(f"| {who} |", self.find(word))
        self.assertIn("NOTHING FOUND", self.find("takahe"))
        self.assertEqual(said.own("<system-reminder>cut off here"), "")


class Mask(unittest.TestCase):
    def test_ways_to_write_a_key(self):
        for text in (
                "api key: {}", "**API key:** {}", "Secret access key: {}", "EXAMPLE_API_KEY is {}", "use the key {} for it",
                "my token is {}", "setx EXAMPLE_API_KEY {}", 'setx EXAMPLE_API_KEY "{}"', "--api-key {}", "--token {}",
                "API_KEY=`{}`", "`API_KEY` = `{}`", "| api_key | {} |", '{{\\"api_key\\": \\"{}\\"}}', '"apiKey":"{}"',
                "x-api-key: {}", "TINY_KEY={}", "private_key={}", "https://x.example/a?key={}", "https://{}@x.example/r.git",
                "$env:MY_TOKEN = '{}'", "token=\n{}", "The key:\n\n{}\n", "{} is my key", "EXAMPLE_ID={}",
                "API_KEY=x API_SECRET={}", "password {}", "https://x.example/token/{}/a.json"):
            for key in (HEX, MIX, SLASH, "0a1b2c3d-1111-2222-3333-444455556666"):
                with self.subTest(text=text, key=key):
                    got = mask.mask(text.format(key))
                    self.assertFalse([part for part in re.split("[/-]", key) if len(part) > 4 and part in got], got)

    def test_known_forms_and_passwords(self):
        for text, gone in (
                (f"sk_live_{MIX}", MIX), ("GOCSPX-" + "Ab1cd2Ef3gh4Ij5kl6Mn7op8Qr9s", "Ab1cd2"),
                ("ya29." + "a0AfH6SMBx1y2z3-abc_def", "a0AfH6"),
                ("bot 123456789:" + "AAHdqTcvCH1vGWJxfSe-ofSAs0K5PALDsaw", "AAHdqTcv"), (SLASH, "K7MDENG"),
                ("https://x.example/file/bot" + "123456789:" + "AAabcdefghijklmnopqrstuvwxyzabcdefg" + "/a.txt", "AAabcdef"),
                ("a" * 200 + KEY, KEY[3:]),
                ("sshpass -p zebra ssh me@host", "zebra"), ("docker login -u me -p 'zebra' host", "zebra"), ("mysqldump -u me -pzebra db", "zebra"),
                ("ConvertTo-SecureString 'zebra gnu' -AsPlainText", "zebra"), ("Passwort: zebra", "zebra"), ("Kennwort: zebra", "zebra"), ('{"pin": 83749201}', "8374"), ("psql --password zebra", "zebra"), ("\u043c\u043e\u0439 \u043f\u0430\u0440\u043e\u043b\u044c: zebra", "zebra"),
                ("sk-" + "ant-api03-Ab1_cd-Ef2gh3ij4kl5", "Ab1_cd"),
                ('{"auths": {\n  "https://x.example/v1/": {\n    "auth": "emVicmE6Z251"\n  }}}', "emVicmE6"), ('{"identitytoken": "zebra"}', "zebra"),  # Docker's `config.json`
                ('{\\"auth\\": \\"emVicmE6Z251\\"}', "emVicmE6"), ("//x.example/:_auth=emVicmE6Z251", "emVicmE6"),
                ('"auth": "emVicmE6CmdudQ=="', "emVicmE6"),  # a line break in it, as Google's registry has
                ("DB_PASS=hunter2222", "hunter"), ("pwd: hunter2222", "hunter"),
                ("password is hunter2222", "hunter"), ("password=correcthorse", "correct"),
                ("password = correcthorse", "correct"), ("password: correcthorse\nnext", "correct"),
                ('{\\"password\\": \\"correcthorse\\"}', "correct"),
                ("Authorization: Basic " + "dXNlcjpwYXNzd29yZDEyMw==", "dXNlcjpw"),
                ("curl -u me:" + "pa55word https://x.example", "pa55"),
                ("postgres://me:" + "p4ss@w0rd99@host/db", "w0rd99"),
                (f"{BEGIN} PGP PRIVATE KEY BLOCK-----\nlQOYBGxyz/12\n{END} PGP PRIVATE KEY BLOCK-----", "lQOYBG"),
                (f"{BEGIN} RSA PRIVATE KEY-----\nProc-Type: 4,ENCRYPTED\n\n{MIX * 3}\nabcd==\n and so on", "abcd"),
                (f"{BEGIN} PRIVATE KEY-----\\n{MIX * 2}\\n{MIX}\\n{END}", MIX)):
            with self.subTest(text):
                self.assertNotIn(gone, mask.mask(text))

    def test_a_name_hides_the_rest_of_its_line(self):
        for name in ("pass", "pw", "pwd", "password", "passwd", "secret", "token", "key", "Password", "API_KEY", "apiKey",
                     "db_pass", "client-secret", "**token**", '"password"', '\\"key\\"', "`pw`", "password1",
                     "key for the router", "Password (router, upstairs)", "password for the router",
                     *(name + more for name in ("pass", "secret", "token", "key") for more in (" " * 12, " (box)"))):
            for link, value in ((":", "x7"), (": ", "zebra"), ("=", "qwertzuiopasdfghjklm"),
                                (" = ", '"correct horse staple"'), (" -> ", "zebra 99"), ("->", "Tr0ub4dor"),
                                (" is ", "zebra"), (": ", "`zebra` and gnu")):
                text = f"user: admin {name}{link}{value}\nthe okapi stays"
                with self.subTest(text):
                    got = mask.mask(text)
                    self.assertFalse([w for w in re.findall(r"\w+", value) if w in got.split(link.strip(), 1)[-1]], got)
                    self.assertIn("\nthe okapi stays", got)
        for name in ("pass", "secret", "token", "key"):
            for text in (f'{{"{name}": {{"value": "zebra"}}}}', f"{name}: value zebra", f"{name} = value: zebra"):
                self.assertNotIn("zebra", mask.mask(text), text)
        for text in ("Password:\n\nzebra\n", "the password is\n```\nzebra\n```", "password: " + " " * 5000 + "zebra"):
            self.assertNotIn("zebra", mask.mask(text), text[:40])
        got = mask.mask("key: " + "zebra " * 30 + "x" * 100 + "gnu " + "okapi " * 50)  # a long line comes back
        self.assertNotRegex(got, "zebra|gnu")
        self.assertIn("okapi", got)

    def test_a_key_that_the_end_of_a_line_cuts(self):
        for text, want in (("no login with gh" + "p_Zebra1Zeb", "no login with <masked>"), ("x gh" + "p_Zebra1Ze\n     | bra1Zebra1Z y", "x <masked> y"), ("gh" + "p_Zebra1Ze\nbra1Zebra1Z\nz", "<masked>\nz"),
                           ("it begins with gh" + "p_\nand 36 letters", None), ("sk-" + "learn-extra\nv2 of it", None), ("npm_config_x1\ny", None),
                           ("gh" + "p_ZebrAbZebrCd\n     | Zebr1aZebr1aZebr1aZebr1a y", "<masked> y"), ("gh" + "p_ZebrAbZebrCd\nZebr1aZebr1aZebr1aZebr1a y", "<masked> y"),
                           ("Error: x\n     | gh" + "p_ZebrAb\n     | Zebr1aZebrAb\n     | Zebr1aZebrAbZe is no path", "Error: x\n     | <masked> is no path"),
                           ("password: zebra\n     | gnu is wrong", "password: <masked> is wrong"), ("DB_PASS\n     | WORD=zebra", "DB_PASS\n     | WORD=<masked>"),
                           ("pass\n     | word: zebra gnu\nx", "pass\n     | word: <masked>\nx"), ("glpat-\nsome word", None), ("glpat-\nglpat-", None)):
            with self.subTest(text):
                self.assertEqual(mask.mask(text), text if want is None else want)

    def test_a_key_that_the_console_breaks_anywhere(self):
        """Each kind, at each place, also in its beginning and over three lines: judged as the word it was. Ten letters of it in a row are too many."""
        rnd = random.Random(7)
        for begin, size, more in (("gh" + "p_", 36, ""), ("github" + "_pat_", 60, "_"), ("glpat" + "-", 20, "-_"), ("sk-" + "ant-api03-", 95, "-_"), ("sk" + "-", 48, ""), ("xoxb" + "-", 50, "-"), ("AI" + "za", 35, "-_"),
                                  ("GOCSPX" + "-", 28, "-_"), ("hf" + "_", 34, ""), ("npm" + "_", 36, ""), ("gsk" + "_", 52, ""), ("sk_" + "live_", 24, ""), ("ya29" + ".", 60, "-_"), ("83749201" + "7:", 35, "-_")):
            for _ in range(6):
                own = "".join(rnd.choice(string.ascii_letters + string.digits + more) for _ in range(size))
                key = begin + own
                for at in range(1, len(key)):
                    for cut in (at,), sorted({at, rnd.randrange(1, len(key))}):
                        text = "\n     | ".join(["no path", *(key[a:b] for a, b in zip((0, *cut), (*cut, None)))]) + " here"
                        got = mask.mask(text).replace("\n     | ", "")
                        if shown := [own[i:i + 10] for i in range(size - 9) if own[i:i + 10] in got]:
                            self.fail(f"{begin} cut at {cut}: {shown[0]} in {got}")
                        self.assertTrue(got.startswith("no ") and got.endswith(" here"), got)

    def test_a_colour_mark_ends_no_key(self):
        """In the middle of it, before it, and where the console breaks it; with its ESC and without."""
        own = "Zebr1aQuo2kkaGnu3Emu"
        for sign in ("\x1b[31m", "[31m", "\x1b[0m\n\x1b[36;1m     | \x1b[31;1m", "[0m\n[36;1m     | [31;1m", "\n[31;1m[0m[36;1m     | [31;1m"):
            for begin in ("glpat" + "-", "EXAMPLE_KEY="):
                for at in range(len(begin + own)):
                    text = "it is " + sign.join(((begin + own)[:at], (begin + own)[at:at + 5], (begin + own)[at + 5:])) + " here"
                    got = re.sub(r"\x1b?\[[0-9;]+m|\n +\| ", "", mask.mask(text))
                    self.assertFalse([own[i:i + 10] for i in range(11) if own[i:i + 10] in got], (text, got))
        for text in ("rate(total[5m]) and x[10m]", "it took[30ms] or [5min]", "took [2m30s] in all", "every [5minutes], load [1m/5m/15m], range [1m-5m]", "\x1b[31mred\x1b[0m"):
            self.assertEqual(mask.mask(text), text)

    def test_a_move_of_the_cursor_hides_no_key(self):
        """Behind a word, as a spinner leaves it, and in the middle of the key: no blank stands in the text. What else the text holds changes nothing:
        a line that hides more letters, or a second key of the other shape. Both doors: `kit find`, `kit habits`."""
        for move in "\x1b[2K\x1b[1G", "\x1b[12C", "\x1b[5;20H\x1b[1A":
            for start, own in ("hf_", "zebraquokkagnuemuokapilynxotterwolf"), ("glpat-", "Zebr1aQuo2kkaGnu3Emu"):  # only its beginning tells
                behind, middle = f"done{move}{start}{own} here", f"it is {start}{own[:9]}{move}{own[9:]} here"
                plain = f"progress{move}key: the value is shown in the table below, see there for more"
                for shape, text in ("behind a word", behind), ("in the middle", middle), ("a plain line beside it", f"{middle}\n{plain}"), ("both shapes", f"{middle}\n{behind}"):
                    for door in mask.mask, hide:
                        with self.subTest(shape, move=move, start=start, door=door.__name__):
                            got = door(text)
                            self.assertFalse([own[i:i + 9] for i in range(len(own) - 8) if own[i:i + 9] in got], got)
            self.assertEqual(mask.mask(f"done{move}ok"), f"done{move}ok")

    def test_the_message_below_a_hidden_value_stays(self):
        """PowerShell shows the command, underlines it and says below what is wrong: `kit habits` counts by that line."""
        for code, shown in (("$token = Get-Thing", "$token = <masked>"), ("$key =", "$key ="), ("$pw = $a.Substring(0, 9)", "$pw = <masked>")):
            for line in ("~~~~~~~~~", " " * 60 + "~", "^^^^ here", "---   ^ here", "----^^^^^^ here", "++++++++", "____^"):
                with self.subTest(code, line=line):
                    got = mask.mask(f"Line |\n   2 |  {code}\n     | {line}\n     | The term 'Get-Thing' is not recognized").splitlines()
                    self.assertEqual((got[1], got[-1]), (f"   2 |  {shown}", "     | The term 'Get-Thing' is not recognized"))

    def test_a_sign_of_an_underline_behind_the_break_ends_no_key(self):
        for sign in "~", "-", "^", "--":
            for name in "EXAMPLE_KEY=", "password: ":
                with self.subTest(sign, name=name):
                    self.assertNotIn("Quo2kkaGnu3Emu", mask.mask(f"no {name}Zebr1a\n     | {sign}Quo2kkaGnu3Emu here"))
        rnd = random.Random(5)
        for name, size, count in ("EXAMPLE_KEY=", 32, 21), ("password: ", 16, 18):
            for n in range(count):
                own = "".join(rnd.choices(string.ascii_letters + string.digits, k=size - 2)) + "7"
                cut = len(own) - 10 - n % 5  # a longer rest is hidden for its own look
                with self.subTest(name, n=n, cut=cut):
                    got = mask.mask(f"no {name}{own[:cut]}\n     | ~{own[cut:]} here")
                    self.assertFalse([own[i:i + 10] for i in range(size - 10) if own[i:i + 10] in got], got)

    def test_a_macs_own_temp_folder_is_no_key(self):
        """Its names are made up by the system, and as a key may hold a `/`, many such paths were taken for one. A key in such a path still goes.
        One that holds `pwd` by chance is left to the rule for passwords: about one in 2,000."""
        rnd, low = random.Random(7), string.ascii_lowercase + string.digits + "_"
        own = "/private/var/folders/xk/hfkw4m283qz_xb_p7dgwt51s0000gn/T/tmp3imq8m8o"
        tops = [own, f"/System/Volumes/Data{own}", *("/var/folders/{}/{}0000gn/T/tmp{}".format(*("".join(rnd.choices(low, k=n)) for n in (2, 24, 8))) for _ in range(300))]
        for text in (f"{top}{end}" for top in tops if "pwd" not in top for end in ("", "/garden shop", "/garden shop/.vibecode/jobs/a", "/shop2/.vibecode/jobs/b12", "/Shop2")):
            self.assertEqual(mask.mask(text), text)
        for text in (f"my token {own}/{{}}", f"{own}/{{}} token"):  # beside such a name a short one is a key too
            self.assertNotIn("Zebr1a", mask.mask(text.format("Zebr1aZebr1aZe")))
        for key in (KEY, MIX, SLASH, "bPxR3fiCYz" + "/K7mDENg9/qL2wJ8alrXUt", "Ab1cd2Ef3gh4Ij5k", "ZbyStAaVElDk" + "LgosmnQO", HEX):
            for text in (f"{own}/{key}", f"{own}/{key}/a.json", f"{own}/garden/{key}", f"{key}{own}/shop", f"{own.rpartition('/')[0]}/{key}"):
                with self.subTest(text):
                    self.assertNotIn(key, mask.mask(text))
        cut = "/var/folders/p2/nsmtkmkq4gn8l5kpym2ze9pw0000gn/T/tmpnc52x8od/Vf9I0xf6B4Is" + "0LN5QQvmdZqJ"  # `pw` and `Is` by chance: a rule takes the end alone
        self.assertNotIn("Vf9I0x", mask.mask(cut))

    def test_what_the_console_breaks_and_is_no_key_stays(self):
        for text in ("Get-Content: x.ps1:3\n     |  Cannot find path 'C:\\Projects\\shop\\web\\OrderListView2Han\n     | dler\\page.txt' because it does not exist.",
                     "Line |\n   3 |  npm run build2\n     |  ~~~~~~~~~~~~~~\n     | The term 'npm' is not\n     | recognized as a name of a cmdlet", "a list\n    | one\n    | two2\n    | three",
                     "the task-\n     | list2 of the risk-\n     | register is long, as is the key-\n     | board", "commit 0123456789abcdef0123\n     | 456789abcdef01234567"):
            with self.subTest(text):
                self.assertEqual(mask.mask(text), text)

    def test_a_wish_keeps_the_words_behind_a_value(self):
        for text, want in (("The token is wrong. Make it blue", "The token is <masked>. Make it blue"), ("My key: zebra7 and make it blue", "My key: <masked> and make it blue"),
                           ("The password is my old zebra. Make it blue", "The password is <masked>. Make it blue"), ("The pass is \"old zebra\" and make it blue", "The pass is \"<masked>\" and make it blue"),
                           ("password: my old zebra", "password: <masked>"), ("key: zebra", "key: <masked>")):
            with self.subTest(text):
                self.assertEqual(mask.mask(text, line=False), want)
                self.assertNotIn("blue", mask.mask(text))

    def test_prose_with_such_a_name_stays(self):
        for text in ("the key point is that reviews are slow", "token count: 1200", "120k tokens: 30",
                     "pass the file: it is big", "write key: value in the config", "key: value", "the key is to ask first",
                     "the secret is that nobody reads", "this pass is only for the docs", "monkey: brown", "hotkey: F4", "author: ann", "oauth: on", "auth: add the login page", "fix(auth): keep the session",
                     "the auth is broken since Friday", "auth = require('./auth')", "auth: false", "auth: required", "auth: c29tZSB3b3Jkcw==", '"auth": "authorization-code"', "auth: 0123456789abcdef0123456789abcdef01234567",
                     "a compass = a tool", "keys: up, down",
                     "the token goes to the other side", "pwned: no", "`key: value` in a config", "`key = value`",
                     "key: value, one a line", '{"key": "value"}',
                     "token:\nzebra9911"):  # decided: only a password's name reaches to the next line
            with self.subTest(text):
                self.assertEqual(mask.mask(text), text)

    def test_no_text_takes_long(self):
        """Each took 14 s to over 25 s, or grew with the square of its length. Now under a second."""
        for text in ("password" + " " * 40000, "password" * 5000, "pwd" * 100000, "login -p" * 5000, "--password " * 4000, "login " * 8000, "sshpass -p " * 4000, "\u043f\u0430\u0440\u043e\u043b\u044c" * 5000, "password: " * 4000, "password is " * 4000,
                     "http://a:b/" * 4000, "http://a:b@" * 4000, "://" + "a:" * 20000, "eyJaaaaaaaa-" * 4000, "--user" * 6000,
                     "token" * 8000, "auth " * 8000, "auth:" * 8000, "auth: " + "a1" * 20000, "gh" + "p_a1" * 6000 + ".", "gh" + "p_a1" * 6000 + " " * 20000 + ".", "eyJ" * 9000, ("eyJ" + "a" * 199) * 200, "token" + " " * 40000 + "x", "key for " * 5000, "password" + "\"" * 40000, "bearer " * 6000,
                     "a1\n     | " * 8000, "a1 " * 20000 + "\n     | " * 4000, "gh" + "p_\n" * 9000, ("sk-" + "ant-") * 6000 + "1", "pin " * 9000, "x\n" + " " * 40000 + "| y", ("b1" * 200 + "\n     | ") * 100, "x\n     | " + "/sk-" * 25000 + ":" + KEY,
                     "x\n     | " + "[0m" * 14000, "[1;" * 14000,
                     "basic " * 6000, f"{BEGIN} PRIVATE KEY-----" + " " * 40000 + ".",
                     f"{BEGIN} PRIVATE KEY-----\n" + "A1b2" * 10000 + ".",
                     f"{BEGIN} PRIVATE KEY-----\n" + "abcd1234abcd1234abcd\n" * 2000 + ".", "aB3xK9" * 7000, "a." * 20000,
                     "a" * 20000 + "." * 20000, "<system-reminder>" * 3000, "<system-reminder><background-result>" * 1500):
            with self.subTest(text[:40]):
                start = time.monotonic()
                mask.mask(text)
                said.own(text)
                self.assertLess(time.monotonic() - start, 5)

    def test_no_file_of_the_repository_holds_such_a_form(self):
        """GitHub raised an alarm over an example here, and the owner took it for a key of theirs."""
        top, forms = common.HERE.parent, [mask.HEADER, *(rule for _, rule, _ in mask.RULES[1:3])]
        if not (top / ".git").exists():
            self.skipTest("a copy without git")
        listed = common.git("ls-files", "-z", "--cached", "--others", "--exclude-standard", cwd=top)
        names = [x for x in listed.split("\0") if x and (top / x).is_file()]
        self.assertIn("core/find/mask.py", names)
        found = [f"{name}: {text[:12]}..." for name in names for form in forms
                 for text in {m[0] for m in form.finditer((top / name).read_text(encoding="utf-8", errors="replace"))}]
        self.assertEqual(found, [])

    def test_what_is_no_key_stays(self):
        sha = "0123456789abcdef0123456789abcdef01234567"
        for text in (f"head={sha}", f"the key file, commit {sha}", "the token of ses_f29c7237c7001tAZfmFbcl847Xu ran out",
                     "the key file .work/reads/12-lamp-ses_f29c7237c7001tAZfmFbcl847Xu.1.md",
                     "key docs/research/2026-11-21-context-flat.md", "http://localhost:5173/@fs/C:/x",
                     "ssh://git@example.com/a",
                     "Components/Orders/OrderListView2Handler/ButtonBarView3",
                     "a basic understanding of tokens", "docker login -p", "ssh -p 2222 me@host", "a login; mkdir -p docs/new", "mysql -u me --port 3306", "git push -u origin main", "pin: 13", "pin: 3.14.2", "spin=20261223", "the key claude-opus-4-5-20251101"):
            with self.subTest(text):
                self.assertEqual(mask.mask(text), text)
