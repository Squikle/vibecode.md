"""`flow.py restart-oc`: an OpenCode restart that no session has to babysit. The shell that asks is OpenCode's child
and dies with it, so a detached Python child (`detach`: out of OpenCode's process group and console) waits, then does
the restart; with `SCHEDULE` set, a one-time job of the system's scheduler does it instead.

python3 -I -X utf8 tools/work/flow.py restart-oc [--in <min>] [--dry]
    starts `--run --after <sec>` as a detached child, or, with `SCHEDULE` set, schedules `--run` in <min> minutes
    (default 2, 1..120); --dry prints that command only. Both print `will cut: <role> <session> <title>: <what it
    runs>` per busy session: the restart ends every turn.
python3 -I -X utf8 tools/work/restart_oc.py --run [--after <sec>]
    the job's body: waits <sec>; gate PIDs and busy sessions before; `opencode service restart`; `opencode service
    status` until up (STATUS_S); gate PIDs after, the lost named; each live lane (as `flow.py broadcast` picks them)
    its block with `NOTE`, plus `CUT` when its turn was cut; every other busy session `NOTE` and `CUT`; the
    coordinator a summary naming the cut (`.work/watch/coordinator-id`); `UNSCHEDULE` last when set, whatever failed.
    Log: `<main tree>/.work/flow/restart-oc.log`.
Exit 0; 1 a step failed (the log names it), or the child or job did not start; 2 usage.

A prompt goes through `opencode api POST /api/session/<id>/prompt` with `{"text"}` only: the reply runs on the
session's own agent and model.
"""
from __future__ import annotations

import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import csv
import datetime
import json
import re
import shlex
import sqlite3
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))  # `-I` leaves it off
import flow  # noqa: E402
import pi_sessions  # noqa: E402
import role_data  # noqa: E402

# Optional: a one-time job of the system's scheduler instead of the detached child (empty: the child). An argv;
# `{sec}`, `{min}`, `{at}` (ISO local time), `{hhmm}` (its HH:MM) and `{task}` are filled in; an item that is just
# `{run}` becomes the `--run` argv; `{line}` its command line as this OS parses one (`subprocess.list2cmdline` on
# Windows, `shlex.join` elsewhere); `{run}` inside an item, that line quoted as one word of this OS's shell. Examples:
# Windows ["schtasks", "/Create", "/F", "/SC", "ONCE", "/TN", "{task}", "/ST", "{hhmm}", "/TR", "{line}"] with
# UNSCHEDULE ["schtasks", "/Delete", "/F", "/TN", "{task}"]; Linux ["systemd-run", "--user", "--on-active={sec}",
# "--unit={task}", "{run}"] (it removes itself); macOS: the child (`at` needs `atrun`, which macOS ships turned off).
SCHEDULE: list[str] = []
UNSCHEDULE: list[str] = []  # run last by `--run`, same fields; empty: nothing to remove (the child, systemd-run)
TASK = "opencode-restart"
IN_MIN, MAX_MIN = 2, 120
STATUS_S, POLL_S = 120, 5   # the service is up within this, or nobody can be told
BUSY_H = 12                 # a busy mark older than this is a dead turn, not work being cut
WHAT = 100                  # characters of a running command shown
NOTE = ("OpenCode restarted at {at}; gate processes lost in it: {lost}. A background command of yours died with it: "
        "run again the one you still wait on (a `gate.py wait` included).")
CUT = "Your turn was cut while it ran {what}: run that command or subagent call again, then go on."
WIN = sys.platform == "win32"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # a console tool run from the windowless child opens none
PID = re.compile(r"^pid (\d+)\s*$", re.M)  # a gate slot's line (tools/ci/gate.py)


class Real:
    """The outside world; the test passes a fake with the same methods."""

    def call(self, argv: list[str]) -> tuple[int, str]:
        return self._run(argv, 60)

    def oc(self, *args: str) -> tuple[int, str]:
        from oc_cli import api, opencode  # the binary, not npm's shim
        exe = opencode()
        if not exe:
            return 1, "no `opencode` on PATH"
        cmd, env = api(exe) if args[0] == "api" else ([exe, args[0]], None)
        return self._run([*cmd, *args[1:]], 120, env)

    def gates(self) -> list[int] | None:
        """PIDs of the running gates; None when they can't be listed. `ps` shows each command line; `tasklist` shows
        none, so on Windows: the PIDs the gate's slots hold (`.work/ci/*/slot*`) that `tasklist` lists as running."""
        code, out = self._run(["tasklist", "/FO", "CSV", "/NH"] if WIN else ["ps", "-eo", "pid=,args="], 20)
        if code:
            return None
        if WIN:
            return slot_pids(flow.main_work(ROOT), tasklist_pids(out))
        rows = (line.strip().partition(" ") for line in out.splitlines())
        return sorted(int(pid) for pid, _, args in rows if pid.isdigit() and "gate.py" in args)

    def detach(self, argv: list[str]) -> tuple[int, str]:
        return detach(argv)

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
    def _run(argv: list[str], timeout: int, env: dict | None = None) -> tuple[int, str]:
        try:
            r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=timeout, creationflags=NO_WINDOW, env=env)
            return r.returncode, (r.stdout + r.stderr).strip()
        except (OSError, subprocess.SubprocessError) as e:
            return 1, str(e)


def busy_sessions(db: Path, now_ms: float) -> list[tuple[str, str, str, str]] | None:
    """(id, role, title, what it runs) of each session the restart cuts: busy after its last idle (coord-beat's
    `children` rule), touched within BUSY_H. Left out: a child whose parent runs a subagent call (the parent's rerun
    repeats it) and the asker's own `restart-oc` call. None when the database can't say."""
    if not role_data.have_db(db):
        return None
    try:
        con = role_data.connect(db, timeout=2)
        try:
            rows = con.execute("select id, parent_id, agent, title from session_v2 where time_busy is not null and "
                               "(time_idle is null or time_busy > time_idle) and time_archived is null and "
                               "time_updated > ? order by time_updated desc", (now_ms - BUSY_H * 3600_000,)).fetchall()
            tools = {sid: con.execute("select data from session_part where session_id = ? and type = 'tool' order by "
                                      "time_updated desc limit 1", (sid,)).fetchone() for sid, *_ in rows}
        finally:
            con.close()
    except (sqlite3.Error, SystemExit):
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


def python(win: bool = WIN) -> str:
    """The Python the job runs on: on Windows `pythonw.exe` beside this one when there is one (no console window)."""
    w = Path(sys.executable).with_name("pythonw.exe")
    return str(w) if win and w.is_file() else sys.executable


def line(argv: list[str], win: bool = WIN) -> str:
    """`argv` as one command line, as this OS parses one."""
    return subprocess.list2cmdline(argv) if win else shlex.join(argv)


def job(template: list[str], at: datetime.datetime, minutes: int, win: bool = WIN) -> list[str]:
    """`template` filled: `{run}` alone is the `--run` argv; `{line}` its command line; `{run}` inside an item, that
    line as one word of the OS's shell."""
    run = [python(win), "-I", "-X", "utf8", str(HERE / "restart_oc.py"), "--run"]
    one = line(run, win)
    fields = {"sec": str(minutes * 60), "min": str(minutes), "at": f"{at:%Y-%m-%dT%H:%M:%S}", "hhmm": f"{at:%H:%M}",
              "task": TASK, "line": one, "run": line([one], win) if win else shlex.quote(one)}
    return [x for item in template for x in (run if item == "{run}" else [item.format(**fields)])]


def detach(argv: list[str], win: bool = WIN, popen=subprocess.Popen) -> tuple[int, str]:
    """Starts `argv` out of this process tree, its streams closed: (0, its pid) or (1, why). Windows: no console, its
    own process group, out of OpenCode's job object when that job allows it (else in it, with a warning); elsewhere
    its own session."""
    kw = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "cwd": str(ROOT),
          "close_fds": True}
    if win:
        flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        tries = [{"creationflags": flags | 0x01000000}, {"creationflags": flags}]  # + CREATE_BREAKAWAY_FROM_JOB
    else:
        tries = [{"start_new_session": True}]
    why = ""
    for extra in tries:
        try:
            pid = popen(argv, **kw, **extra).pid
        except OSError as e:
            why = str(e)
            continue
        if why:  # a job that kills its processes on close ends the child with the asker
            print(f"restart-oc: OpenCode's job refused the breakaway ({why[:120]}); the child stays in it: if OpenCode "
                  "is not restarted, set SCHEDULE in tools/work/restart_oc.py", file=sys.stderr)
        return 0, str(pid)
    return 1, why


def tasklist_pids(out: str) -> set[int]:
    """The PIDs of `tasklist /FO CSV /NH`'s rows (`"<image>","<pid>",...`)."""
    return {int(r[1]) for r in csv.reader(out.splitlines()) if len(r) > 1 and r[1].isdigit()}


def slot_pids(work: Path, live: set[int]) -> list[int]:
    """The PIDs the gate's slots (`<work>/ci/<pool>/slot<k>`, a `pid <n>` line) hold that run (`live`)."""
    held = {int(m) for f in work.glob("ci/*/slot*") if f.is_file()
            for m in PID.findall(f.read_text(encoding="utf-8", errors="replace"))}
    return sorted(held & live)


def schedule(minutes: int, dry: bool, real, work: Path) -> int:
    at = datetime.datetime.fromtimestamp(real.now()) + datetime.timedelta(minutes=minutes)
    argv = job(SCHEDULE, at, minutes) if SCHEDULE else job(["{run}", "--after", str(minutes * 60)], at, minutes)
    cut = real.busy()
    print("\n".join(f"will cut: {role} {sid} {title}: {what}" for sid, role, title, what in cut or [])
          or f"will cut: {cut_lines(cut)} (the sessions busy now)")
    if dry:
        print(line(argv))
        return 0
    code, out = real.call(argv) if SCHEDULE else real.detach(argv)
    if code:
        print(f"restart-oc: {'the job was not scheduled' if SCHEDULE else 'the child did not start'}: {out[:300]}",
              file=sys.stderr)
        return 1
    print(f"restart-oc: {f'job {TASK}' if SCHEDULE else f'child pid {out}'} restarts OpenCode at {at:%H:%M:%S} (in "
          f"{minutes} min); then each live lane, each session busy then and the coordinator get a prompt. Log: "
          f"{work / 'flow' / 'restart-oc.log'}")
    return 0


def run(real, work: Path, after: int = 0) -> int:
    """The job's body, after `after` seconds; every step logged, `UNSCHEDULE` last whatever failed."""
    log_path = work / "flow" / "restart-oc.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    failed = []

    def log(line: str) -> None:
        with log_path.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.fromtimestamp(real.now()):%Y-%m-%d %H:%M:%S} {line}\n")

    try:
        if after:
            log(f"restart in {after} s")
            real.sleep(after)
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


def is_pi_seat(work: Path) -> bool:
    """True when this project's active seat is pi (`.work/seat.json` says `pi`, or a live pi inbox seat)."""
    try:
        if json.loads((work / "seat.json").read_text(encoding="utf-8")).get("seat") == "pi":
            return True
    except (OSError, ValueError, AttributeError):
        pass
    return bool(pi_sessions.seat(work))


def main(argv: list[str], real=None, work: Path | None = None) -> int:
    real = real or Real()
    work = work or flow.main_work(ROOT)
    args, dry = [a for a in argv if a != "--dry"], "--dry" in argv
    if args[:1] == ["--run"] and (len(args) == 1 or len(args) == 3 and args[1] == "--after" and args[2].isdigit()):
        if is_pi_seat(work):
            print("restart-oc: pi: not tracked (pi has no background server to restart)", file=sys.stderr)
            return 1
        return run(real, work, int(args[2]) if len(args) == 3 else 0)
    minutes = IN_MIN
    if args[:1] == ["--in"] and len(args) == 2 and args[1].isdigit():
        minutes = int(args[1])
    elif args:
        minutes = 0
    if not 1 <= minutes <= MAX_MIN:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    if is_pi_seat(work):
        print("restart-oc: pi: not tracked (pi has no background server to restart)", file=sys.stderr)
        return 1
    return schedule(minutes, dry, real, work)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
