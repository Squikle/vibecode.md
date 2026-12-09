"""`flow.py restart-oc`: an OpenCode restart that no session has to babysit. The shell that asks is OpenCode's child
and dies with it, so a one-time job of the system's scheduler (`SCHEDULE`) does the restart.

python3 -I -X utf8 tools/work/flow.py restart-oc [--in <min>] [--dry]
    schedules `--run` in <min> minutes (default 2, 1..120) with `SCHEDULE`; --dry prints that command only. Both
    print `will cut: <role> <session> <title>: <what it runs>` per busy session: the restart ends every turn.
    `SCHEDULE` empty: exit 2 with the fix, nothing scheduled.
python3 -I -X utf8 tools/work/restart_oc.py --run
    the job's body: gate PIDs and busy sessions before; `opencode service restart`; `opencode service status` until
    up (STATUS_S); gate PIDs after, the lost named; each live lane (as `flow.py broadcast` picks them) its block with
    `NOTE`, plus `CUT` when its turn was cut; every other busy session `NOTE` and `CUT`; the coordinator a summary
    naming the cut (`.work/watch/coordinator-id`); `UNSCHEDULE` last, whatever failed. Log:
    `<main tree>/.work/flow/restart-oc.log`.
Exit 0; 1 a step failed (the log names it); 2 usage, or `SCHEDULE` not set.

A prompt goes through `opencode api POST /api/session/<id>/prompt` with `{"text"}` only: the reply runs on the
session's own agent and model.
"""
from __future__ import annotations

import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import datetime
import json
import shlex
import sqlite3
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent / "jobs")]  # `-I` leaves them off
import flow  # noqa: E402

# The one-time job, run outside OpenCode's process tree. An argv; `{sec}`, `{min}`, `{at}` (ISO local time) and
# `{task}` are filled in; an item that is just `{run}` becomes the `--run` argv; `{run}` inside an item, its line
# quoted as one shell word. Examples: ["systemd-run", "--user", "--on-active={sec}", "--unit={task}", "{run}"];
# ["sh", "-c", "echo {run} | at now + {min} minutes"].
SCHEDULE: list[str] = []
UNSCHEDULE: list[str] = []  # run last by `--run`, same fields; empty: the job removes itself (both examples do)
TASK = "opencode-restart"
IN_MIN, MAX_MIN = 2, 120
STATUS_S, POLL_S = 120, 5   # the service is up within this, or nobody can be told
BUSY_H = 12                 # a busy mark older than this is a dead turn, not work being cut
WHAT = 100                  # characters of a running command shown
NOTE = ("OpenCode restarted at {at}; gate processes lost in it: {lost}. A background command of yours died with it: "
        "run again the one you still wait on (a `gate.py wait` included).")
CUT = "Your turn was cut while it ran {what}: run that command or subagent call again, then go on."
UNSET = ("restart-oc: no scheduler set: set SCHEDULE in tools/work/restart_oc.py to a command that runs {run} once "
         "in {sec} seconds outside OpenCode (examples beside it); check: `flow.py restart-oc --dry` prints it")


class Real:
    """The outside world; the test passes a fake with the same methods."""

    def call(self, argv: list[str]) -> tuple[int, str]:
        return self._run(argv, 60)

    def oc(self, *args: str) -> tuple[int, str]:
        from jobs import opencode  # the binary, not npm's shim
        exe = opencode()
        return self._run([exe, *args], 120) if exe else (1, "no `opencode` on PATH")

    def gates(self) -> list[int] | None:
        """PIDs of the processes running `gate.py` (`ps`); None when they can't be listed."""
        code, out = self._run(["ps", "-eo", "pid=,args="], 20)
        if code:
            return None
        rows = (line.strip().partition(" ") for line in out.splitlines())
        return sorted(int(pid) for pid, _, args in rows if pid.isdigit() and "gate.py" in args)

    def busy(self) -> list[tuple[str, str, str, str]] | None:
        return busy_sessions(flow.load("coord_beat", HERE / "coord-beat.py").opencode_db(), time.time() * 1000)

    def lanes(self, msg: str) -> list[tuple[str, str]]:
        return lane_blocks(flow.broadcast(ROOT, flow.main_work(ROOT), msg))

    def send(self, sid: str, text: str) -> tuple[bool, str]:
        """One prompt into session `sid` through the background server."""
        code, out = self.oc("api", "POST", f"/api/session/{sid}/prompt", "-d", json.dumps({"text": text}))
        head = out[:200].lower()
        return code == 0 and "error" not in head and "401" not in head, out[:300]

    def coordinator(self) -> str | None:
        return flow.load("coord_beat", HERE / "coord-beat.py").coordinator_id(flow.main_work(ROOT))

    def sleep(self, s: float) -> None:
        time.sleep(s)

    def now(self) -> float:
        return time.time()

    @staticmethod
    def _run(argv: list[str], timeout: int) -> tuple[int, str]:
        try:
            r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=timeout)
            return r.returncode, (r.stdout + r.stderr).strip()
        except (OSError, subprocess.SubprocessError) as e:
            return 1, str(e)


def busy_sessions(db: Path, now_ms: float) -> list[tuple[str, str, str, str]] | None:
    """(id, role, title, what it runs) of each session the restart cuts: busy after its last idle (coord-beat's
    `children` rule), touched within BUSY_H. Left out: a child whose parent runs a subagent call (the parent's rerun
    repeats it) and the asker's own `restart-oc` call. None when the database can't say."""
    if not db.is_file():
        return None
    try:
        con = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=2)
        try:
            rows = con.execute("select id, parent_id, agent, title from session_v2 where time_busy is not null and "
                               "(time_idle is null or time_busy > time_idle) and time_archived is null and "
                               "time_updated > ? order by time_updated desc", (now_ms - BUSY_H * 3600_000,)).fetchall()
            tools = {sid: con.execute("select data from session_part where session_id = ? and type = 'tool' order by "
                                      "time_updated desc limit 1", (sid,)).fetchone() for sid, *_ in rows}
        finally:
            con.close()
    except sqlite3.Error:
        return None
    runs = {sid: running(got[0] if got else None) for sid, got in tools.items()}
    return [(sid, agent or "?", title or "", runs[sid][1]) for sid, parent, agent, title in rows
            if runs.get(parent, ("",))[0] not in ("subagent", "task") and "restart-oc" not in runs[sid][1]]


def running(data: str | None) -> tuple[str, str]:
    """(tool name, what it runs) of a session's last tool part; ("", "a model turn") when no tool is running."""
    try:
        part = json.loads(data) if data else {}
    except ValueError:
        part = {}
    state = part.get("state") or {}
    if state.get("status") != "running":
        return "", "a model turn (no tool running)"
    args = state.get("input") or {}
    arg = str(args.get("command") or args.get("description") or next(iter(args.values()), "")).strip()
    return part.get("name", ""), f"{part.get('name', 'a tool')} `{(arg.splitlines() or [''])[0][:WHAT]}`"


def cut_lines(cut: list[tuple[str, str, str, str]] | None) -> str:
    if cut is None:
        return "not known (the database can't say)"
    return "; ".join(f"{role} {sid} {title}: {what}" for sid, role, title, what in cut) or "none"


def lane_blocks(lines: list[str]) -> list[tuple[str, str]]:
    """(session id, prompt) per lane of `flow.broadcast`'s lines: a `--- <sid> <title>` line, then its block."""
    return [(head.split()[1], block) for head, block in zip(lines[1::2], lines[2::2]) if head.startswith("--- ")]


def job(template: list[str], at: datetime.datetime, minutes: int) -> list[str]:
    """`template` filled: `{run}` alone is the `--run` argv; inside an item, its line as one shell word."""
    run = [sys.executable, "-I", "-X", "utf8", str(HERE / "restart_oc.py"), "--run"]
    fields = {"sec": str(minutes * 60), "min": str(minutes), "at": f"{at:%Y-%m-%dT%H:%M:%S}", "task": TASK,
              "run": shlex.quote(shlex.join(run))}
    return [x for item in template for x in (run if item == "{run}" else [item.format(**fields)])]


def schedule(minutes: int, dry: bool, real, work: Path) -> int:
    if not SCHEDULE:
        print(UNSET, file=sys.stderr)
        return 2
    at = datetime.datetime.fromtimestamp(real.now()) + datetime.timedelta(minutes=minutes)
    argv = job(SCHEDULE, at, minutes)
    cut = real.busy()
    print("\n".join(f"will cut: {role} {sid} {title}: {what}" for sid, role, title, what in cut or [])
          or f"will cut: {cut_lines(cut)} (the sessions busy now)")
    if dry:
        print(shlex.join(argv))
        return 0
    code, out = real.call(argv)
    if code:
        print(f"restart-oc: the job was not scheduled: {out[:300]}", file=sys.stderr)
        return 1
    print(f"restart-oc: job {TASK} restarts OpenCode at {at:%H:%M:%S} (in {minutes} min); then each live lane, each "
          f"session busy then and the coordinator get a prompt. Log: {work / 'flow' / 'restart-oc.log'}")
    return 0


def run(real, work: Path) -> int:
    """The job's body; every step logged, `UNSCHEDULE` last whatever failed."""
    log_path = work / "flow" / "restart-oc.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    failed = []

    def log(line: str) -> None:
        with log_path.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.fromtimestamp(real.now()):%Y-%m-%d %H:%M:%S} {line}\n")

    try:
        before, cut = real.gates(), real.busy()
        log(f"before: gates {pids(before)}; busy (cut): {cut_lines(cut)}")
        at = f"{datetime.datetime.fromtimestamp(real.now()):%H:%M}"
        code, out = real.oc("service", "restart")
        if code:
            failed.append(f"`opencode service restart` exit {code}: {out[:200]}")
        up, start = False, real.now()
        while not up and real.now() - start <= STATUS_S:
            code, out = real.oc("service", "status")
            up = code == 0 and "http" in out
            if not up:
                real.sleep(POLL_S)
        log(f"service {'up' if up else 'NOT up'} after {real.now() - start:.0f} s")
        if not up:
            failed.append(f"the service is not up {STATUS_S} s on; nobody told")
        after = real.gates()
        lost = sorted(set(before or []) - set(after or [])) if before is not None and after is not None else None
        lost_text = "not known (processes not listed)" if lost is None else (pids(lost) if lost else "none")
        log(f"after: gates {pids(after)}; LOST: {lost_text}")
        coord = real.coordinator()
        told = tell(real, NOTE.format(at=at, lost=lost_text), cut or [], coord, failed) if up and not failed else []
        summary = (f"[restart-oc] OpenCode restarted at {at}; gates before {pids(before)}, after {pids(after)}; "
                   f"LOST: {lost_text}; cut: {cut_lines(cut)}; told {len(told)} session(s)"
                   f"{': ' + ', '.join(told) if told else ''}" + (f". FAILED: {'; '.join(failed)}" if failed else "")
                   + f". Log: {log_path}")
        mine = next((what for sid, _, _, what in cut or [] if sid == coord), None)
        summary += "\n" + CUT.format(what=mine) if mine else ""
        if up and coord:
            ok, out = real.send(coord, summary)
            if not ok:
                failed.append(f"the coordinator {coord} not told: {out[:120]}")
        log(summary + ("" if coord else " (no coordinator named)"))
    except Exception as e:  # noqa: BLE001  the job must still go
        failed.append(f"{type(e).__name__}: {e}")
    finally:
        if UNSCHEDULE:
            now = datetime.datetime.fromtimestamp(real.now())
            code, out = real.call(job(UNSCHEDULE, now, 0))
            log(f"job {TASK} removed" if code == 0 else f"job {TASK} NOT removed: {out[:200]}")
    if failed:
        log("FAILED: " + "; ".join(failed))
    return 1 if failed else 0


def tell(real, note: str, cut: list[tuple[str, str, str, str]], coord: str | None, failed: list[str]) -> list[str]:
    """Each live lane its broadcast block, each other busy session but the coordinator `note`, either with `CUT` when
    its turn was cut; the ids told (a failed send lands in `failed`)."""
    whats = {sid: what for sid, _, _, what in cut}
    lanes = real.lanes(note)
    sends = lanes + [(sid, note) for sid in whats if sid != coord and sid not in dict(lanes)]
    told, not_told = [], []
    for sid, text in sends:
        ok, _ = real.send(sid, text + ("\n" + CUT.format(what=whats[sid]) if sid in whats else ""))
        (told if ok else not_told).append(sid)
    if not_told:
        failed.append(f"not told: {', '.join(not_told)}")
    return told


def pids(xs: list[int] | None) -> str:
    return "not listed" if xs is None else ",".join(map(str, xs)) or "none"


def main(argv: list[str], real=None, work: Path | None = None) -> int:
    real = real or Real()
    args, dry = [a for a in argv if a != "--dry"], "--dry" in argv
    if args == ["--run"]:
        return run(real, work or flow.main_work(ROOT))
    minutes = IN_MIN
    if args[:1] == ["--in"] and len(args) == 2 and args[1].isdigit():
        minutes = int(args[1])
    elif args:
        minutes = 0
    if not 1 <= minutes <= MAX_MIN:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    return schedule(minutes, dry, real, work or flow.main_work(ROOT))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
