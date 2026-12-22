"""`.opencode/plugins/nested-rules.js` through node, on a repository with a second worktree: a session started in the
main tree that reads, lists or globs a file in the other worktree gets each AGENTS.md between that file and the
worktree's top, nearest first, once per session, an unreadable one left out; a session started in the lane gets the
main tree's the same way; a path below the session's start folder, in another repository or in none, a failed call
or another tool gets none. The core `tools/work/nested_rules.mjs`, imported alone as pi's shim does, returns the same
files for the same calls. `python3 -I -X utf8 -m unittest discover -s tools/work/tests -p test_nested_rules.py`."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

WORK = Path(__file__).resolve().parents[1]
PLUGIN = WORK.parents[1] / ".opencode" / "plugins" / "nested-rules.js"
if not PLUGIN.is_file():  # the kit keeps it un-dotted
    PLUGIN = WORK.parents[1] / "dot-opencode" / "plugins" / "nested-rules.js"
CORE = WORK / "nested_rules.mjs"
NODE = shutil.which("node")
HARNESS = """import { readFileSync } from "node:fs"
const m = await import(process.argv[2]); let tool; const puts = []
await m.default.setup({location: {directory: process.argv[3]}, tool: {hook: async (_n, f) => { tool = f }},
  session: {get: async ({sessionID}) => { if (sessionID !== "s4") throw new Error("no such session")
                                          return {data: {location: {directory: process.argv[4]}}} },
            instructions: {entry: {put: async (x) => { puts.push(x) }}}}})
for (const [sid, name, status, path] of JSON.parse(readFileSync(0, "utf8"))) {
  const n = puts.length
  await tool({tool: name, status, sessionID: sid, input: name === "read" ? {filePath: path} : {path}})
  console.log(JSON.stringify(puts.slice(n).map((p) => [p.key, p.value.split("\\n")[2]]))) }"""
CORE_RUN = """import { readFileSync } from "node:fs"
const m = await import(process.argv[2]); const seen = {}
for (const [sid, name, status, path] of JSON.parse(readFileSync(0, "utf8"))) {
  if (status !== "completed" || !["read", "list", "glob"].includes(name)) { console.log("[]"); continue }
  const done = (seen[sid] ??= new Set()), got = m.rulesFor(path, sid === "s4" ? process.argv[4] : process.argv[3], done)
  for (const [file] of got) done.add(m.norm(file))
  console.log(JSON.stringify(got.map(([file, text]) => [m.keyOf(file), text.split("\\n")[1]]))) }"""
FILES = {  # the folders' own rules: the token each one's text holds
    "main/tools/AGENTS.md": "MAIN-TOOLS", "lane/AGENTS.md": "LANE-ROOT", "lane/tools/AGENTS.md": "LANE-TOOLS",
    "lane/tools/work/AGENTS.md": "LANE-WORK", "other/tools/AGENTS.md": "OTHER-TOOLS", "loose/AGENTS.md": "LOOSE",
    "lane/docs/AGENTS.md": "LANE-DOCS",
}
UNREADABLE = "lane/docs/sub/AGENTS.md"  # a folder by that name: left out, its parent's file still comes
CASES = [  # (session, tool, status, path under the temp folder, the tokens it brings, nearest first)
    ("s1", "read", "completed", "lane/tools/work/x.py", ["LANE-WORK", "LANE-TOOLS"]),
    ("s1", "read", "completed", "lane/tools/work/x.py", []),  # once per session
    ("s1", "list", "completed", "lane/tools", []),
    ("s2", "glob", "completed", "lane/tools", ["LANE-TOOLS"]),
    ("s2", "read", "completed", "main/tools/x.py", []),  # below the start folder: OpenCode's own
    ("s3", "read", "completed", "other/tools/x.py", []),  # another repository
    ("s3", "read", "completed", "loose/x.py", []),  # in no repository
    ("s3", "read", "error", "lane/tools/x.py", []),
    ("s3", "edit", "completed", "lane/tools/x.py", []),
    ("s3", "read", "completed", "lane/x.py", []),  # the worktree's top file: the session has its root rules
    ("s3", "read", "completed", "lane/docs/sub/x.md", ["LANE-DOCS"]),
    ("s4", "read", "completed", "lane/tools/x.py", []),  # started in the lane (its own folder): OpenCode's own
    ("s4", "read", "completed", "main/tools/x.py", ["MAIN-TOOLS"]),
]


def unlink(link):
    """A folder link: a symlink goes with `unlink`, a junction or a folder symlink elsewhere with `rmdir`."""
    try:
        os.unlink(link)
    except OSError:
        os.rmdir(link)


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True, capture_output=True)


@unittest.skipIf(NODE is None, "no node")
class NestedRules(unittest.TestCase):
    def test_another_worktrees_folder_rules_reach_the_session_once(self):
        real = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, real, True)
        tmp = real.with_name(real.name + "-via")  # a linked folder, as macOS's /var is /private/var: git
        try:                                       # writes the real path, a session may name the linked one
            tmp.symlink_to(real, target_is_directory=True)
        except OSError:  # no right to make a symlink: a junction
            import _winapi
            _winapi.CreateJunction(str(real), str(tmp))
        self.addCleanup(unlink, tmp)
        for repo in ("main", "other"):
            (tmp / repo).mkdir()
            git(tmp / repo, "init", "-q", "-b", "main")
            git(tmp / repo, "commit", "-q", "--allow-empty", "-m", "start")
        git(tmp / "main", "worktree", "add", "-q", "-b", "lane", str(tmp / "lane"))
        for rel, token in FILES.items():
            (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
            (tmp / rel).write_text(f"# Rules\n{token}: rules\n", encoding="utf-8")
        (tmp / UNREADABLE).mkdir(parents=True)
        (tmp / "h.mjs").write_text(HARNESS, encoding="utf-8")
        (tmp / "c.mjs").write_text(CORE_RUN, encoding="utf-8")
        events = [[s, t, st, str(tmp / p)] for s, t, st, p, _ in CASES]
        for via, script, module in (("plugin", "h.mjs", PLUGIN), ("core", "c.mjs", CORE)):
            run = subprocess.run([NODE, str(tmp / script), module.as_uri(), str(tmp / "main"), str(tmp / "lane")],
                                 input=json.dumps(events), capture_output=True, text=True, timeout=60)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn("[nested-rules]", run.stderr)  # the unreadable file, said
            lines = run.stdout.splitlines()
            self.assertEqual(len(lines), len(CASES), run.stdout + run.stderr)
            self.check(via, lines)

    def check(self, via, lines):
        for (sid, tool, status, path, want), line in zip(CASES, lines):
            with self.subTest(via=via, session=sid, tool=tool, status=status, path=path):
                got = json.loads(line)
                self.assertEqual([text.split(":")[0] for _, text in got], want)
                for key, _ in got:
                    self.assertRegex(key, re.compile(r"^[a-z0-9][a-z0-9._-]*$"))  # OpenCode 2.4.1 refuses another key


if __name__ == "__main__":
    unittest.main()
