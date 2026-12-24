#!/usr/bin/env python3
"""The coordinator's replayable routines: a routine done by hand 3 times becomes a verb here, so it is typed once and
filled from git and `.work`, never from memory.

python3 -I -X utf8 tools/work/flow.py <verb> ...
  note <TYPE> "<text>"                 one log line in `.work/coordinator-log.md`, stamped by the clock:
                                       `YYYY-MM-DD hh:mm TYPE text` (TYPE a verb: SPAWN, VERDICT, MERGED...); any
                                       other argument is refused (exit 2) before anything is written, and so is
                                       LESSON: a lesson is filed by `lessons.py add`, where its act reads it
  status [id]                          one line per in-flight branch (a worktree's, not in main, a commit in the last
                                       48 h unless named): head, gate, its newest session
  prompt lane|review|integrate|resume <id> [sha] [--focus "<text>"]
                                       the spawn prompt from `tools/work/flow-templates/<kind>.md` and the facts of git
                                       and `.work`; a fact not found prints as `<fill: ...>` and is named on stderr;
                                       the lessons of its role's spawn print on stderr, their ids on the prompt's
                                       last line `Lessons: <ids>` (`lessons.py`; the spawn gate's `lessons` rule)
  prompt <ses_id> [--warm "<why>"]     a follow-up to that session: RUNNING, WARM, or COLD (idle over 60 min) and the
                                       fresh prompt, exit 1; --warm sends anyway, logged: `cold.py`
  broadcast "<msg>"                    one prompt per live lane (the coordinator's children, `coord-beat.py`: busy,
                                       quiet under STEP_H, or its branch's gate live), from
                                       `flow-templates/broadcast.md`: a change to how lanes gate, wait or lock reaches
                                       every live lane the same turn
  sessions [--clean] [--restore <id>]  the coordinator's children RUNNING/WAITING/KEEP/WARM/DONE; --clean archives the
                                       DONE: `sessions.py`
  prune [--yes] [--keep a,b] [--all]   worktrees REMOVE (merged, clean, not live) / LIST (stale, dirty): `prune.py`
  backlog-stale [--days N]             BACKLOG rows `needs grooming` now and N days ago: `backlog_stale.py`
  restart-oc [--in <min>] [--dry]      OpenCode restarted by a one-time scheduler job, then each live lane, cut
                                       session and the coordinator told: `restart_oc.py`
  pins [--days N] [--all] [--store <f>] open pins of this project, flagged when a later log line or a merge may have
                                       settled them: `news_pins.py`
  ready-check <id> [--branch <b>] [--head <rev>] [--base <rev>] [--tree <folder>]
                                       a batch's report and quick rule checks, each PASS or FAIL with its fix, before
                                       `gate.py run` or a reviewer's spawn: `ready_check.py`
  ready <id> base=<sha> head=<sha>     ready-check, then the line `READY FOR REVIEW <id> base=<b> head=<h>` written
                                       last in the batch's report and printed: the reply's first line, never typed
                                       from memory: `ready_write.py`
  sid <prefix>                         the one full session id a prefix names, from `.work/watch/expect.json` and the
                                       coordinator's log; none or ambiguous say so: `sid.py`
  say <role or job> "<text>"            one message from the agent that runs it to another agent at work: `say.py`
Exit 0; 1 a prompt with a fact to fill, no in-flight branch, or the verb's own refusal; 2 usage.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import datetime, importlib.util, re, sqlite3, subprocess, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
VERBS = ("note", "status", "prompt", "broadcast")
OWN = ("sessions", "prune", "backlog-stale", "restart-oc", "pins", "ready-check", "ready", "sid", "say")  # `<verb with _>.py`
FILE = {"pins": "news_pins", "ready": "ready_write"}  # an OWN verb whose module has another name (`ready.py`: the watch's)
KINDS = ("lane", "review", "integrate", "resume")
SPAWNS = {"lane": "builder", "resume": "builder", "review": "reviewer", "integrate": "integrator"}  # kind -> role
QUIET = ("main",)                            # branches that are no batch
FRESH_H = 48                                 # `status` without an id: branches with a commit this recent
STEP_H = 1                                   # `broadcast`: an idle lane quiet less than this is between two steps
FILL = re.compile(r"<fill: [^>]+>")
sys.path.insert(0, str(HERE))  # `-I` leaves it off
import merge_gate  # noqa: E402
import role_data  # noqa: E402  (pi's sessions beside opencode's: `connect`)


def load(name: str, path: Path):
    """A hyphenated sibling script as a module (`coord-beat.py`)."""
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def git(repo, *args: str) -> str:
    try:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=60).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def ok(repo, *args: str) -> bool:
    try:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def worktrees(repo) -> list[dict]:
    """[{path, head, branch}] of `git worktree list`."""
    out, cur = [], {}
    for line in git(repo, "worktree", "list", "--porcelain").splitlines() + [""]:
        if not line.strip():
            if cur.get("path"):
                out.append(cur)
            cur = {}
        elif line.startswith("worktree "):
            cur["path"] = line[9:]
        elif line.startswith("HEAD "):
            cur["head"] = line[5:]
        elif line.startswith("branch "):
            cur["branch"] = line[7:].removeprefix("refs/heads/")
    return out


def main_work(repo) -> Path:
    """The main tree's `.work` (git's common dir's parent), whichever worktree runs this."""
    common = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return (Path(common).parent if common else Path(repo)) / ".work"


def ago(t: float, now: float) -> str:
    m = int(max(0, now - t) // 60)
    return f"{m}m" if m < 120 else f"{m // 60}h{m % 60:02d}"


# --- note --------------------------------------------------------------------------------------------------------

def note(kind: str, text: str, work: Path, now: datetime.datetime | None = None) -> str:
    """Appends `YYYY-MM-DD hh:mm TYPE text`: the clock's time, never one typed from memory (a line typed from a
    summary carries the summary's time); the text says when an earlier event happened. A log whose last line has no
    newline gets one first, so the new line never joins it."""
    kind = kind.strip().upper()
    if not re.fullmatch(r"[A-Z][A-Z-]*", kind):
        raise SystemExit(f"note: TYPE is one word in capitals (SPAWN, VERDICT, MERGED), not {kind!r}")
    if not text.split():
        raise SystemExit(f"note: {kind} needs a text: what happened, and when if it was earlier")
    line = f"{(now or datetime.datetime.now()):%Y-%m-%d %H:%M} {kind} {' '.join(text.split())}"
    work.mkdir(parents=True, exist_ok=True)
    log = work / "coordinator-log.md"
    old = log.read_bytes() if log.is_file() else b""
    with open(log, "a", encoding="utf-8", newline="") as f:
        f.write(("\n" if old and not old.endswith(b"\n") else "") + line + "\n")
    return line


# --- status ------------------------------------------------------------------------------------------------------

def gate_word(work: Path, sha: str) -> str:
    """The head's gate as `merge_gate` reads it: its verdict (and a mode that does not count), running, or none."""
    if not (work / "ci").is_dir():
        return "no gate"  # no gate ran on this machine yet
    found = merge_gate.found_of(work / "ci", sha, True)
    if isinstance(found, dict):
        why = merge_gate.counts(found)
        return f"{found.get('verdict', '?')}" + (f" ({why})" if why else "")
    return found or "no gate"


def lane_state(db: Path, branch: str, now: float) -> str:
    """The newest session titled with the branch: BUSY or its idle outcome, and how long quiet."""
    if not role_data.have_db(db):
        return "no db"
    try:
        con = role_data.connect(db, timeout=2)
        try:
            rows = con.execute("select id, time_updated, time_busy, time_idle, idle_outcome, title from session_v2 "
                               "where lower(title) like ? order by time_updated desc",
                               (f"%{branch.lower()}%",)).fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return "db unreadable"
    row = next((r for r in rows if token(branch, r[5])), None)
    if not row:
        return "no session"
    sid, upd, busy, idle, outcome, _ = row
    state = "BUSY" if busy and (not idle or busy > idle) else (outcome or "idle")
    return f"{sid[-8:]} {state} quiet {ago((upd or 0) / 1000, now)}"


def merged(repo, branch: str, head: str) -> bool:
    """In main and not merely cut from it: its reflog has a commit of its own (a fast-forward too), or a merge on main
    took `head` in and names the branch. A fresh branch with no commit yet is in flight, not merged."""
    if not ok(repo, "merge-base", "--is-ancestor", head, "main"):
        return False
    log = git(repo, "reflog", "show", "--format=%gs", f"refs/heads/{branch}").splitlines()
    merges = git(repo, "log", "--merges", "--ancestry-path", "--format=%P\t%s", f"{head}..main").splitlines()
    return any(s.startswith("commit") for s in log) or any(
        head in p.split()[1:] and token(branch, s) for p, _, s in (m.partition("\t") for m in merges))


def token(branch: str, title: str | None) -> bool:
    """`branch` is a whole token of a session title (not `coord` in "coordinator", not `ui` in `ui-minors`)."""
    return bool(re.search(rf"(?<![\w-]){re.escape(branch)}(?![\w-])", title or "", re.I))


def status(repo, work: Path, item: str = "", db: Path | None = None, now: float | None = None) -> list[str]:
    now = now or time.time()
    if db is None:
        db = load("coord_beat", HERE / "coord-beat.py").opencode_db()
    rows = []
    for w in worktrees(repo):
        b = w.get("branch")
        if not b or b in QUIET or (item and item not in b and item not in Path(w["path"]).name):
            continue
        if merged(repo, b, w["head"]):
            continue
        made = git(repo, "log", "-1", "--format=%ct", w["head"])
        if not item and made.isdigit() and now - int(made) > FRESH_H * 3600:
            continue
        rows.append(f"{b} {w['head'][:8]} | gate {gate_word(work, w['head'])} | session {lane_state(db, b, now)}")
    return rows


# --- prompt ------------------------------------------------------------------------------------------------------

def newest(folder: Path, stem: str) -> Path | None:
    """`<stem>.md` or its highest `<stem>-<n>.md`."""
    got = [(int(m[1] or 1), p) for p in folder.glob(f"{stem}*.md")
           if (m := re.fullmatch(rf"{stem}(?:-(\d+))?\.md", p.name))]
    return max(got)[1] if got else None


def facts(repo, work: Path, branch: str, sha: str = "") -> dict:
    """What a prompt names, from git and `.work`; a missing one is `<fill: ...>`."""
    fill = lambda what: f"<fill: {what}>"
    trees = worktrees(repo)
    tree = next((w["path"] for w in trees if w.get("branch") == branch), "")
    main_tree = next((w["path"] for w in trees if w.get("branch") == "main"), "")
    head = git(repo, "rev-parse", "--verify", "--quiet", sha or f"refs/heads/{branch}")
    base = git(repo, "merge-base", head, "main") if head else ""
    d = work / branch
    report, review = newest(d, "report"), newest(d, "review")
    n = int(re.search(r"-(\d+)", review.stem)[1]) if review and "-" in review.stem else 1 if review else 0
    spec = next((p for p in (Path(main_tree or repo) / "docs" / "specs" / f"{branch}.md",
                             Path(main_tree or repo) / "docs" / "specs" / "done" / f"{branch}.md") if p.is_file()), None)
    return {"id": branch, "worktree": tree or fill("worktree"),
            "main_tree": main_tree or fill("main's worktree"), "work": str(work),
            "head": head[:9] if head else fill("head sha"), "base": base[:9] if base else fill("base sha"),
            "gate": f"`{head[:8]}` {gate_word(work, head)}" if head else fill("gate"),
            "spec": str(spec) if spec else fill("spec path"),
            "report": str(report) if report else fill("report path"),
            "first": str(d / "progress.md") if (d / "progress.md").is_file()
            else str(report) if report else fill("progress.md or report"),
            "review": str(review) if review else "", "round": n + 1 if review else 1,
            "review_path": str(review) if review else f"none in {d}",  # the integrator's brief refuses an unreviewed one
            "next_review": str(d / (f"review-{n + 1}.md" if n else "review.md"))}


def prompt(kind: str, f: dict, focus: str = "") -> str:
    text = (HERE / "flow-templates" / f"{kind}.md").read_text(encoding="utf-8")
    delta = (f"**A delta review,** round {f['round']}: `{f['review']}` holds the last round; check its findings are fixed "
             "and read only what changed since." if f["review"] else "A first review.")
    out = text.format(**f, delta=delta, focus=f"\n**Focus:** {focus}\n" if focus else "")
    return re.sub(r"\n{3,}", "\n\n", out).strip() + "\n"


# --- broadcast ---------------------------------------------------------------------------------------------------

def gate_live(work: Path, sha: str) -> bool:
    """A gate of `sha` is running (`merge_gate.live`): its lane idles on the gate's wait for hours, yet is live."""
    return (work / "ci").is_dir() and merge_gate.live(work / "ci", sha)


def branch_of(title: str, trees: list[dict]) -> dict | None:
    """The worktree whose branch is a whole `token` of a session title."""
    return next((w for w in trees if token(w["branch"], title)), None)


def broadcast(repo, work: Path, msg: str, kids: list[tuple] | None = None, now: float | None = None,
              live=None) -> list[str]:
    """`msg` as one prompt per live lane. `kids`: coord-beat's `children` of the coordinator ((id, title, updated ms,
    busy, outcome)); a lane is live when busy, quiet under `STEP_H`, or its branch's gate is live. A lane whose branch
    is `merged` is done; an idle one with no live gate is marked `maybe done` (a retired session costs a turn of its
    whole context)."""
    now = now or time.time()
    if kids is None:
        beat = load("coord_beat", HERE / "coord-beat.py")
        db = beat.opencode_db()
        parent = beat.pick_parent(None, beat.top_sessions(), db, work)
        kids = (beat.children(db, parent) if parent else None) or []
    live = live or (lambda sha: gate_live(work, sha))
    trees = [w for w in worktrees(repo) if w.get("branch") and w["branch"] not in QUIET]
    text = (HERE / "flow-templates" / "broadcast.md").read_text(encoding="utf-8")
    blocks = []
    for sid, title, updated, busy, _ in kids:
        tree = branch_of(title, trees)
        if tree and merged(repo, tree["branch"], tree["head"]):
            continue
        gate = live(tree["head"]) if tree else False
        if not (busy or now - updated / 1000 < STEP_H * 3600 or gate):
            continue
        branch = tree["branch"] if tree else "<your branch>"
        maybe = "" if busy or gate else f" (quiet {ago(updated / 1000, now)}, maybe done)"
        blocks += [f"--- {sid} {title}{maybe}", text.format(
            time=time.strftime("%H:%M", time.localtime(now)), msg=msg, lane=sid, title=title, branch=branch,
            gate=("live" if gate else "not live") if tree else "unknown").strip()]
    if not blocks:
        return ["broadcast: no live lane"]
    return [f"broadcast: {len(blocks) // 2} lane(s); send each block to its session id (the subagent tool's "
            "sessionID), all in one turn"] + blocks


def main(argv: list[str]) -> int:
    if argv[:1] == ["prompt"] and argv[1:2] and argv[1].startswith("ses_"):
        return load("cold", HERE / "cold.py").main(list(argv[1:]))
    if argv[:1] and argv[0] in OWN:
        name = FILE.get(argv[0], argv[0].replace("-", "_"))
        return load(name, HERE / f"{name}.py").main(list(argv[1:]))
    if not argv or argv[0] not in VERBS:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    verb, rest, repo = argv[0], argv[1:], Path.cwd()
    focus = ""
    if "--focus" in rest:
        i = rest.index("--focus")
        if i + 1 >= len(rest):
            print("--focus needs its text", file=sys.stderr)
            return 2
        focus, rest = rest[i + 1], rest[:i] + rest[i + 2:]
    work = main_work(repo)
    if verb == "note":
        if len(rest) != 2:  # an extra word (`--at 06:25`) would land in the text: refused before anything is written
            print('usage: flow.py note <TYPE> "<text>"  (one quoted text; the time is the clock\'s)', file=sys.stderr)
            return 2
        if rest[0].strip().upper() == "LESSON":  # a log line no act reads: a lesson broken the day it was logged
            print('note: a lesson is filed where its act reads it: python3 -I -X utf8 tools/work/lessons.py add '
                  '"<the rule>" --act <spawn|merge|answer|plan|pace>[:<role>] --guard "<guard>"', file=sys.stderr)
            return 2
        print(note(rest[0], rest[1], work))
        return 0
    if verb == "status":
        rows = status(repo, work, rest[0] if rest else "")
        print("\n".join(rows) or f"status: no in-flight branch{' matching ' + rest[0] if rest else ''}")
        return 0 if rows else 1
    if verb == "broadcast":
        if len(rest) != 1:
            print('usage: flow.py broadcast "<msg>"', file=sys.stderr)
            return 2
        print("\n".join(broadcast(repo, work, rest[0])))
        return 0
    if len(rest) not in (2, 3) or rest[0] not in KINDS:
        print(f"usage: flow.py prompt {'|'.join(KINDS)} <id> [sha] [--focus \"<text>\"]", file=sys.stderr)
        return 2
    text = prompt(rest[0], facts(repo, work, rest[1], rest[2] if len(rest) == 3 else ""), focus)
    taught = load("lessons", HERE / "lessons.py")
    if got := taught.of_act(work.parent, "spawn", SPAWNS[rest[0]], work):
        print(taught.for_text(work.parent, "spawn", SPAWNS[rest[0]], work) + "\n(apply each to the prompt)", file=sys.stderr)
        text = text.rstrip("\n") + "\n\nLessons: " + ", ".join(i for i, _t in got) + "\n"
    print(text, end="")
    holes = FILL.findall(text)
    if holes:
        print(f"fill before sending: {', '.join(holes)}", file=sys.stderr)
    return 1 if holes else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
