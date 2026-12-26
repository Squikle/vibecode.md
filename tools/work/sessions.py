"""`flow.py sessions`: the coordinator's subagent sessions sorted RUNNING / WAITING / KEEP / WARM / DONE; `--clean`
archives the DONE, so the session list holds the live and the warm only.

python3 -I -X utf8 tools/work/flow.py sessions [--parent <id>] [--clean] [--all]
    one line per child of the coordinator (`.work/watch/coordinator-id`, or `--parent`; neither: `no coordinator id`,
    exit 1) from `opencode api session.list` (its newest LIMIT, archived ones left out), SHOWN per state unless --all
    (every KEEP always). Dry by default; --clean archives each DONE (`PATCH /api/session/<id>` `{"archived": true}`:
    reversible, never a delete), each read again right before, logged in `<main tree>/.work/flow/sessions-archived.log`.
python3 -I -X utf8 tools/work/flow.py sessions --restore <id>
    `{"archived": false}`: the session back in the list.
Exit 0; 1 the list or an archive failed; 2 usage.

A session's state is the first that holds:
  RUNNING  busy after its last idle (`time.busy` > `time.idle`)
  WAITING  a background shell or subagent of it runs (OpenCode's `job` table): idle is not dead
  WAITING  a gate it started runs (the session of a live `<work>/ci/<run>/gate.pid`), not another of its branch
  KEEP     its id in `.work/watch/keep.json` ({"<id>": "<who>, <why>"} or a list of ids), and nothing else
  DONE     superseded: a newer session (`time.created`) of its batch exists, and it is quiet over IDLE_MIN
  DONE     quiet over IDLE_MIN and its batch's branch merged into main (`flow.merged`)
  DONE     quiet (since its last turn: `last_turn`) over QUIET_MIN, whether or not its title names a batch
  WARM     the rest: quiet under QUIET_MIN
A title names its batch by `TITLE` (`Lane: <b>`, `Review [<n>] <b>`, `Delta review <b>`, `Resume[:] <b>`, `Merge
<b>`). When the `job` table can't be read, the dry run says so and --clean refuses. An archived child that takes a
follow-up prompt: OpenCode's to unarchive, not this tool's.
"""
from __future__ import annotations

import functools
import json
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # `-I` leaves it off
import flow  # noqa: E402
import pi_sessions  # noqa: E402

STATES = ("RUNNING", "WAITING", "KEEP", "WARM", "DONE")
IDLE_MIN = 30        # a superseded or merged batch's session quiet this long is done
QUIET_MIN = 60       # any session quiet this long, with no job and no gate of its own, is done (archive undoes)
LIMIT = 200          # sessions asked of `session.list`
SHOWN = 10           # lines per state without --all
LIST_S, PATCH_S = 60, 30
TITLE = re.compile(r"^\s*(?:lane|review|delta review|resume|merge):?\s+(?:\d+\s+(?=[a-z]))?([\w.-]+)", re.I)
JOB = {"shell": "a background shell runs", "subagent": "a child runs"}


class Real:
    """The outside world; the test passes a fake with the same methods. `repo`: any worktree of the project."""

    def __init__(self, repo: Path | None = None):
        self.repo = repo or Path.cwd()

    def beat(self):
        return flow.load("coord_beat", HERE / "coord-beat.py")

    def coordinator(self) -> str | None:
        return self.beat().coordinator_id(flow.main_work(self.repo))

    def sessions(self, parent: str) -> list[dict] | None:
        code, out = self._api("session.list", "--param", f"limit={LIMIT}", "--param", f"parentID={parent}",
                              "--param", "archived=false", timeout=LIST_S)
        try:
            data = json.loads(out)["data"] if code == 0 else None
        except (ValueError, KeyError, TypeError):
            data = None
        return data if isinstance(data, list) else None

    def patch(self, sid: str, on: bool) -> tuple[bool, str]:
        """(done, why not): PATCH answers 204 with no body, so `get` checks it after."""
        code, out = self._api("PATCH", f"/api/session/{sid}", "-d", json.dumps({"archived": on}), timeout=PATCH_S)
        return (False, out.strip()[:200]) if code else (True, "")

    def get(self, sid: str) -> dict | str:
        """The session as `session.get` has it now, or why not (`session_of`)."""
        code, out = self._api("session.get", "--param", f"sessionID={sid}", timeout=PATCH_S)
        return session_of(out) if code == 0 else out.strip()[:120]

    def jobs(self) -> dict[str, str] | None:
        """{session id: what runs} of OpenCode's running background jobs (a shell, a subagent call); None when its
        database can't say (the `job` table: `session_id` owns it, `child_session_id` is a subagent's)."""
        db = self.beat().opencode_db()
        if not db.is_file():
            return None
        try:
            con = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=2)
            try:
                rows = con.execute("select session_id, kind, title from job where status = 'running'").fetchall()
            finally:
                con.close()
        except sqlite3.Error:
            return None
        return {sid: f"{JOB.get(kind, kind)}: {(title or '')[:50]}" for sid, kind, title in rows}

    def merged(self, batch: str) -> bool:
        head = flow.git(self.repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{batch}")
        return bool(head) and flow.merged(self.repo, batch, head)

    def gates(self) -> set[str]:
        """The sessions a live gate names in its `gate.pid` (`session ses_...`); a dead gate's (`coord-beat.gone`)
        names no one."""
        out, beat = set(), self.beat()
        for pid in (flow.main_work(self.repo) / "ci").glob("*/gate.pid"):
            try:
                if not beat.gone(pid.parent):
                    out |= set(re.findall(r"ses_\w+", pid.read_text(encoding="utf-8", errors="replace")))
            except OSError:
                pass
        return out

    @staticmethod
    def _api(*args: str, timeout: int) -> tuple[int, str]:
        from oc_cli import api, opencode  # the binary, not npm's shim: a JSON body keeps its quotes
        exe = opencode()
        if not exe:
            return 1, "no `opencode` on PATH"
        cmd, env = api(exe)  # a slow server is left alone
        try:
            r = subprocess.run([*cmd, *args], capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=timeout, env=env)
            return r.returncode, r.stdout + r.stderr
        except (OSError, subprocess.SubprocessError) as e:
            return 1, str(e)


def session_of(out: str) -> dict | str:
    """The session in one `session.get` reply, or the reply cut short when it holds none. OpenCode 2.4 wraps it in
    `data` (as `session.list` does); an older server's bare reply is read at the top."""
    try:
        got = json.loads(out)
    except ValueError:
        got = None
    got = got.get("data", got) if isinstance(got, dict) else None
    return got if isinstance(got, dict) and isinstance(got.get("time"), dict) else out.strip()[:120]


def busy(t: dict) -> bool:
    """Busy after its last idle; `t` is a session's `time`."""
    return bool(t.get("busy")) and (not t.get("idle") or t["busy"] > t["idle"])


def last_turn(t: dict) -> float | None:
    """When its last turn ended (`time.idle`), else `time.updated`: archiving or restoring sets `updated` to now, so a
    restored session quiet for days would read as quiet 0 min."""
    return t.get("idle") or t.get("updated")


def archived(real, sid: str, on: bool) -> tuple[bool, str]:
    """(as asked, why not): a fresh `session.get` says whether `time.archived` is set as `on` asks."""
    s = real.get(sid)
    if isinstance(s, str):
        return False, f"not checked: {s}"
    now = bool(s["time"].get("archived"))
    return now == on, "" if now == on else f"still {'not ' if on else ''}archived"


def batch_of(title: str | None) -> str | None:
    m = TITLE.match(title or "")
    return m[1] if m else None


def keep_ids(work: Path) -> dict[str, str]:
    """{id: why} of `.work/watch/keep.json`; none when it is missing or broken (then nothing is kept by it)."""
    try:
        got = json.loads((work / "watch" / "keep.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if isinstance(got, list):
        return {str(sid): "" for sid in got}
    return {str(k): str(v) for k, v in got.items()} if isinstance(got, dict) else {}


def state(s: dict, now_ms: float, keep: dict[str, str], merged, gates: set[str], jobs: dict[str, str],
          newest: dict[str, dict]) -> tuple[str, str]:
    """(state, why) of one `session.list` entry; `merged(batch)` asks git, `gates` is `Real.gates`, `jobs`
    `Real.jobs`, `newest` the newest session (`time.created`) of each batch."""
    t, sid = s.get("time") or {}, s["id"]
    if busy(t):
        return "RUNNING", "busy"
    if sid in jobs:
        return "WAITING", jobs[sid]
    if sid in gates:
        return "WAITING", "its own gate runs"
    if sid in keep:
        return "KEEP", f"keep.json: {keep[sid] or 'no who or why given'}"
    quiet = (now_ms - (last_turn(t) or now_ms)) / 1000
    why = flow.ago(0, quiet)
    batch, late = batch_of(s.get("title")), quiet > IDLE_MIN * 60
    if late and batch in newest and (new := newest[batch])["id"] != sid:
        return "DONE", f"superseded by {new['id']} {new.get('title')}, quiet {why}"
    if late and batch and merged(batch):
        return "DONE", f"merged, quiet {why}"
    if quiet > QUIET_MIN * 60:
        return "DONE", f"quiet {why}, over {QUIET_MIN} min"
    return "WARM", f"quiet {why}"


def table(data: list[dict], now_ms: float, keep: dict[str, str], merged, gates: set[str],
          jobs: dict[str, str]) -> list[tuple[str, str, dict]]:
    """(state, why, session) of each not archived session, by `STATES`, newest first within one."""
    live = [s for s in data if not (s.get("time") or {}).get("archived")]
    born = lambda s: (s.get("time") or {}).get("created") or 0
    newest = {}
    for s in sorted(live, key=born):  # a later one of the same batch wins
        if b := batch_of(s.get("title")):
            newest[b] = s
    newest = {b: s for b, s in newest.items()  # a tie for the newest supersedes none
              if sum(born(x) == born(s) and batch_of(x.get("title")) == b for x in live) == 1}
    rows = [(*state(s, now_ms, keep, merged, gates, jobs, newest), s) for s in live]
    return sorted(rows, key=lambda r: (STATES.index(r[0]), -(last_turn(r[2].get("time") or {}) or 0)))


def lines(parent: str, rows: list[tuple[str, str, dict]], every: bool) -> list[str]:
    count = {st: sum(1 for r in rows if r[0] == st) for st in STATES}
    out = [f"sessions of {parent}: " + ", ".join(f"{st} {n}" for st, n in count.items())]
    for st in STATES:
        mine, whole = [r for r in rows if r[0] == st], every or st == "KEEP"  # each KEEP shows who named it
        out += [f"{st:<7} {s['id']} {(s.get('title') or '')[:60]} ({why})" for _, why, s in
                (mine if whole else mine[:SHOWN])]
        out += [f"  +{len(mine) - SHOWN} more {st} (--all)"] if not whole and len(mine) > SHOWN else []
    return out


def clean(real, done: list[dict], work: Path, now_ms: float) -> tuple[int, list[str]]:
    """Archive each of `done`: read it again right before (the list is seconds old by then: one prompted since is
    skipped busy, one a second clean archived meanwhile is skipped), PATCH, log the archive at once, then check it,
    so a wrong check never hides a done archive."""
    log = work / "flow" / "sessions-archived.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(now_ms / 1000))
    out = []
    with log.open("a", encoding="utf-8") as f:
        for s in done:
            sid, title, now = s["id"], s.get("title") or "", real.get(s["id"])
            if isinstance(now, str):
                out.append(f"FAILED {sid}: not read before the archive: {now}")
                continue
            if now["time"].get("archived") or busy(now["time"]):
                out.append(f"SKIPPED {'archived' if now['time'].get('archived') else 'busy'} {sid}")
                continue
            ok, why = real.patch(sid, True)
            if ok:
                f.write(f"{stamp} {sid} {title}\n")
                f.flush()
                ok, why = archived(real, sid, True)
                why = f"archived and logged, {why}"
            out.append(f"archived {sid} {title}" if ok else f"FAILED {sid}: {why}")
    head = [f"clean: archived {sum(x.startswith('archived ') for x in out)} of {len(done)}; log {log}; undo one: "
            "python3 -I -X utf8 tools/work/flow.py sessions --restore <id>"]
    return (1 if any(x.startswith("FAILED") for x in out) else 0), head + out


def options(argv: list[str]) -> tuple[dict, set[str]] | None:
    """({--parent, --restore: value}, flags), or None on a usage error."""
    args, opts = list(argv), {}
    for name in ("--parent", "--restore"):
        if name in args:
            k = args.index(name)
            if k + 1 >= len(args) or args[k + 1].startswith("--"):
                return None
            opts[name] = args.pop(k + 1)
            args.pop(k)
    flags = set(args)
    lone = "--restore" not in opts or not (flags or len(opts) > 1)
    return (opts, flags) if flags <= {"--clean", "--all"} and len(args) == len(flags) and lone else None


def pi_list(work: Path, parent: str) -> list[dict]:
    """pi's children of `parent` from `<work>/pi-children/*.json`, in OpenCode's `session.list` shape."""
    out = []
    for r in pi_sessions.records(work):
        if r.get("parent") != parent:
            continue
        upd = int(r.get("updated") or 0)
        born = int(r.get("started") or upd)
        out.append({"id": str(r["id"]), "parentID": parent, "title": str(r.get("title") or r.get("role") or ""),
                    "time": {"created": born, "updated": upd, "busy": upd if r.get("busy") else born,
                             "idle": None if r.get("busy") else upd}})
    return out


def is_pi_seat(work: Path, parent: str | None = None) -> bool:
    """True when `work` is a live pi seat (or `parent` owns pi children in `<work>/pi-children`)."""
    seat = pi_sessions.seat(work)
    if seat and (not parent or parent == seat):
        return True
    return bool(parent and any(r.get("parent") == parent for r in pi_sessions.records(work)))


def main(argv: list[str], real=None, work: Path | None = None, now_ms: float | None = None) -> int:
    real, got = real or Real(), options(argv)
    if got is None:
        return usage()
    opts, flags = got
    work = work or flow.main_work(real.repo)
    if "--restore" in opts:
        if is_pi_seat(work) or pi_sessions.record(work, opts["--restore"]):
            print("sessions: pi: not tracked (pi has no session archive API)", file=sys.stderr)
            return 1
        ok, why = real.patch(opts["--restore"], False)
        ok, why = archived(real, opts["--restore"], False) if ok else (ok, why)
        print(f"restored {opts['--restore']}" if ok else f"FAILED {opts['--restore']}: {why}")
        return 0 if ok else 1
    parent = opts.get("--parent") or pi_sessions.seat(work) or real.coordinator()
    if not parent:
        print("sessions: no coordinator id (`.work/watch/coordinator-id`); name one: --parent <id>", file=sys.stderr)
        return 1
    if is_pi_seat(work, parent):
        if "--clean" in flags:
            print("sessions: pi: not tracked (pi has no session archive API)", file=sys.stderr)
            return 1
        rows = table(pi_list(work, parent), now_ms or time.time() * 1000, keep_ids(work),
                     functools.cache(real.merged), real.gates(), {})
        out = lines(parent, rows, "--all" in flags)
        out.append("pi: not tracked (background shells and --clean/--restore archiving are OpenCode-only)")
        print("\n".join(out))
        return 0
    data = real.sessions(parent)
    if data is None:
        print(f"sessions: `opencode api session.list` gave no list for parent {parent}", file=sys.stderr)
        return 1
    jobs = real.jobs()
    blind = [] if jobs is not None else ["no jobs: OpenCode's `job` table can't be read, so a live background shell "
                                         "or child is not seen; --clean refuses"]
    rows = table(data, now_ms or time.time() * 1000, keep_ids(work), functools.cache(real.merged), real.gates(),
                 jobs or {})  # the cache: a batch's Lane, Review and Resume ask git once
    out = lines(parent, rows, "--all" in flags) + blind
    out[0] += f"{' (the newest ' + str(LIMIT) + ' only)' if len(data) >= LIMIT else ''}"
    if "--clean" not in flags or blind:
        print("\n".join(out + ["dry run: --clean archives the DONE (reversible: --restore <id>)"]))
        return 1 if blind and "--clean" in flags else 0
    code, said = clean(real, [s for st, _, s in rows if st == "DONE"], work, now_ms or time.time() * 1000)
    print("\n".join(out + said))
    return code


def usage() -> int:
    print(__doc__.split("\n\n")[1], file=sys.stderr)
    return 2
