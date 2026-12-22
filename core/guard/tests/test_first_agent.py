"""`first-agent.js`: what stands in a project's settings, and the agent a new chat opens on. The coding tool here is a
stand-in whose settings name `mine`; that the real one takes the word was tried by hand on its screen."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from guard_run import GUARD, NODE, TABLE

# argv: the plugin, the checkout, the session's folder, how many looks find an empty list, what is written between two loads
RUN = """import { writeFileSync } from "node:fs"
const { plugin } = await import(process.argv[2])
const [root, directory, late, path, text] = process.argv.slice(3), said = []
let first = "mine", looks = 0, set, done
const went = new Promise((ok) => { done = ok })
const all = ["mine", "coordinator", "plan"], editor = { get: (id) => all.find((a) => a === id), default: (id) => { first = id } }
const load = () => { first = "mine"; set?.(editor); said.push(first) }
const stop = plugin({ root }).setup({ location: { directory }, agent: {
  list: async () => { if (looks++ < late) { if (looks === 1) throw new Error("not yet"); return { data: [] } } return { data: all.map((id) => ({ id })) } },
  transform: async (f) => { set = f; done() } } })
await went
load()
if (path) { writeFileSync(path, text); load() }
stop()
console.log(JSON.stringify([looks, ...said]))"""
# The first look finds an empty list, the second one what argv names: a look that fails there has no caller that would hear it.
FAILS = """const { plugin } = await import(process.argv[2])
let looks = 0
plugin({ root: process.argv[3] }).setup({ location: { directory: process.argv[3] }, agent: {
  list: async () => (looks++ ? (process.argv[4] === "no list" ? undefined : [{ id: "coordinator" }]) : []),
  transform: async () => { throw new Error("closed") } } })
process.on("exit", () => console.log(looks))"""
FIRST, MINE = "coordinator", "mine"
CASES = [  # name, {file: text}, the agent a new chat opens on
    ("no settings", {}, FIRST), ("others", {".kit/kit.json": '{"builders": 2}', "opencode.json": '{"share": "manual"}'}, FIRST),
    ("off", {".kit/kit.json": '{"default_agent": null}'}, MINE), ("another one", {".kit/kit.json": '{"default_agent": "plan"}'}, "plan"),
    ("one that is not there", {".kit/kit.json": '{"default_agent": "gone"}'}, MINE), ("torn", {".kit/kit.json": "{"}, MINE),
    *[(f"the project names one in {at}", {at: '{"default_agent": "x"}', ".kit/kit.json": '{"default_agent": "plan"}'}, MINE)
      for at in ("opencode.json", "opencode.jsonc", ".opencode/opencode.json", ".opencode/opencode.jsonc", "sub/opencode.json")],
    ("only in a comment", {"opencode.jsonc": '{ // "default_agent": "x"\n/* "default_agent": "x"\n */ "a": "b" }'}, FIRST),
    ("after an address", {"opencode.jsonc": '{"$schema": "https://x.example/z", "default_agent": "x"}'}, MINE),
    ("above the project", {"../opencode.json": '{"default_agent": "x"}'}, FIRST),
]


class FirstAgent(unittest.TestCase):
    def ask(self, files, late=0, then=()):
        with tempfile.TemporaryDirectory() as tmp:
            top = Path(tmp).resolve() / "project"
            (top / "sub/deep").mkdir(parents=True)
            for path, text in files.items():
                (top / path).parent.mkdir(exist_ok=True)
                (top / path).write_text(text, encoding="utf-8")
            (Path(tmp) / "run.mjs").write_text(RUN, encoding="utf-8")
            done = subprocess.run([NODE, str(Path(tmp) / "run.mjs"), (GUARD / "first-agent.js").as_uri(), str(top), str(top / "sub/deep"),
                                   str(late), *([str(top / then[0]), then[1]] if then else [])],
                                  capture_output=True, text=True, encoding="utf-8", timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)
            return json.loads(done.stdout)

    def test_table(self):
        for name, files, want in CASES:
            with self.subTest(name):
                self.assertEqual(self.ask(files), [1, want])

    def test_it_speaks_only_after_the_list_is_there(self):
        """The tool lays its settings over the agents after the plugins: who speaks before that is not heard."""
        self.assertEqual(self.ask({}, late=3), [4, FIRST])

    def test_a_setting_that_comes_later_holds_at_the_next_load(self):
        self.assertEqual(self.ask({}, then=("opencode.json", '{"default_agent": "x"}')), [1, FIRST, MINE])

    def test_a_later_look_that_fails_ends_with_one_line(self):
        for what, why in (("no transform", "closed"), ("no list", "undefined")):
            with self.subTest(what), tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / "run.mjs").write_text(FAILS, encoding="utf-8")
                done = subprocess.run([NODE, str(Path(tmp) / "run.mjs"), (GUARD / "first-agent.js").as_uri(), tmp, what],
                                      capture_output=True, text=True, encoding="utf-8", timeout=60)
                self.assertEqual((done.returncode, done.stdout.strip()), (0, "2"), done.stderr)
                self.assertRegex(done.stderr, rf"\A\[first-agent\] .*{why}.*\n\Z")

    def test_it_is_the_role_the_table_calls_the_default(self):
        roles = json.loads(TABLE.read_text(encoding="utf-8"))["roles"]
        self.assertEqual([name for name, role in roles.items() if role.get("default")], [FIRST])


if __name__ == "__main__":
    unittest.main()
