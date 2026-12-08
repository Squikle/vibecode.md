#!/usr/bin/env python3
"""The coordinator's replayable routines: a routine done by hand 3 times becomes a verb here, so it is typed once and
filled from git and `.work`, never from memory.

python3 -I -X utf8 tools/work/flow.py <verb> ...
  note <TYPE> "<text>"                 one log line in `.work/coordinator-log.md`, stamped by the clock:
                                       `YYYY-MM-DD hh:mm TYPE text` (TYPE a verb: SPAWN, VERDICT, MERGED...)
  status [id]                          one line per in-flight branch (a worktree's, not in main, a commit in the last
                                       48 h unless named): head, gate, its newest session
  prompt lane|review|integrate|resume <id> [sha] [--focus "<text>"]
                                       the spawn prompt from `tools/work/flow-templates/<kind>.md` and the facts of git
                                       and `.work`; a fact not found prints as `<fill: ...>` and is named on stderr
Exit 0; 1 a prompt with a fact to fill or no in-flight branch; 2 usage.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import datetime, importlib.util, re, sqlite3, subprocess, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
VERBS = ("note", "status", "prompt")
KINDS = ("lane", "review", "integrate", "resume")
QUIET = ("main",)                            # branches that are no batch
FRESH_H = 48                                 # `status` without an id: branches with a commit this recent
FILL = re.compile(r"<fill: [^>]+>")
sys.path.insert(0, str(HERE))  # `python -I` leaves it off
import merge_gate  # noqa: E402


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
    """Appends `YYYY-MM-DD hh:mm TYPE text`: the clock's time, never one typed from memory."""
    kind = kind.strip().upper()
    if not re.fullmatch(r"[A-Z][A-Z-]*", kind):
        raise SystemExit(f"note: TYPE is one word in capitals (SPAWN, VERDICT, MERGED), not {kind!r}")
    line = f"{(now or datetime.datetime.now()):%Y-%m-%d %H:%M} {kind} {' '.join(text.split())}"
    work.mkdir(parents=True, exist_ok=True)
    with open(work / "coordinator-log.md", "a", encoding="utf-8") as f:
        f.write(line + "\n")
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
    if not db.is_file():
        return "no db"
    try:
        con = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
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
    merges = git(repo, "log", "--merges", "--ancestry-path", "--format=%P%x09%s", f"{head}..main").splitlines()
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


def main(argv: list[str]) -> int:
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
        if len(rest) < 2:
            print('usage: flow.py note <TYPE> "<text>"', file=sys.stderr)
            return 2
        print(note(rest[0], " ".join(rest[1:]), work))
        return 0
    if verb == "status":
        rows = status(repo, work, rest[0] if rest else "")
        print("\n".join(rows) or f"status: no in-flight branch{' matching ' + rest[0] if rest else ''}")
        return 0 if rows else 1
    if len(rest) not in (2, 3) or rest[0] not in KINDS:
        print(f"usage: flow.py prompt {'|'.join(KINDS)} <id> [sha] [--focus \"<text>\"]", file=sys.stderr)
        return 2
    text = prompt(rest[0], facts(repo, work, rest[1], rest[2] if len(rest) == 3 else ""), focus)
    print(text, end="")
    holes = FILL.findall(text)
    if holes:
        print(f"fill before sending: {', '.join(holes)}", file=sys.stderr)
    return 1 if holes else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
