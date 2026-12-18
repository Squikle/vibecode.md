"""pi's `.pi/extensions/*.ts` through node (docs/workflow/pi.md): `nested-rules.ts` brings each AGENTS.md between a
read, listed or searched path and its top, nearest first, once per session, the top's own excluded, from the session's
folder or another worktree of its repository and from no other; a failed call or another tool gets none.
`core-keep.ts` gives a coordinator session (typed `/coordinator`, or kept so in its entries) the core, the checkpoint
whole (over its budget: a line, and the file on the re-read list) and the live state after a compaction; another
session nothing. Skipped where pi is not deployed or node is missing.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests -p test_pi_extensions.py`."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

WORK = Path(__file__).resolve().parents[1]
EXT = WORK.parents[1] / ".pi" / "extensions"
if not EXT.is_dir():  # the kit keeps it in its pi group, un-dotted
    EXT = WORK.parents[2] / "pi" / "dot-pi" / "extensions"
NODE = shutil.which("node")


def ts_node(node):
    """(this node runs a 1-line `.ts`, why not): pi loads its `.ts` extensions itself; a node without type stripping
    cannot run them here, so these tests skip with the node's version, never by OS name."""
    if not node:
        return False, "no node"
    with tempfile.TemporaryDirectory() as d:
        probe = Path(d, "probe.ts")
        probe.write_text("const n: number = 1; console.log(n)\n", encoding="utf-8")
        run = lambda *a: subprocess.run([node, *a], capture_output=True, text=True, encoding="utf-8", timeout=60)
        ok = run(str(probe)).stdout.strip() == "1"
        return ok, f"node {run('--version').stdout.strip()} cannot run .ts (pi loads its extensions itself)"


TS, TS_WHY = ts_node(NODE)
NESTED = """const m = await import(new URL("file:///" + process.argv[1].replace(/\\\\/g, "/")).href)
const handlers = {}; const pi = {on: (n, f) => { handlers[n] = f }}; m.default(pi)
const out = []
for (const [cwd, tool, isError, path] of JSON.parse(process.argv[2])) {
  if (cwd === "new") { await handlers.session_start({}, {}); continue }
  const r = await handlers.tool_result({toolName: tool, isError, input: {path}, content: [{type: "text", text: "x"}]}, {cwd})
  out.push(r ? r.content.slice(1).map((c) => c.text.split("\\n")[4]) : []) }
console.log(JSON.stringify(out))"""
KEEP = """const m = await import(new URL("file:///" + process.argv[1].replace(/\\\\/g, "/")).href)
const handlers = {}, sent = [], kept = []
const pi = {on: (n, f) => { handlers[n] = f }, sendMessage: (x, o) => sent.push([x, o]), appendEntry: (t, d) => kept.push(t)}
m.default(pi)
const ctx = (entries) => ({cwd: process.argv[2], sessionManager: {getEntries: () => entries, getSessionId: () => "s1"}})
const out = []
for (const [step, arg] of JSON.parse(process.argv[3])) {
  const n = sent.length
  if (step === "start") await handlers.session_start({}, ctx(arg))
  if (step === "input") await handlers.input({text: arg})
  if (step === "compact") await handlers.session_compact({}, ctx([]))
  out.push([sent.slice(n).map(([x, o]) => [x.customType, x.content, o.deliverAs]), kept.length]) }
console.log(JSON.stringify(out))"""


def node(script, *args):
    done = subprocess.run([NODE, "--input-type=module", "-e", script, *map(str, args)], capture_output=True, text=True,
                          encoding="utf-8", timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout.strip().splitlines()[-1])


def git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@unittest.skipUnless(EXT.is_dir() and NODE, "pi not deployed here, or no node")
@unittest.skipUnless(TS, TS_WHY)
class NestedRules(unittest.TestCase):
    def test_each_nested_rules_file_comes_once_from_its_top_down(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp).resolve()
            for rel in ("main/AGENTS.md", "main/tools/AGENTS.md", "main/tools/work/AGENTS.md", "main/docs/AGENTS.md",
                        "other/tools/AGENTS.md", "loose/tools/AGENTS.md"):
                (t / rel).parent.mkdir(parents=True, exist_ok=True)
                (t / rel).write_text(f"# rules\n\n{rel}\n", encoding="utf-8")
            (t / "main/tools/work/x.py").write_text("", encoding="utf-8")
            for repo in ("main", "other"):
                git("init", "-q", cwd=t / repo)
                git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "seed", "--allow-empty", cwd=t / repo)
            git("add", "-A", cwd=t / "main")
            git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "rules", cwd=t / "main")
            git("worktree", "add", "-q", str(t / "lane"), cwd=t / "main")
            main = str(t / "main")
            cases = [  # (session folder, tool, failed, path, the files it brings, nearest first)
                (main, "read", False, "tools/work/x.py", ["main/tools/work/AGENTS.md", "main/tools/AGENTS.md"]),
                (main, "read", False, "tools/work/x.py", []),  # once per session
                (main, "grep", False, "docs", ["main/docs/AGENTS.md"]),
                (main, "ls", True, str(t / "lane/tools"), []),  # a failed call
                (main, "edit", False, str(t / "lane/tools"), []),  # another tool
                (main, "find", False, str(t / "lane/tools"), ["main/tools/AGENTS.md"]),  # the lane's twin of it
                (main, "read", False, "AGENTS.md", []),  # the top's own: pi loaded it
                (main, "read", False, str(t / "other/tools/AGENTS.md"), []),  # another repository
                (main, "read", False, str(t / "loose/tools/AGENTS.md"), []),  # no repository
                ("new", "", False, "", None),
                (main, "ls", False, "tools", ["main/tools/AGENTS.md"]),  # a new session gets it again
            ]
            got = node(NESTED, EXT / "nested-rules.ts", json.dumps([c[:4] for c in cases]))
            want = [c[4] for c in cases if c[0] != "new"]
            self.assertEqual(got, want)


@unittest.skipUnless(EXT.is_dir() and NODE, "pi not deployed here, or no node")
@unittest.skipUnless(TS, TS_WHY)
class CoreKeep(unittest.TestCase):
    def test_a_coordinator_session_gets_its_core_back_after_a_compaction(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / "docs/workflow").mkdir(parents=True)
            (t / "docs/workflow/coordinator-core.md").write_text("CORE-RULES\n", encoding="utf-8")
            (t / ".work/watch").mkdir(parents=True)
            now = t / ".work/coordinator-now.md"
            now.write_text("CHECKPOINT-TEXT\n", encoding="utf-8")
            steps = [("compact", None), ("input", "/coordinatorx"), ("compact", None), ("input", "/coordinator go"),
                     ("compact", None), ("start", []), ("compact", None),
                     ("start", [{"type": "custom", "customType": "core-keep"}]), ("compact", None)]
            got = node(KEEP, EXT / "core-keep.ts", t, json.dumps(steps))
            self.assertEqual([len(s) for s, _ in got], [0, 0, 0, 0, 1, 0, 0, 0, 1])
            self.assertEqual([k for _, k in got], [0, 0, 0, 1, 1, 1, 1, 1, 1])
            (kind, text, how), = got[4][0]
            self.assertEqual((kind, how), ("core-keep", "steer"))
            for part in ("CORE-RULES", "CHECKPOINT-TEXT", "core-keep: checkpoint end", "## Live state"):
                self.assertIn(part, text)
            self.assertNotIn(str(now), text.rpartition("## First after this summary")[2])
            now.write_text("x" * 60000, encoding="utf-8")
            (_, text, _), = node(KEEP, EXT / "core-keep.ts", t, json.dumps([("input", "/coordinator"),
                                                                              ("compact", None)]))[1][0]
            self.assertIn("checkpoint not pushed", text)
            self.assertIn(str(now), text.rpartition("## First after this summary")[2])
            self.assertTrue((t / ".work/watch/core-keep.log").is_file())


if __name__ == "__main__":
    unittest.main()
