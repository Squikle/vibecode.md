"""`.opencode/plugins/ctx-guard.js` through node, with a stand-in `roles.py ctx` that retires the sessions named
`ses_old*`: past the retire a spawn, a search or a web read is refused with the `ctx: RETIRE: ` line and the session's
next prompt carries it; a read, an edit or a shell still runs (the session finishes); the owner's quoted yes frees
the session; a crash lets everything through; a session under its retire is checked once per RECHECK_MS, a retired
one on each call (a `/compact` frees it at once). The `roles.py ctx` cases
live in test_role_ctx.py. `python3 -I -X utf8 -m unittest discover -s tools/work/tests -p test_ctx_guard.py`."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

WORK = Path(__file__).resolve().parents[1]
PLUGIN = WORK.parents[1] / ".opencode" / "plugins" / "ctx-guard.js"
if not PLUGIN.is_file():  # the kit keeps it un-dotted
    PLUGIN = WORK.parents[1] / "dot-opencode" / "plugins" / "ctx-guard.js"
NODE = shutil.which("node")
FAKE = """import pathlib, sys
sid = sys.argv[sys.argv.index("--session") + 1]
with open(pathlib.Path(__file__).with_name("calls.txt"), "a", encoding="utf-8") as f:
    f.write(sid + "\\n")
if sid == "ses_crash":
    raise SystemExit(3)
if sid.startswith("ses_old") and not pathlib.Path(__file__).with_name(f"compacted-{sid}").exists():
    print(f"ctx: RETIRE: architect session {sid} is at 150k context, past its 140k retire")
    sys.exit(1)
print(f"ctx: architect session {sid} at 90k")
"""
HARNESS = """import { readFileSync, writeFileSync } from "node:fs"
const m = await import(process.argv[2]); let tool, prompt
await m.default.setup({tool: {hook: async (_n, f) => { tool = f }}, session: {hook: async (_n, f) => { prompt = f }}})
for (const [kind, sid, what] of JSON.parse(readFileSync(0, "utf8"))) {
  if (kind === "tool") {
    try { await tool({tool: what, sessionID: sid, input: {}}); console.log("pass") }
    catch (e) { console.log("refuse " + e.message) }
  } else if (kind === "compact") { writeFileSync(new URL(`tools/work/compacted-${sid}`, process.argv[3]), ""); console.log("compacted")
  } else { const ev = {sessionID: sid, prompt: {text: what}}; await prompt(ev); console.log(JSON.stringify(ev.prompt.text)) } }"""
YES = 'next job\nOwner yes: "keep it, it holds the parity map"'
RETIRED = "ctx: RETIRE: architect session ses_old1 is at 150k context, past its 140k retire"
CASES = [  # (kind, session, the tool or the prompt's text, what the plugin does)
    ("tool", "ses_old1", "grep", f"refuse {RETIRED}"),
    ("tool", "ses_old1", "subagent", f"refuse {RETIRED}"),
    ("tool", "ses_old1", "read", "pass"), ("tool", "ses_old1", "edit", "pass"), ("tool", "ses_old1", "shell", "pass"),
    ("prompt", "ses_old1", "go on", json.dumps(f"go on\n\n{RETIRED}")),
    ("tool", "ses_new", "webfetch", "pass"), ("prompt", "ses_new", "go on", json.dumps("go on")),
    ("prompt", "ses_old2", YES, json.dumps(YES)), ("tool", "ses_old2", "glob", "pass"),
    ("tool", "ses_crash", "grep", "pass"),
    # a `/compact` brings the context under the retire: the next call is checked again, not a cached refusal
    ("tool", "ses_old3", "grep", f"refuse {RETIRED.replace('ses_old1', 'ses_old3')}"),
    ("compact", "ses_old3", "", "compacted"), ("tool", "ses_old3", "grep", "pass"), ("tool", "ses_old3", "glob", "pass"),
]


@unittest.skipIf(NODE is None, "no node")
class CtxGuard(unittest.TestCase):
    def test_a_retired_session_finishes_but_takes_no_new_work(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / ".opencode" / "plugins").mkdir(parents=True)
        (tmp / "tools" / "work").mkdir(parents=True)
        shutil.copyfile(PLUGIN, tmp / ".opencode" / "plugins" / "ctx-guard.js")
        (tmp / "tools" / "work" / "roles.py").write_text(FAKE, encoding="utf-8")
        (tmp / "h.mjs").write_text(HARNESS, encoding="utf-8")
        calls = [c[:3] for c in CASES]
        done = subprocess.run([NODE, str(tmp / "h.mjs"), (tmp / ".opencode" / "plugins" / "ctx-guard.js").as_uri(),
                               tmp.as_uri() + "/"], input=json.dumps(calls), capture_output=True, text=True, encoding="utf-8", timeout=60,
                              env={**os.environ, "CTX_GUARD_PYTHON": sys.executable})
        said = done.stdout.splitlines()
        self.assertEqual(len(said), len(CASES), done.stderr)
        for (kind, sid, what, want), got in zip(CASES, said):
            with self.subTest(kind=kind, session=sid, what=what):
                self.assertEqual(got, want)
        checked = (tmp / "tools" / "work" / "calls.txt").read_text(encoding="utf-8").split()
        self.assertEqual(checked, ["ses_old1"] * 3 + ["ses_new", "ses_crash", "ses_old3", "ses_old3"],
                         "a retired session on each call, one under its retire once; a freed one never")


if __name__ == "__main__":
    unittest.main()
