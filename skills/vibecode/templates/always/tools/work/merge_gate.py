"""A merge needs a gate on the exact head it merges. Why: a reviewer's `git merge main` made a new head after the
lane's GREEN; the merge went in on the older head's gate and main went red. `refusal` is pure: the head's first-parent
chain with each commit's result in, the refusal line or None out. `head` and `check` read git (through `integrate.py`'s
`git`) and `<main tree>/.work/ci` (`tools/ci/gate.py` writes `<sha8>.json` there)."""
import json
import re
import sys
from pathlib import Path

PASS = ("GREEN", "KNOWN-RED")
MODES = ("auto", "all")  # the plan picked from the diff, or `--all`; a hand-picked `--parts` or an `--only` run never counts
CHAIN = 30  # first-parent commits looked back from the head for the branch's newest gate
UNGATED = re.compile(r"(?m)^UNGATED: (.+)$")


def counts(result: dict) -> str:
    """"" when `result` counts as a gate of the head; else why not, after "its gate <sha8> "."""
    verdict, mode = result.get("verdict"), result.get("mode")
    if verdict not in PASS:
        return f"is {verdict}"
    if mode in MODES:
        return ""
    return f"is an --{mode} run, which never counts (auto or all)" if mode else "has no mode, which never counts"


def refusal(head: str, chain: list, base: str) -> str | None:
    """None when the head's own result counts; else the line `integrate.py` stops with. `chain`: [(sha, found)], the
    head first, then its first parents; `found`: a result dict, "running", "unreadable: <why>" or None."""
    h8, found = head[:8], chain[0][1] if chain else None
    if found == "running":
        return f"GATE NOT DONE: the gate of {h8} is running: wait for it; nothing merged"
    if isinstance(found, dict):
        why = counts(found) if found.get("sha") == head else f"names {str(found.get('sha'))[:8]}, not the head"
        if not why:
            return None
        says = f"its gate {why}"
    elif isinstance(found, str):
        says = f"its result is {found} (missing evidence never passes)"
    else:
        last = next(((k, s, f) for k, (s, f) in enumerate(chain) if k and isinstance(f, dict)), None)
        says = (f"the last gate {last[1][:8]} ({last[2].get('verdict')}) is {last[0]} commit{'s' * (last[0] > 1)} "
                "behind") if last else "no gate at all"
    return (f"NO GATE ON HEAD {h8}: {says}; gate the head, then run again: python3 tools/ci/gate.py run {h8} "
            f"--base {base[:8]}; nothing merged")


def live(ci: Path, sha: str) -> bool:
    """A gate of `sha` (not an `--only` one) still runs: its `gate.pid` lives (`gate.py`'s `live`). False without
    `tools/ci/gate.py`."""
    pid = ci / sha[:8] / "gate.pid"
    if not pid.is_file():
        return False
    folder = Path(__file__).resolve().parents[1] / "ci"
    sys.path.insert(0, str(folder))
    try:
        import gate_core
    except (ImportError, SystemExit):
        return False
    finally:
        sys.path.remove(str(folder))
    try:
        return gate_core.live(pid, pid.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return False


def found_of(ci: Path, sha: str, head: bool):
    """What `.work/ci` holds of `sha`: its gate's json (the head's `--only` json when it has no other), "running",
    "unreadable: <why>", or None. Only the head is asked for a live gate."""
    if not ci.is_dir():
        return f"unreadable: no folder {ci}"
    if head and live(ci, sha):
        return "running"
    path = next((p for p in (ci / f"{sha[:8]}.json", ci / f"{sha[:8]}.only.json")[:1 + head] if p.is_file()), None)
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path else None
    except (OSError, ValueError) as error:
        return f"unreadable: {path.name} ({error.__class__.__name__})"


def head(git, name: str, why: str | None, allowed: dict | None = None) -> tuple[bool, str, str]:
    """(resumed, sha, note) read once: the branch's head, or a resumed merge's MERGE_HEAD; note: "\\n\\nUNGATED: <why>"
    for the commit message (`merge-log.py` takes it from there), then a line per `allowed` label given a why
    (`{"GATE LISTS": why}`), the resumed merge's own when not given again."""
    resumed = bool(git("rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).stdout.strip())
    sha = git("rev-parse", "-q", "--verify", ("MERGE_HEAD" if resumed else name) + "^{commit}", check=False).stdout.strip()
    if not sha:
        raise SystemExit(f"NO BRANCH {name}: no such commit; nothing merged")
    whys = {"UNGATED": why, **(allowed or {})}
    if resumed:
        msg = Path(git("rev-parse", "--path-format=absolute", "--git-path", "MERGE_MSG").stdout.strip())
        text = msg.read_text(encoding="utf-8") if msg.is_file() else ""
        whys = {k: w or next(iter(re.findall(rf"(?m)^{k}: (.+)$", text)), None) for k, w in whys.items()}
    return resumed, sha, "".join(f"\n\n{k}: {' '.join(w.split())}" for k, w in whys.items() if w)


READY = re.compile(r"(?m)^\W*READY TO MERGE (\S+) head=([0-9a-f]{7,40})\b")
ASKED = re.compile(r"(?mi)^\W*Review:\W*yes\b")  # the spec's line; the template's unfilled `yes | no` asks too


def owed(mode: str | None, spec: str, existing=()) -> str:
    """Why a batch needs a review before its merge ("" when it needs none): the set-up's `REVIEWERS` answer
    (`tools/work/kit.json`; None: no record, no review step), the spec's `Review: yes` for `risky`, or the existing
    tests and gate files it edits (`kept_tests.existing`) for `risky`."""
    if mode == "all":
        return "the set-up reviews every batch"
    if mode == "risky" and ASKED.search(spec):
        return "its spec says `Review: yes`"
    return f"it edits existing tests ({', '.join(existing[:3])})" if mode == "risky" and existing else ""


EXISTING = re.compile(r"(?m)^\W*Existing tests check:(.*)$")  # the reviewer's line (reviewer-brief.md)


def unchecked(asks: list, existing) -> str | None:
    """The refusal when the branch edits existing tests or gate files (`existing`) and an id's newest review has no
    `Existing tests check: OK` line, its last such line `OK` alone (m3 review m3: a template's `OK or BLOCK`
    or a later `BLOCK` passed); None otherwise."""
    for i, _, rounds in asks if existing else ():
        if not ((said := EXISTING.findall(rounds[-1][1])) and re.fullmatch(r"[\W_]*OK[\W_]*", said[-1])):
            return (f"EXISTING TESTS UNCHECKED {i}: {rounds[-1][0]} has no `Existing tests check: OK` line, and the "
                    f"branch edits {', '.join(existing[:5])}: its reviewer checks each one against the spec "
                    "(docs/workflow/reviewer-brief.md); nothing merged")
    return None


def unreviewed(head: str, asks: list, ancestor) -> str | None:
    """None when each id that owes a review passed one on the head or its ancestor, and one names the head itself;
    else the refusal. Why: a trial's builder fixed review findings after the review and merged heads no reviewer
    saw, once on an open major (A2 0.25). `asks`: [(id, why owed, [(file name, text)] its review rounds, newest
    last)]; `ancestor(sha)`: that commit is the head's own or in its history."""
    named = False
    for i, why, rounds in asks:
        tail = f"{why}: spawn its reviewer (docs/HANDOVER.md step 5b); nothing merged"
        if not rounds:
            return f"NOT REVIEWED {i}: no .work/{i}/review.md, and {tail}"
        name, text = rounds[-1]
        passed = [sha for got, sha in READY.findall(text) if got == i]
        if not passed:
            return (f"NOT REVIEWED {i}: its newest review {name} has no `READY TO MERGE {i} head=<sha>` line (a "
                    f"`CHANGES NEEDED` goes back to the builder, then a delta review), and {tail}")
        if not ancestor(passed[-1]):
            return f"NOT REVIEWED {i}: {name} passed {passed[-1][:8]}, not in the head {head[:8]}; nothing merged"
        named = named or head.startswith(passed[-1])
    if asks and not named:
        last = READY.findall(asks[-1][2][-1][1])[-1][1]
        return (f"NOT REVIEWED {head[:8]}: the reviews pass {last[:8]}, and each commit after a review gets a delta "
                f"review (`review-N.md`, `git diff {last[:8]}...{head[:8]}`); nothing merged")
    return None


def rounds_of(folder: Path) -> list:
    """[(file name, text)] of `folder`'s `review.md`, `review-2.md`, ... in round order."""
    n = lambda p: int(p.stem.partition("-")[2] or 1) if re.fullmatch(r"review(-\d+)?\.md", p.name) else 0
    found = sorted((p for p in folder.glob("review*.md") if n(p)), key=n) if folder.is_dir() else []
    return [(p.name, p.read_text(encoding="utf-8", errors="replace")) for p in found]


def review(git, top: Path, common: Path, head: str, ids, shown, existing=()) -> str | None:
    """The review refusal from the repository: the `REVIEWERS` answer in `tools/work/kit.json` (the repository's, else
    the one beside this file when this file is in the repository: a `.vibecode/<part>` set-up; another tree's record,
    such as a deployed tree's own tests merging a temp repository, is not this one's), each id's spec at the head, its
    rounds in `<main tree>/.work/<id>/`; `existing`: the tests and gate files the branch edits (`unchecked`)."""
    own = Path(__file__).resolve().with_name("kit.json")
    rec = next((p for p in (top / "tools/work/kit.json", own) if p.is_file() and p.resolve().is_relative_to(
        top.resolve())), None)
    mode = json.loads(rec.read_text(encoding="utf-8")).get("answers", {}).get("REVIEWERS", "all") if rec else None
    asks = [(i, why, rounds_of(common / ".work" / i)) for i in ids
            if (why := owed(mode, shown(f"docs/specs/{i}.md", head) or shown(f"docs/specs/done/{i}.md", head), existing))]
    return (unreviewed(head, asks, lambda sha: not git("merge-base", "--is-ancestor", sha, head, check=False).returncode)
            or unchecked(asks, existing))


def check(git, ci: Path, sha: str, main: str = "HEAD") -> str | None:
    """`refusal` of `sha` against `main` (integrate.py: `HEAD` of its tree; a check before the merge: `main`), its
    results read from `ci`."""
    chain = git("rev-list", "--first-parent", f"--max-count={CHAIN}", sha, f"^{main}").stdout.split() or [sha]
    base = git("merge-base", main, sha, check=False).stdout.strip() or "main"
    return refusal(sha, [(s, found_of(Path(ci), s, k == 0)) for k, s in enumerate(chain)], base)
