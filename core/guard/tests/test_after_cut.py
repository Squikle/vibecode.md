"""`after-cut.js`: what a shortened chat gets back, from the kit and the project's files, once for each cut, and that no failure of it reaches
the chat. The kit here is a stand-in beside a copy of the plug-in: the real one would ask the owner's OpenCode."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from guard_run import GUARD, NODE
from roles import goal

# `python` is this one: the one of the Microsoft Store, started with a test's home, installs a Python into the owner's registry
PATHS = {**os.environ, "PATH": os.pathsep.join([str(Path(sys.executable).parent), os.environ["PATH"]])}
KIT = """import sys
from pathlib import Path
assert sys.argv[1:3] == ["words", "--after"], sys.argv
print(sys.argv[3], file=open(Path(__file__).with_name("asked"), "a"))
if sys.argv[3] == "ses_bad": sys.exit("no kit")
if sys.argv[3] != "ses_none": print("GOAL of", sys.argv[3], "in", Path.cwd().name)
"""
BEGINS = """import sys
from pathlib import Path
print(*sys.argv[1:], file=open(Path(__file__).with_name("asked"), "a"))
if sys.argv[3] == "broken": sys.exit("no kit")
if sys.argv[2] == "--first" and sys.argv[3] != "build": print("GOAL for", sys.argv[3])
if sys.argv[2] == "--after": print("GOAL after")
"""
CUT, MARK = "<conversation-checkpoint>\nold talk, with [after the cut] in it", "[after the cut]"
# Each request of a chat: `messages` as the coding tool hands them over, then the step calls two tools at once, or none (`last`: its answer
# ends the turn). What the plug-in keeps in the chat is there at the next request; kept without a tool, it would start a step of its own.
RUN = """const [url, top, main, asked] = process.argv.slice(1), out = []
const { default: plugin } = await import(url), chats = {}
let how
const hooks = {}
const kept = async (m) => {
  if (how === "refuses") throw new Error("PLANTED")
  if (how === "hangs") return new Promise(() => {})
  chats[m.sessionID].push(m)
}
const hook = async (name, f) => { hooks[name] = f }
await plugin.setup({ tool: { hook }, location: { directory: top, project: { directory: top, canonical: main } }, session: { hook, synthetic: kept } })
for (const r of JSON.parse(asked)) {
  how = r.how
  const mine = (chats[r.chat] ??= []), e = { sessionID: r.chat, agent: r.agent ?? "other", messages: r.broken ? null : [] }
  if (r.cut) mine.length = 0
  if (e.messages && r.old) e.messages.push({ id: "c0", role: "user", content: [{ type: "text", text: r.text }] })
  if (e.messages && r.id) e.messages.push({ id: r.id, role: "user", content: [{ type: "text", text: r.text }] })
  e.messages?.push({ role: "tool", content: [{ type: "tool-result", result: 1 }] }, ...mine.map((m) => ({ role: "user", content: [{ type: "text", text: m.text }] })), { role: "user", content: "a later word" })
  let threw = ""
  await hooks[r.hook ?? "context"]?.(e)?.catch((x) => { threw = x.message })
  if (!r.hook && !r.last) await Promise.all([1, 2].map(() => hooks["execute.before"]?.({ sessionID: r.broken ? undefined : r.chat, tool: "shell" })))
  out.push({ threw, hooks: Object.keys(hooks).sort(), order: (e.messages ?? []).map((m) => m.content[0].text?.slice(0, 5) ?? m.role).join(" "), kept: mine.length, resume: mine.map((m) => m.resume), sees: (e.messages ?? []).filter((m) => m.content[0].text?.startsWith("[after the cut]")).map((m) => m.content[0].text), top: String(e.messages?.[0]?.content[0].text), goals: (e.messages ?? []).map((m) => String(m.content[0].text).split("GOAL").length - 1) })
}
process.stdout.write(JSON.stringify(out))
process.exit()"""


class AfterCut(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.top, self.main = Path(tmp.name, "tree"), Path(tmp.name, "first")
        self.put(self.top / "docs/rules.md", "RULE one\r\nRULE two\n")
        self.put(self.main / ".work/words.md", "## W1 |\nold, not ## W2 | yet\n\n## W2 |\nsay ## W2 | to them\n\n## W3 |\nnewest\n")
        self.put(self.main / ".work/seat", "ses_seat\n")
        self.put(self.top / "tools/state.py", "import sys\nprint('running', *sys.argv[1:])\n")
        python = ["python" if os.name == "nt" else "python3", "-I"]
        self.set = {"on": True, "agent": "lead", "chat": ".work/seat", "look": "Look: `x`.", "parts": [
            {"title": "Rules", "file": "./docs/rules.md"},
            {"title": "State", "run": [*python, "./tools/state.py", "{chat}", ".work"]},
            {"title": "Words", "file": ".work/words.md", "from": "## W2 |", "ask": 1000}]}

    def put(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())

    def ask(self, *requests, settings=None, kit=None, code=None):
        """`settings` False: the project has no list. `kit`: the text of the kit beside the plug-in, None: there is none."""
        file, beside = self.top / ".opencode/after-cut.json", self.main / "tools/kit"
        if settings is False:
            file.unlink(missing_ok=True)
        else:
            self.put(file, settings if isinstance(settings, str) else json.dumps(settings or self.set))
        self.put(beside / "package.json", '{"type": "module"}')
        self.put(beside / "guard/after-cut.js", code or (GUARD / "after-cut.js").read_text(encoding="utf-8"))
        if kit:
            self.put(beside / "kit.py", kit)
        done = subprocess.run([NODE, "--input-type=module", "-e", RUN, (beside / "guard/after-cut.js").as_uri(), str(self.top), str(self.main), json.dumps(requests)],
                              capture_output=True, text=True, encoding="utf-8", timeout=60, env=PATHS)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.said = done.stderr
        return json.loads(done.stdout)

    def test_all_of_it_once_for_each_cut_and_his_words_last(self):
        a, b = ({"chat": "ses_seat", "id": i, "text": CUT} for i in ("c1", "c2"))
        first, again, summary, second, still = self.ask({**a, "cut": True}, a, {**a, "hook": "compaction"}, {**b, "cut": True}, b)
        text = first["sees"][0]
        self.assertTrue(text.startswith(MARK), text)
        places = [text.find(x) for x in ("no recap", "Look: `x`.", "# Rules\nRULE one\nRULE two", f"# State\nrunning ses_seat {self.main / '.work'}", "# Words\n## W2 |\nsay ## W2 | to them\n\n## W3 |\nnewest")]
        self.assertEqual((places, -1 in places), (sorted(places), False), text)
        self.assertEqual(("old, not" in text, "NOT READ" in text, "characters" in text), (False, False, False), text)
        self.assertEqual([len(x["sees"]) for x in (first, again, second, still)], [1] * 4, "in every request, once")
        self.assertEqual([x["kept"] for x in (first, again, second, still)], [1] * 4)
        self.assertEqual({x["order"] for x in (first, again, summary, second, still)}, {"<conv [afte tool user"}, "in one place, or it is paid for twice")
        line = text.splitlines()[0]
        self.assertRegex(line, r"Read .*newest word wins.* clue\b.*look again", "it stands in the chat for hours")
        self.assertNotIn("question", line, "who waited for a yes read it as leave to go on without one")
        read = datetime.strptime(re.search(r"\d{4}-\d\d-\d\d \d\d:\d\d", line)[0], "%Y-%m-%d %H:%M")
        self.assertLess(abs((datetime.now() - read).total_seconds()), 180, "the clock on the wall here")
        self.assertEqual((first["resume"], first["hooks"]), ([False], ["compaction", "context", "execute.before", "prompt"]), "nobody is woken for it")

    def test_each_chat_of_a_kit_project_gets_what_the_kit_says(self):
        """No list is needed. The kit knows its roles and their children; for a chat it says nothing of, nothing is added."""
        ask = lambda chat, n, **more: {"chat": chat, "id": n, "text": CUT, **more}
        a, again, other, child, none, quiet, bad = self.ask(ask("ses_a", "e1", cut=True), ask("ses_a", "e1"), ask("ses_a", "e2", cut=True), ask("ses_b", "e5"),
                                                            ask("ses_none", "e3"), ask("ses_none", "e3"), ask("ses_bad", "e4"), settings=False, kit=KIT)
        self.assertEqual([[f"GOAL of {c} in tree" in x for x in r["sees"]] for r, c in ((a, "ses_a"), (again, "ses_a"), (other, "ses_a"), (child, "ses_b"))], [[True]] * 4)
        self.assertEqual([x["kept"] for x in (a, again, other, child)], [1] * 4)
        self.assertEqual([(x["sees"], x["kept"]) for x in (none, quiet)], [([], 0)] * 2)
        self.assertRegex(bad["sees"][0], r"(?s)NOT READ, .*\nNOT READ: .*words --after ses_bad: no kit", "never left out in silence")
        asked = self.main / "tools/kit/asked"
        self.assertEqual(asked.read_text().split(), ["ses_a", "ses_a", "ses_b", "ses_none", "ses_bad"], "asked once for each cut")
        for name, settings, there in (("with a list", None, True), ("for another chat", {**self.set, "chat": ".work/none"}, False), ("switched off", {**self.set, "on": False}, False), ("a broken one", "{", False)):
            with self.subTest(name):
                (one,) = self.ask(ask("ses_seat", "e1"), settings=settings, kit=KIT)
                text = one["sees"][0]
                self.assertEqual(("# Rules" in text, 0 < text.find("GOAL of ses_seat") < (text.find("# Rules") if there else len(text))), (there, True), text)

    def test_a_chat_that_no_order_began_holds_the_goal_from_its_first_request(self):
        """The coordinator had neither the goal nor the core values until its chat was first shortened."""
        def ask(chat, **more):
            return {"chat": chat, "id": "m1", "text": "hello", "agent": "coordinator", **more}
        order = goal.head(then=goal.ORDER) + "build it"
        cut = {"text": CUT, "id": "c1"}
        begun, again, summary, build, back, cut_, after, own, ordered, nameless, broken = self.ask(
            ask("ses_a"), ask("ses_a"), ask("ses_a", hook="compaction"), ask("ses_a", agent="build"), ask("ses_a"), ask("ses_a", cut=True, **cut), ask("ses_a", **cut),
            ask("ses_o", agent="build"), ask("ses_k", text=order), ask("ses_n", agent=""), ask("ses_b", agent="broken"), settings=False, kit=BEGINS)
        for name, x, want in (("the first request", begun, [1, 0, 0, 0]), ("each later one, at the same place", again, [1, 0, 0, 0]), ("the request for the summary, or the cache misses the whole chat", summary, [1, 0, 0, 0]),
                              ("it goes on as an agent of the owner's own", build, [0, 0, 0]),
                              ("and back", back, [1, 0, 0, 0]), ("shortened: the kit says it behind the summary, and nobody twice", cut_, [0, 1, 0, 0]), ("and then", after, [0, 1, 0, 0]),
                              ("an agent of the owner's own", own, [0, 0, 0]), ("an order holds it already", ordered, [0, 0, 0]),
                              ("OpenCode names no agent: the kit is not even asked", nameless, [0, 0, 0])):
            with self.subTest(name):
                self.assertEqual(([n for n in x["goals"]][:len(want)], sum(x["goals"]), x["threw"]), (want, sum(want), ""))
        self.assertEqual({x["order"].split()[0] for x in (begun, again, summary, back)}, {"[from"})
        self.assertRegex(broken["top"], r"(?s)NOT READ: .*words --first broken: no kit", "never left out in silence")
        self.assertEqual((self.main / "tools/kit/asked").read_text().splitlines(), ["words --first coordinator", "words --first build", "words --first coordinator", "words --after ses_a",
                                                                                    "words --first build", "words --first broken"], "asked once, not for each request")
        (bare,) = self.ask(ask("ses_a"), code="// no kit beside it\n" + (GUARD / "after-cut.js").read_text(encoding="utf-8").replace("../kit.py", "../none.py"))
        self.assertEqual((sum(bare["goals"]), bare["threw"]), (0, ""))

    def test_an_answer_right_after_the_cut_ends_the_turn_and_the_next_one_has_it_too(self):
        """Kept in the chat it would start one more step, which ends with the model's own answer: Claude refuses that, `failed` (2.6.6)."""
        a = {"chat": "ses_seat", "id": "c1", "text": CUT}
        answer, question, work, after = self.ask({**a, "cut": True, "last": True}, {**a, "last": True}, a, a)
        self.assertEqual([x["kept"] for x in (answer, question, work, after)], [0, 0, 1, 1], "only a step that calls a tool has one behind it")
        self.assertEqual([len(x["sees"]) for x in (answer, question, work, after)], [1] * 4)
        self.assertEqual(len({x["sees"][0] for x in (answer, question, work, after)}), 1, "the same letters, or the model's cache misses")

    def test_it_stops_when_the_window_is_full_again_right_after_three_cuts(self):
        """Claude Code's own stop: full again within 3 turns of the cut before, 3 times in a row."""
        a, full = {"chat": "ses_seat", "text": CUT}, {"chat": "ses_seat", "hook": "compaction"}
        rounds = lambda steps, between=(): [x for n in range(5) for x in [*[{**a, "id": f"c{n}", "cut": not i} for i in range(steps)], *between, full]]
        stops = lambda *x: [bool(r["threw"]) for r, q in zip(self.ask(*x), x) if q.get("hook") == "compaction"]
        self.assertEqual(stops(*rounds(1)), [False, False, True, False, False], "and his next word may try again")
        self.assertEqual(stops(*rounds(3)), [False, False, True, False, False])
        for name, x in (("four steps of work", rounds(4)), ("a word of his between", rounds(1, [{"chat": "ses_seat", "hook": "prompt"}])),
                        ("cuts by hand, no step between", [{**a, "id": "c1", "cut": True}, *[full] * 6]), ("a chat with no list", [{**x, "chat": "ses_other"} for x in rounds(1)])):  # and no kit
            with self.subTest(name):
                self.assertNotIn(True, stops(*x))
        said = self.ask(*rounds(1))[5]["threw"]
        self.assertRegex(said, r"within 3 steps of the last cut, 3 times in a row.*\.opencode/after-cut\.json.* \d+ characters")

    def test_who_gets_nothing(self):
        cut = {"id": "c1", "text": CUT}
        off = {**self.set, "on": False}
        for name, request, settings in (("no cut", {"chat": "ses_seat", "id": "m1", "text": "hello"}, None), ("another chat", {"chat": "ses_other", **cut}, None),
                                        ("switched off", {"chat": "ses_seat", **cut}, off), ("no settings that can be read", {"chat": "ses_seat", **cut}, "{")):
            with self.subTest(name):
                self.assertEqual(self.ask(request, settings=settings)[0]["sees"], [])
        self.assertIn("after-cut.json", self.said)
        (one,) = self.ask({"chat": "ses_other", "agent": "lead", **cut})
        self.assertEqual(len(one["sees"]), 1, "by its agent")

    def test_what_is_not_there_is_named_and_the_rest_stands(self):
        long = {**self.set["parts"][2], "title": "Long", "ask": 10}
        bad = [{"title": "Gone", "file": ".work/gone.md"}, {"title": "Cut", "file": ".work/words.md", "from": "## W9 |"}, {"title": "Broke", "run": [*self.set["parts"][1]["run"][:2], "./tools/none.py"]},
               {"title": "No tool", "run": ["no-such-program"]}, {"title": "Empty", "file": ".work/empty.md"}, {"title": "Neither"}]
        bad += [{"title": "Up", "file": "./../aside.txt"}, {"title": "Whole", "file": str(self.top.parent / "aside.txt")}]
        self.put(self.top.parent / "aside.txt", "NOT YOURS")
        half = {**self.set["parts"][2], "title": "Half", "run": ["no-such-program"]}
        self.put(self.main / ".work/empty.md", " \n")
        (one,) = self.ask({"chat": "ses_seat", "id": "c1", "text": CUT}, settings={**self.set, "parts": [self.set["parts"][0], *bad, half, long]})
        head, _, rest = one["sees"][0].partition("# Rules")
        for name in (*(x["title"] for x in bad), "Half"):
            self.assertRegex(head, rf"NOT READ.*{name}")
            self.assertRegex(rest, rf"(?m)^# {name}\nNOT READ: .+")
        self.assertRegex(rest, r"ENOENT.*gone\.md")
        self.assertNotIn("NOT YOURS", one["sees"][0])
        self.assertRegex(rest, r"(?s)# Half\nNOT READ: no-such-program.*\n## W2 \|.*newest")
        self.assertRegex(rest, r"(?s)# Long\n\(\d+ characters, over 10.*ask.*## W3 \|\nnewest", "nothing is cut")

    def test_a_program_has_its_time_and_only_the_newest_summary_counts(self):
        slow = [{"title": "Slow", "run": [*self.set["parts"][1]["run"][:2], "-c", "import time; time.sleep(20)"]}, self.set["parts"][0]]
        code = (GUARD / "after-cut.js").read_text(encoding="utf-8")
        self.assertEqual(code.count("WAIT = 20e3"), 1)
        (one,) = self.ask({"chat": "ses_seat", "id": "c1", "text": CUT, "old": True}, settings={**self.set, "parts": slow}, code=code.replace("WAIT = 20e3", "WAIT = 1e3"))
        self.assertRegex(one["sees"][0], r"(?s)NOT READ: .*not done in 1 s.*RULE two")
        self.assertEqual(one["order"], "<conv <conv [afte tool user", "behind the newest one")

    def test_no_failure_reaches_the_chat(self):
        a = {"chat": "ses_seat", "id": "c1", "text": CUT}
        refused, mended, after = self.ask({**a, "how": "refuses", "cut": True}, a, a)
        self.assertEqual([len(x["sees"]) for x in (refused, mended, after)], [1] * 3, "the chat did not keep it: this request has it all the same")
        self.assertEqual([x["kept"] for x in (refused, mended, after)], [0, 1, 1])
        self.assertIn("[after-cut] PLANTED", self.said)
        hangs, *broken = self.ask({**a, "how": "hangs", "cut": True}, *({"chat": "ses_seat", "broken": True, "hook": x} for x in ("context", "compaction", None, "prompt")))
        self.assertEqual((len(hangs["sees"]), [x["sees"] for x in broken]), (1, [[]] * 4))
        self.assertEqual({x["threw"] for x in (refused, mended, after, hangs, *broken)}, {""})


if __name__ == "__main__":
    unittest.main()
