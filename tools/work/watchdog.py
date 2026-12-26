"""The coordinator's watchdog: no model, no MCP server. The `watchdog` job of `tools/jobs/jobs.json` runs it every
5 min (`jobs.py sync --apply` makes the automation; an automation's body is a shell command, never a model call).

python3 -I -X utf8 tools/work/watchdog.py [<coordinator session> [<other parent> ...]] [--dry]

It runs `coord-watch.py` once per parent (an adopted child keeps its first parent), keeps the first `WATCH[<key>]`
line of each key, and sends them to the first parent (none given: the coordinator `.work/watch/coordinator-id`
names) through `opencode api POST /api/session/<id>/prompt` (direct HTTP to the server answers 401; `opencode api`
carries the auth) only when a key is new, or every `REPEAT_S` while any stays.
First it cancels each gate queued in the gate line whose branch moved on or is gone (`gates`, gate-stale-head): one
`WATCH[gate-stale-<sha8>]` line a cancel; `--dry` cancels none.
State: `<main tree>/.work/watch/watchdog-state.json`. `--dry`: print the message, send and write nothing.
Exit 0; 2 usage, no coordinator, or a failed send (the old state kept, so the next run sends again).
"""
from __future__ import annotations

import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import importlib.util
import json
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPEAT_S = 2 * 3600        # an unchanged set of keys is said again after this
WATCH_S, SEND_S = 170, 60
PI_LIVE_S = 120  # a pi seat's inbox heartbeat (every 30 s) younger than this: the seat is live
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # no console flash every 5 min where consoles flash
ACT = ("Act on each (docs/workflow/coordinator.md): move a waiter, wake or restart the lane, kill an orphan you "
       "started; accept a known one with `coord-watch.py ack <key> <until>`; keep .work/watch/expect.json current.")


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def beat():
    """`coord-beat.py`: `main_work`, `coordinator_id`."""
    return load("coord_beat", HERE / "coord-beat.py")


def coordinator_id(work: Path) -> str | None:
    return beat().coordinator_id(work)


def run(cmd: list[str], timeout: int, env: dict | None = None) -> tuple[int, str]:
    """(exit, stdout + stderr); a hung or missing tool is a line of the text, never fatal."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                           creationflags=NOWIN, env=env)
        return r.returncode, r.stdout + r.stderr
    except (OSError, subprocess.SubprocessError) as e:
        return 1, f"WATCH[watchdog-error]: {Path(cmd[min(3, len(cmd) - 1)]).name}: {e}\n"


def collect(parents: list[str], work: Path) -> str:
    py = [sys.executable, "-I", "-X", "utf8"]
    return "".join(run(py + [str(HERE / "coord-watch.py"), "--work", str(work), "--parent", p], WATCH_S)[1] + "\n"
                   for p in parents)


def send(sid: str, text: str) -> tuple[bool, str]:
    """One prompt into session `sid` through the background server."""
    jobs = load("jobs", HERE.parent / "jobs" / "jobs.py")
    exe = jobs.opencode()  # the binary, not npm's shim: a JSON body keeps its quotes
    if not exe:
        return False, "no `opencode` on PATH"
    cmd, env = jobs.oc_cli.api(exe)
    code, out = run([*cmd, "POST", f"/api/session/{sid}/prompt", "-d", json.dumps({"text": text})], SEND_S, env)
    head = out[:200].lower()
    return code == 0 and "error" not in head and "401" not in head, out[:300]


def pi_inbox(work: Path, now: float) -> Path | None:
    """The inbox of a live pi coordinator seat: `.pi/extensions/inbox.ts` touches `<main tree>/.work/pi-inbox/.seat`
    every 30 s while its session is the coordinator's; older than PI_LIVE_S, or none: None (OpenCode's send)."""
    seat = work / "pi-inbox" / ".seat"
    try:
        return seat.parent if now - seat.stat().st_mtime < PI_LIVE_S else None
    except OSError:
        return None


def drop(inbox: Path, text: str, now: float) -> tuple[bool, str]:
    """The message as a file the pi seat's inbox.ts sends into its chat (a follow-up while it works)."""
    try:
        path = inbox / f"{int(now * 1000)}.md"
        path.write_text(text, encoding="utf-8")
        return True, str(path)
    except OSError as e:
        return False, str(e)


def pick(text: str) -> tuple[list[str], list[str]]:
    """(the first line of each key, the sorted keys) of the `WATCH[<key>]` lines."""
    lines: dict[str, str] = {}
    for line in text.splitlines():
        if line.startswith("WATCH[") and "]" in line:
            lines.setdefault(line[6:line.index("]")], line)
    return list(lines.values()), sorted(lines)


def due(state: dict, keys: list[str], now: float) -> bool:
    fresh = any(k not in state.get("keys", []) for k in keys)
    return bool(keys) and (fresh or now - state.get("last", 0) >= REPEAT_S)


def gates(dry: bool, slots=None, config: dict | None = None) -> str:
    """gate-stale-head: each gate waiting in the gate line whose branch moved on or is gone cancelled
    (`tools/ci/gate_slots.py` `stale_queued`, then `stop_stale`: the `stop` file `check_stop` reads); one `WATCH[gate-stale-<sha8>]` line a cancel. `dry`: none
    cancelled, the line says `would cancel`. `slots`, `config`: the tests' seams."""
    if slots is None:
        sys.path.insert(0, str(HERE.parent / "ci"))  # gate_slots imports gate_core and lock by name
        import gate_core
        import gate_slots as slots
        config = gate_core.load(None)
    lines = []
    for folder, sha, on, head in slots.stale_queued(config):
        why = f"{on} moved to {head[:8]}; gate the new head" if head else f"{on}: branch gone"
        if dry or slots.stop_stale(config, folder, head, on):
            lines.append(f"WATCH[gate-stale-{sha[:8]}]: {'would cancel' if dry else 'cancelled'}: {why}\n")
    return "".join(lines)


def main(argv: list[str], collect=collect, send=send, now: float | None = None, state: Path | None = None,
         work: Path | None = None, gates=gates) -> int:
    dry = "--dry" in argv
    if any(a.startswith("--") and a != "--dry" for a in argv):
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    work = work or beat().main_work()
    now = time.time() if now is None else now
    inbox = pi_inbox(work, now)
    parents = list(dict.fromkeys(a for a in argv if not a.startswith("--"))) or [p for p in [coordinator_id(work)] if p] \
        or (["pi-seat"] if inbox else [])
    if not parents:
        print("watchdog: no coordinator given and none named in .work/watch/coordinator-id", file=sys.stderr)
        return 2
    state = state or work / "watch" / "watchdog-state.json"
    old = json.loads(state.read_text(encoding="utf-8")) if state.exists() else {"keys": [], "last": 0}
    try:
        cancelled = gates(dry)
    except (Exception, SystemExit) as e:  # noqa: BLE001 - a failed look cancels nothing and is said, never fatal
        cancelled = f"WATCH[gate-stale-error]: {type(e).__name__}: {e}\n"
    lines, keys = pick(cancelled + collect(parents, work))
    say = due(old, keys, now)
    new = {"keys": keys, "last": (now if say else old.get("last", 0)) if keys else 0}
    if say:
        msg = "[watch]\n" + "\n".join(lines) + "\n" + ACT
        if dry:
            print(msg)
        else:
            ok, out = drop(inbox, msg, now) if inbox else send(parents[0], msg)
            if not ok:
                print(f"watchdog: send to {parents[0]} failed: {out}", file=sys.stderr)
                return 2
    if not dry:
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text(json.dumps(new), encoding="utf-8")
    print(f"watchdog: {len(keys)} keys, sent={say and not dry}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
