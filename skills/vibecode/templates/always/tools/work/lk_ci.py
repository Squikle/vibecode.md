"""`lk status` and `lk reds`: a branch's state and a test log's reds, each read from what the gate writes
(`tools/ci/gate.py`, `tools/ci/README.md`) and judged as the gate judges them (`gate_core.listed`, `known-reds.json`).

`lk status <branch|worktree folder|sha> [--repo <tree>]`: at most 15 lines: the head and ahead/behind main; the merge
with main (clean, docs-only conflict or conflict, with the files); the `gate.py plan` line; the newest gate result in
`<main>/.work/ci` (`<sha8>.json` or `<sha8>.only.json`); the live run of this sha (its `gate.pid`, the CPU and software
slots it holds); each machine lock (`.work/<name>.lock`, `tools/ci/lock.py`) and its holder.
`lk reds <file>... [--known <json>] [--part <name>] [--machine <name>] [--renderer <name>] [--all]`: one row per red or
flaky test: its id, known or NEW, the title, the first error line, the retries. A `.xml` file is a JUnit report
(`gate_part.parse_junit`); any other a Playwright list or line reporter's log. The part is the file name's first word
(`e2e-1.xml`: e2e), the machine this one's name (the gate's default), the renderer `any`.
"""
import hashlib
import importlib.util
import json
import platform
import re
import subprocess
import sys
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
GATE = HERE.parent / "ci" / "gate.py"
KNOWN = HERE.parent / "ci" / "known-reds.json"

STATUS_LINES = 15
STATUS_WIDTH = 240  # the gate's status line, kept whole more often
TITLE_CHARS = 80
ERROR_CHARS = 120
FILES_SHOWN = 6  # conflicted files named
PLAN_S = 180
MINUTE, HOUR, DAY = 60, 3600, 86400
ROOMS = ("cpu", "software")  # the gate's slot folders under `.work/ci`

MANGLED = re.compile("[Γ┐╤][Çö£ê]")  # UTF-8's E2 lead byte read as cp437: `Γ`
# Playwright's list and line reporters: a numbered failure head, its retries, the summary's counts and lists
HEAD = re.compile(r"^\s+\d+\) \[[\w-]+\] [›>] (?:e2e[/\\])?(\S+?):(\d+):\d+ [›>] (.*?)[\s─]*$")
LISTED = re.compile(r"^\s+\[[\w-]+\] [›>] (?:e2e[/\\])?(\S+?):(\d+):\d+ [›>] ")
RESULT = re.compile(r"^\s+[✓✘×·-]\s+\d+ \[")
RETRY = re.compile(r"^\s+Retry #(\d+)")
COUNT = re.compile(r"^\s+(\d+) (passed|failed|flaky|skipped|did not run)\b")
PID = re.compile(r"^pid (\d+)", re.M)
WORD = re.compile(r"[A-Za-z0-9]+")


def gate(kit):
    """`tools/ci/gate.py`, loaded by path once (it puts `tools/ci` on the path and imports its parts): `live` and
    `listed` from `gate_core.py`, `parse_junit` from `gate_part.py`, `status_line` from `gate_reds.py`."""
    if "lane_gate" not in sys.modules:
        if not GATE.is_file():
            raise kit.Bad(f"no gate: {GATE}")
        spec = importlib.util.spec_from_file_location("lane_gate", GATE)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        sys.modules["lane_gate"] = module
    m = sys.modules
    return types.SimpleNamespace(live=m["gate_core"].live, listed=m["gate_core"].listed,
                                 parse_junit=m["gate_part"].parse_junit, status_line=m["gate_reds"].status_line)


def ago(mtime: float) -> str:
    seconds = max(0, int(time.time() - mtime))
    if seconds < MINUTE:
        return f"{seconds}s"
    if seconds < HOUR:
        return f"{seconds // MINUTE}m"
    if seconds < DAY:
        return f"{seconds // HOUR}h{seconds % HOUR // MINUTE:02d}m"
    return f"{seconds // DAY}d{seconds % DAY // HOUR}h"


def load_known(path, kit) -> list[dict]:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8")).get("reds", []) if Path(path).exists() else []
    except (OSError, ValueError, AttributeError) as error:
        raise kit.Bad(f"bad known-reds file {path}: {error}") from error


# --- reds


def mended(line: str) -> str:
    """A line whose UTF-8 came through a cp437 pipe (`›` as `ΓÇ║`) read back as UTF-8."""
    if not MANGLED.search(line):
        return line
    try:
        return line.encode("cp437").decode("utf-8")
    except UnicodeError:
        return line


def playwright(text: str) -> tuple[dict[str, int], list[dict]]:
    """A Playwright log's counts (summed over its runs) and its failed tests, each `{id, file, title, error, at,
    retries, flaky}`: the error is the first line after the head, `at` the first stack line in the test's own spec."""
    counts: dict[str, int] = {}
    tests, block, flaky, listing = [], None, set(), False
    for line in text.splitlines():
        line = mended(line)
        if found := COUNT.match(line):
            counts[found[2]] = counts.get(found[2], 0) + int(found[1])
            block, listing = None, found[2] == "flaky"
            continue
        if listing:
            if found := LISTED.match(line):
                flaky.add(f"{found[1].replace(chr(92), '/')}:{found[2]}")
                continue
            listing = False
        if found := HEAD.match(line):
            file = found[1].replace("\\", "/")
            block = {"id": f"{file}:{found[2]}", "file": file, "title": found[3], "error": "", "at": "", "retries": 0,
                     "where": re.compile(rf"(?:^|[/\\ (]){re.escape(file)}:(\d+):\d+")}
            tests.append(block)
            continue
        if block is None:
            continue
        if (line.strip() and not line[0].isspace()) or RESULT.match(line):
            block = None
        elif retry := RETRY.match(line):
            block["retries"] = max(block["retries"], int(retry[1]))
        elif line.strip():
            if not block["error"]:
                block["error"] = line.strip()
            if not block["at"] and (at := block["where"].search(line)):
                block["at"] = f"{block['file']}:{at[1]}"
    for test in tests:
        test.pop("where")
        test["flaky"] = test["id"] in flaky
    return counts, tests


def junit(path: Path, kit) -> tuple[dict[str, int], list[dict]]:
    """A JUnit report's counts and its reds, in `playwright`'s shape (no retries, none flaky)."""
    got = gate(kit).parse_junit([path])
    if got.get("errors"):
        raise kit.Bad(f"bad JUnit file: {got['errors'][0]}")
    tests = [{"id": r["id"], "file": r["file"], "classname": r["classname"], "title": r["name"], "error": r["error"],
              "retries": 0, "flaky": False} for r in got["reds"]]
    return {k: got[k] for k in ("passed", "failed", "skipped")}, tests


def judged(tests: list[dict], known: list[dict], part: dict, kit) -> list[dict]:
    listed = gate(kit).listed
    for test in tests:
        item = {"id": test["id"], "file": test["file"], "classname": test.get("classname", test["file"]),
                "name": test["title"]}
        entry = listed(item, part, known)
        test["known"] = None if entry is None else ("known" if entry.get("kind", "red") == "red" else
                                                    f"known {entry['kind']}")
    return tests


def counted(counts: dict[str, int]) -> str:
    bits = [f"{counts.get(k, 0)} {k}" for k in ("passed", "failed", "flaky")]
    return ", ".join(bits + [f"{n} {k}" for k, n in counts.items() if k not in ("passed", "failed", "flaky") and n])


def red_row(test: dict, kit) -> str:
    retry = f"retries {test['retries']}" if test["retries"] else "no retry"
    if test["flaky"]:
        retry = f"{retry}, flaky" if test["retries"] else "flaky"
    return (f"  {test['id']}  {test['known'] or 'NEW'}  {kit.clip(test['title'], TITLE_CHARS)} | "
            f"{kit.clip(test['error'], ERROR_CHARS) or '(no error line)'} | {retry}")


def reds(args, kit) -> int:
    known, rows = load_known(args.known, kit), []
    machine = args.machine or platform.node().split(".")[0].lower() or "this"
    for name in args.files:
        path = kit.a_file(name)
        if path.suffix.lower() == ".xml":
            counts, tests = junit(path, kit)
        else:
            counts, tests = playwright("\n".join(kit.read_lines(path)))
        part = {"name": args.part or (WORD.match(path.name) or [""])[0], "machine": machine, "renderer": args.renderer}
        rows.append(f"{path}: {counted(counts)} ({part['name']}, {machine}, {args.renderer})")
        rows += [red_row(t, kit) for t in judged(tests, known, part, kit)]
    print("\n".join(kit.capped(rows, args.all)))
    return 0


# --- status


def main_tree(repo: Path, kit) -> Path:
    """The main tree of a worktree: the folder of its common `.git` (its `.work` is there)."""
    return Path(kit.git_out(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")).parent


def worktrees(repo: Path, kit) -> dict[str, str]:
    """{folder name: branch} of the repository's worktrees."""
    out, where = {}, None
    for line in kit.git_out(repo, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            where = Path(line[len("worktree "):]).name
        elif line.startswith("branch refs/heads/") and where:
            out[where] = line[len("branch refs/heads/"):]
    return out


def target_of(repo: Path, target: str, kit) -> tuple[str, list[str]]:
    """(sha, names): a branch, a worktree's folder name or a sha, with the branches that point at it."""
    trees = worktrees(repo, kit)
    name = target if kit.git(repo, "show-ref", "--verify", "--quiet", f"refs/heads/{target}").returncode == 0 \
        else trees.get(target)
    sha = kit.sha_of(repo, name) if name else kit.sha_of(repo, target)
    if not sha:
        branches = kit.git_out(repo, "for-each-ref", "--format=%(refname:short)", "refs/heads").splitlines()
        close = kit.nearest(target, branches + list(trees))
        raise kit.Bad(f"unknown id, branch or sha: {target}" + (f"; close: {', '.join(close)}" if close else ""))
    at = kit.git_out(repo, "for-each-ref", "--points-at", sha, "--format=%(refname:short)", "refs/heads").splitlines()
    return sha, list(dict.fromkeys(([name] if name else []) + at))


def merge_state(repo: Path, sha: str, kit) -> str:
    done = kit.git(repo, "-c", "core.quotepath=off",  # a conflict's path whole: a space, an em dash
                   "merge-tree", "--write-tree", "--name-only", "--no-messages", kit.MAIN, sha)
    if done.returncode == 0:
        return "MERGE clean with main"
    if done.returncode != 1:
        return f"MERGE unknown: {kit.said(done)}"
    files = []
    for line in done.stdout.decode("utf-8", errors="replace").splitlines()[1:]:
        if not line.strip():
            break
        files.append(line.strip())
    kind = "docs-only conflict" if files and all(f.startswith("docs/") or f.endswith(".md") for f in files) \
        else "conflict"
    more = f" +{len(files) - FILES_SHOWN} more" if len(files) > FILES_SHOWN else ""
    return f"MERGE {kind} with main: {', '.join(files[:FILES_SHOWN])}{more}"


def plan_line(repo: Path, sha: str, kit) -> str:
    script = repo / "tools" / "ci" / "gate.py"
    if not script.is_file():
        return "PLAN n/a (no tools/ci/gate.py)"
    try:
        done = subprocess.run([sys.executable, "-I", str(script), "plan", sha], cwd=repo, capture_output=True,
                              timeout=PLAN_S)
    except subprocess.TimeoutExpired:
        return f"PLAN timed out ({PLAN_S}s)"
    lines = [line for line in done.stdout.decode("utf-8", errors="replace").splitlines() if line.strip()]
    plan = next((line for line in lines if line.startswith("PLAN")), None)
    last = (lines or [kit.said(done)])[-1]
    return kit.clip(plan) if plan else f"PLAN failed (exit {done.returncode}): {kit.clip(last)}"


def gate_line(ci: Path, sha: str, kit) -> str:
    found = [p for p in (ci / f"{sha[:8]}.json", ci / f"{sha[:8]}.only.json") if p.is_file()]
    if not found:
        return f"GATE {sha[:8]} none in {ci}"
    newest = max(found, key=lambda p: p.stat().st_mtime)
    try:
        text = gate(kit).status_line(json.loads(newest.read_text(encoding="utf-8")))
    except (ValueError, KeyError, TypeError) as error:
        return f"GATE {sha[:8]} unreadable {newest.name}: {error!r}"
    return f"{kit.clip(text, STATUS_WIDTH)} ({newest.name}, {ago(newest.stat().st_mtime)} ago)"


def run_line(ci: Path, sha: str, kit) -> str | None:
    """The gate's live run folders of this sha and the slots they hold."""
    live, mine, bits = gate(kit).live, f"gate-{sha[:8]}", []
    for run in (ci / sha[:8], ci / f"{sha[:8]}.only"):
        pid = run / "gate.pid"
        text = pid.read_text(encoding="utf-8", errors="replace") if pid.is_file() else ""
        if text and live(pid, text):
            bits.append(f"gate running ({run.name}, pid {(PID.search(text) or [0, '?'])[1]})")
    for room in ROOMS:
        for slot in sorted((ci / room).glob("slot*")) if (ci / room).is_dir() else []:
            text = slot.read_text(encoding="utf-8", errors="replace")
            if text.startswith(mine) and live(slot, text):
                bits.append(f"holds {room} {slot.name}")
    return "RUN " + "; ".join(bits) if bits else None


def lock_lines(work: Path, sha: str, kit) -> list[str]:
    """Each machine lock `.work/<name>.lock` and its holder (`<who> <time>`), `(this sha)` when this sha's gate
    holds it."""
    rows = []
    for path in sorted(work.glob("*.lock")) if work.is_dir() else []:
        text = path.read_text(encoding="utf-8", errors="replace").strip() if path.is_file() else ""
        who = text.splitlines()[0] if text else "?"
        ours = " (this sha)" if who.startswith(f"gate-{sha[:8]}") else ""
        rows.append(f"LOCK {path.stem} held by {kit.clip(who, TITLE_CHARS)}{ours}")
    return rows or ["LOCK none held"]


def status(args, kit) -> int:
    repo = kit.top_of(args.repo)
    sha, names = target_of(repo, args.target, kit)
    work = main_tree(repo, kit) / ".work"
    main = kit.git_out(repo, "rev-parse", kit.MAIN)
    behind, ahead = kit.git_out(repo, "rev-list", "--left-right", "--count", f"{main}...{sha}").split()
    rows = [f"HEAD {sha[:8]} {names[0] if names else '(no branch)'}: ahead {ahead}, behind {behind} of main {main[:8]}",
            merge_state(repo, sha, kit), plan_line(repo, sha, kit), gate_line(work / "ci", sha, kit)]
    if run := run_line(work / "ci", sha, kit):
        rows.append(kit.clip(run, STATUS_WIDTH))
    rows += lock_lines(work, sha, kit)
    print("\n".join(rows[:STATUS_LINES]))
    return 0


# --- samediff


def diff_of(repo: Path, old: str, new: str, paths, kit) -> bytes:
    done = kit.git(repo, "diff", "--no-color", "--no-ext-diff", "--full-index", old, new, "--", *paths)
    if done.returncode:
        raise kit.Bad(f"git diff: {kit.said(done)}")
    return done.stdout


def by_file(diff: bytes) -> dict[str, bytes]:
    chunks = re.split(rb"(?m)^(?=diff --git )", diff)
    return {c.split(b"\n", 1)[0].decode("utf-8", errors="replace").split(" a/", 1)[-1].split(" b/", 1)[0]: c
            for c in chunks if c.startswith(b"diff --git ")}


def same_line(repo: Path, tested: str, new: str, paths, kit) -> tuple[bool, str]:
    """Whether main's diff to `new` is byte for byte the tested sha's own diff to its merge base."""
    shas = {ref: kit.sha_of(repo, ref) for ref in (tested, new, kit.MAIN)}
    if unknown := [ref for ref, sha in shas.items() if not sha]:
        raise kit.Bad(f"unknown sha or ref: {', '.join(unknown)}")
    base = kit.git_out(repo, "merge-base", shas[kit.MAIN], shas[tested])
    before, after = diff_of(repo, base, shas[tested], paths, kit), diff_of(repo, shas[kit.MAIN], shas[new], paths, kit)
    digest = lambda data: hashlib.sha256(data).hexdigest()[:kit.HASH_CHARS]  # noqa: E731
    if before == after:
        return True, f"SAME {len(after)} {digest(after)}"
    old, now = by_file(before), by_file(after)
    first = next((f for f in sorted(set(old) | set(now)) if old.get(f) != now.get(f)), "?")
    return False, f"DIFFERENT a={len(before)}/{digest(before)} b={len(after)}/{digest(after)} first: {first}"


def samediff(args, kit) -> int:
    same, line = same_line(kit.top_of(args.repo), args.tested, args.new, args.paths, kit)
    print(line)
    return 0 if same else 1


def add(sub, kit) -> None:
    """`status`, `reds` and `samediff` on `lk`'s parser; `kit` is `lk` itself."""
    one = sub.add_parser("status", help="a branch's state in at most 15 lines")
    one.add_argument("target")
    one.add_argument("--repo")
    one.set_defaults(run=lambda args: status(args, kit))
    one = sub.add_parser("reds", help="one row per red of a Playwright log or a JUnit report")
    one.add_argument("files", nargs="+")
    one.add_argument("--known", default=KNOWN)
    one.add_argument("--part", help="the gate part (default: the file name's first word)")
    one.add_argument("--machine", help="the machine (default: this one's name)")
    one.add_argument("--renderer", default="any")
    one.add_argument("--all", action="store_true")
    one.set_defaults(run=lambda args: reds(args, kit))
    one = sub.add_parser("samediff", help="is the diff still the one tested")
    one.add_argument("tested")
    one.add_argument("new")
    one.add_argument("--paths", nargs="+", default=[])
    one.add_argument("--repo")
    one.set_defaults(run=lambda args: samediff(args, kit))
