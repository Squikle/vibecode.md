"""Runs `git_guard.mjs` on many shell calls in one node process, for the tables beside this file."""
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

GUARD = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
ROLES = {  # as the kit's own table sets them (contracts, section 5)
    "coordinator": {"git_argv": ["discard", "delete", "hooks", "push"], "main_commit": ["docs/"]},
    "builder": {"git_argv": ["discard", "hooks", "push"], "main_commit": [], "own_lane": True},
    "reviewer": {"git_argv": ["discard", "delete", "hooks", "history", "push"], "main_commit": []},
}
RUN = """import { readFileSync } from "node:fs"
const [guard, lane] = [await import(process.argv[2] + "/git_guard.mjs"), await import(process.argv[2] + "/lane.mjs")]
const { root, roles, kit, calls } = JSON.parse(readFileSync(0, "utf8"))
const table = guard.guarded(roles, kit), said = []
for (const { agent, batch, dir, command, workdir } of calls) said.push(await guard.judge(table, root, { agent, command, workdir,
  session: batch ? lane.sessionIds(root, agent, batch)[0] : "ses_other", dir: async () => dir ?? root }))
console.log(JSON.stringify(said))"""


def table(folder, roles=None) -> Path:
    file = Path(folder) / "roles.json"
    full = {n: {"agent": {"delete_guard": True, "main_merge_ff_only": True, **a}} for n, a in (roles or ROLES).items()}
    file.write_text(json.dumps({"roles": full}), encoding="utf-8")
    return file


def judge(root, roles, calls, kit="", env=None) -> list[str]:
    """`calls`: dicts of agent, command, and as needed batch (its session is that batch's), dir, workdir. `env`: laid
    over this process's own."""
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "run.mjs").write_text(RUN, encoding="utf-8")
        done = subprocess.run([NODE, str(Path(tmp) / "run.mjs"), GUARD.as_uri()], capture_output=True, text=True,
                              encoding="utf-8", timeout=120, env={**os.environ, **(env or {})}, input=json.dumps(
                                  {"root": str(root), "roles": str(roles), "kit": str(kit), "calls": calls}))
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)
