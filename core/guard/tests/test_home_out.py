"""`home-out.js`: which rule files and skills reach a chat in the hidden folder. The coding tool here is a stand-in that hands over what OpenCode
2.6.6 does; that the real one takes it was tried with `../../engine/tests/by_hand_own.py`."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from guard_run import GUARD, NODE

RUN = """import { readFileSync } from "node:fs"
const { plugin } = await import(process.argv[2])
const { root, event, skills, early } = JSON.parse(readFileSync(0, "utf8")), hooks = {}
let steps = [] // what makes the list of skills, in the order in which it was registered: OpenCode's own step comes some time after the setup
const folders = (all) => { for (const x of skills) all.set(x.id, x) }
const made = () => { const all = new Map(); for (const step of steps) step === folders ? folders(all) : step({ list: () => [...all.values()], remove: (id) => all.delete(id) }); return [...all.values()] }
const stop = await plugin({ root }).setup({ session: { hook: async (name, f) => { hooks[name] = f } }, skill: { list: async () => ({ data: made() }),
  transform: async (f) => { steps.push(f); return { dispose: async () => { steps = steps.filter((x) => x !== f) } } } } })
if (early) steps.push((all) => { for (const x of all.list()) all.remove(x.id) }) // of another plugin, before the folders
steps.push(folders)
if (early) await hooks.prompt({})
else for (let n = 0; n < 40 && steps.length < 2 && skills.length; n++) await new Promise((ok) => setTimeout(ok, 50))
hooks.context(event)
stop()
await new Promise((ok) => setTimeout(ok, 0))
console.log(JSON.stringify({ event, skills: made().map((x) => x.id), hooks: Object.keys(hooks) }))"""
DATE = "Today's date: Thu Dec 24 2026"


class HomeOut(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.top = self.home / "work/project"
        self.hidden = self.top / ".vibecode"
        for at in self.top, self.hidden, self.home / "work/other":
            at.mkdir(parents=True)
            git = ["git", "-C", str(at), "-c", "user.name=t", "-c", "user.email=t@example.com"]
            subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
            subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
        self.lane = self.home / "work/lane"  # a worktree of the project that lies beside it
        subprocess.run(["git", "-C", str(self.top), "worktree", "add", "-q", "-b", "lane", str(self.lane)], check=True, capture_output=True)
        self.files = {"his": self.home / ".config/opencode/AGENTS.md", "above": self.home / "work/AGENTS.md", "other": self.home / "work/other/AGENTS.md",
                      "project": self.top / "AGENTS.md", "team": self.hidden / "AGENTS.md", "job": self.hidden / "jobs/a/AGENTS.md", "lane": self.lane / "AGENTS.md"}

    def rules(self, *names):
        return "\n\n".join(f"Instructions from: {self.files.get(x, x)}\nRULE-{x}\n" for x in names)

    def ask(self, text, *, sources=True, messages=(), skills=(), let_in=None, early=False, options=None):
        if let_in is not None:
            (self.hidden / ".kit").mkdir(exist_ok=True)
            (self.hidden / ".kit/kit.json").write_text(let_in, encoding="utf-8")
        part = {"type": "text", "text": f"Skills.\n\n{text}\n\n{DATE}"}
        if sources:
            part["metadata"] = {"experimental": {"instructions": [{"key": "core/instructions", "text": text}, {"key": "core/date", "text": DATE}]}}
        event = {"system": [{"type": "text", "text": "The role."}, part], "messages": list(messages), **({} if options is None else {"options": options})}
        done = subprocess.run([NODE, "--input-type=module", "-e", RUN, "x", (GUARD / "home-out.js").as_uri()], capture_output=True, text=True, encoding="utf-8", timeout=60,
                              input=json.dumps({"root": str(self.hidden), "event": event, "early": early, "skills": [{"id": x, "path": str(at)} for x, at in dict(skills).items()]}))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.said = done.stderr
        return json.loads(done.stdout)

    def test_only_the_projects_own_rules_stay(self):
        names = [*self.files, "https://example.com/rules.md"]
        ours = ["project", "team", "job", "lane"]
        for name, order in (("his first, as OpenCode has them", names), ("his last", names[::-1])):
            with self.subTest(name):
                got = self.ask(self.rules(*order))
                text = got["event"]["system"][1]["text"]
                self.assertEqual([x for x in order if f"RULE-{x}" in text], [x for x in order if x in ours])
                self.assertTrue(text.startswith("Skills.") and text.endswith(DATE), text)  # what stands around the rules stays
                self.assertEqual(got["event"]["system"][0]["text"], "The role.")
                self.assertEqual(got["hooks"], ["context", "compaction", "generate", "prompt"])

    def test_a_rule_that_only_speaks_of_such_a_line_is_whole(self):
        said = f"Instructions from: {self.files['project']}\nWrite it so:\nInstructions from: the owner\nRULE-end\n"
        self.assertIn("RULE-end", self.ask(said)["event"]["system"][1]["text"])

    def test_an_opencode_that_lists_no_sources(self):
        text = self.ask(self.rules("his", "project"), sources=False)["event"]["system"][1]["text"]
        self.assertEqual(("RULE-his" in text, "RULE-project" in text), (False, True))

    def test_a_rule_file_that_changed_in_an_open_chat(self):
        """The texts of OpenCode 2.6.6 (`InstructionDiscovery`), one for each file, with the news of other sources around them."""
        forms = {"whole": lambda x: "The instructions changed:\n" + self.rules(x), "new": lambda x: "New instructions apply from:\n" + self.rules(x),
                 "lines": lambda x: f"The instructions from {self.files.get(x, x)} changed. Here's the diff:\n```diff\n@@ -1,2 +1,2 @@\n-old\n+RULE-{x}\n ```\n\n Instructions from: /x\n```",
                 "gone": lambda x: f"The instructions from {self.files.get(x, x)} no longer apply.", "bare": self.rules}
        date, skills = "Today's date is now: Fri Dec 25 2026", "The available skills have changed.\n\n- one"
        says = lambda *parts: {"role": "system", "content": [{"type": "text", "text": "\n\n".join(parts)}]}
        typed = {**says(forms["whole"]("his")), "role": "user"}
        for one, his in forms.items():
            for two, ours in forms.items():
                with self.subTest(his=one, ours=two):
                    got = self.ask("", messages=[says(his("his")), typed, says(his("his"), ours("team")), says(skills, ours("project"), his("above"), his("https://example.com/c.md"), date), says(date)])
                    first, *more = got["event"]["messages"]
                    text = [x["content"][0]["text"].rstrip() for x in more]
                    self.assertEqual((first, text), (typed, [ours("team").rstrip(), "\n\n".join((skills, ours("project"), date)), date]))

    def test_a_lanes_own_rules_stay_behind_a_whole_file_of_theirs(self):
        """`nested-rules.js` puts them into the chat as an entry, which OpenCode tells in the same message, behind the rule files."""
        entry = f'<context key="nested-rules.x">\n{self.rules("project")}\n</context>'
        for form in "The instructions changed:\n", "New instructions apply from:\n":
            got = self.ask("", messages=[{"role": "system", "content": [{"type": "text", "text": f"{form}{self.rules('his')}\n\n{entry}"}]}])
            self.assertEqual([x["content"][0]["text"] for x in got["event"]["messages"]], [entry])

    def test_the_provider_of_claude_takes_them_from_elsewhere(self):
        """It reads `metadata`, and puts what it finds into an option of its own; which of the two hooks comes first is not known."""
        text = self.rules("his", "project")
        for options in {"claudeCodeInstructions": f"Skills.\n\n{text}\n\nmore", "effort": "high", "n": 1}, {}, None:
            with self.subTest(options):
                event = self.ask(text, options=options)["event"]
                sources = event["system"][1]["metadata"]["experimental"]["instructions"]
                self.assertEqual([("RULE-his" in x["text"], "RULE-project" in x["text"]) for x in sources], [(False, True), (False, False)])
                self.assertEqual(event.get("options"), options and {**options, "claudeCodeInstructions": f"Skills.\n\n{self.rules('project')}\n\nmore"})

    def test_only_the_projects_own_skills_stay(self):
        skills = {"mine": self.home / ".config/opencode/skills/mine/SKILL.md", "claudes": self.home / ".claude/skills/claudes/SKILL.md",
                  "opencode": "skill://opencode/SKILL.md", "projects": self.top / ".opencode/skills/projects/SKILL.md"}
        for early in False, True:  # by the clock, and before a message that comes sooner
            with self.subTest(early=early):
                self.assertEqual(self.ask("", skills=skills, early=early)["skills"], ["opencode", "projects"])
        self.assertEqual(self.ask("", skills=skills, let_in='{"let_in": ["mine"]}')["skills"], ["mine", "opencode", "projects"])

    def test_one_line_brings_the_rules_back(self):
        for let_in, want in (('{"let_in": ["rules"]}', True), ('{"let_in": ["mine"]}', False), ('{"let_in": "rules"}', False), ("{}", False)):
            with self.subTest(let_in):
                self.assertEqual("RULE-his" in self.ask(self.rules("his", "project"), let_in=let_in)["event"]["system"][1]["text"], want)
        self.assertNotIn("RULE-his", self.ask(self.rules("his"), let_in="{")["event"]["system"][1]["text"])
        self.assertRegex(self.said, r"\[home-out\] ")


if __name__ == "__main__":
    unittest.main()
