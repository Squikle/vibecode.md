"""Runs `git_guard.mjs` on many shell calls in one node process, for the tables beside this file."""
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

GUARD = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
TABLE = GUARD.parent / "roles" / "roles.json"
ROLES = {name: role["agent"] for name, role in json.loads(TABLE.read_text(encoding="utf-8"))["roles"].items()}
RUN = """import cp from "node:child_process"
import { readFileSync } from "node:fs"
import { syncBuiltinESMExports } from "node:module"
const real = cp.execFileSync, beside = cp.execFile
let bad = null
cp.execFileSync = (f, a, o) => {
  if (!bad || !a.join(" ").includes(bad.on) || bad.times-- <= 0) return real(f, a, o)
  if (bad.how === "nothing") return ""
  // a git that hangs, and says "not on main" 30 s too late; the clock runs 50 times as fast, for the guard's own limit too
  if (bad.how === "hang") return real(process.execPath, ["-e", "setTimeout(() => console.log('refs/heads/work'), 600)"], { ...o, timeout: o.timeout && o.timeout / 50 })
  throw Object.assign(new Error("planted"), typeof bad.how === "number" ? { status: bad.how, signal: null } : { status: null, code: bad.how, signal: "SIGTERM" })
}
cp.execFile = (f, a, o, done) => {  // the same failures for what a guard asks beside the thread, in the form of `execFile`
  if (!bad || !a.join(" ").includes(bad.on) || bad.times-- <= 0) return beside(f, a, o, done)
  if (bad.how === "nothing") return setImmediate(done, null, "")
  if (bad.how === "hang") return beside(process.execPath, ["-e", "setTimeout(() => console.log('refs/heads/work'), 600)"], { ...o, timeout: o.timeout && o.timeout / 50 }, done)
  return setImmediate(done, Object.assign(new Error("planted"), typeof bad.how === "number" ? { code: bad.how, signal: null } : { code: bad.how, signal: "SIGTERM" }), "")
}
syncBuiltinESMExports()
const [guard, lane] = [await import(process.argv[2] + "/git_guard.mjs"), await import(process.argv[2] + "/lane.mjs")]
const { root, roles, kit, calls } = JSON.parse(readFileSync(0, "utf8"))
const table = guard.guarded(roles, kit), said = []
for (const { agent, batch, dir, command, workdir, chat, fail } of calls) bad = fail ? { times: 99, ...fail } : null, said.push(await guard.judge(table, root, { agent, command, workdir,
  session: batch ? lane.sessionIds(root, agent, batch)[0] : "ses_other", dir: async () => dir ?? root, chat: async () => !!chat }))
console.log(JSON.stringify(said))"""


def table(folder, roles=None) -> Path:
    file = Path(folder) / "roles.json"
    full = {n: {"agent": {"delete_guard": True, "main_merge_ff_only": True, **a}} for n, a in (roles or ROLES).items()}
    file.write_text(json.dumps({"roles": full}), encoding="utf-8")
    return file


def judge(root, roles, calls, kit="", env=None) -> list[str]:
    """`calls`: dicts of agent, command, and as needed batch (its session is that batch's), dir, workdir,
    chat (it is the owner's own chat), fail ({on: words of a git call the guard makes, how: "nothing", "hang", an exit code or an
    error's code, times}: that call fails so). `env`: laid
    over this process's own. The limit is for a hang: 208 calls took 100 s, and over 120 s at low priority, on a full machine."""
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "run.mjs").write_text(RUN, encoding="utf-8")
        done = subprocess.run([NODE, str(Path(tmp) / "run.mjs"), GUARD.as_uri()], capture_output=True, text=True,
                              encoding="utf-8", timeout=600, env={**os.environ, **(env or {})}, input=json.dumps(
                                  {"root": str(root), "roles": str(roles), "kit": str(kit), "calls": calls}))
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)
