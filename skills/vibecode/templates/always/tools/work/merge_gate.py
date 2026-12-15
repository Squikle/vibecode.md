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


def head(git, name: str, why: str | None) -> tuple[bool, str, str]:
    """(resumed, sha, note) read once: the branch's head, or a resumed merge's MERGE_HEAD; note: "\\n\\nUNGATED: <why>"
    for the commit message (`merge-log.py` takes it from there), the resumed merge's own when not given again."""
    resumed = bool(git("rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).stdout.strip())
    sha = git("rev-parse", "-q", "--verify", ("MERGE_HEAD" if resumed else name) + "^{commit}", check=False).stdout.strip()
    if not sha:
        raise SystemExit(f"NO BRANCH {name}: no such commit; nothing merged")
    if resumed and not why:
        msg = Path(git("rev-parse", "--path-format=absolute", "--git-path", "MERGE_MSG").stdout.strip())
        why = next(iter(UNGATED.findall(msg.read_text(encoding="utf-8"))), None) if msg.is_file() else None
    return resumed, sha, f"\n\nUNGATED: {' '.join(why.split())}" if why else ""


def check(git, ci: Path, sha: str, main: str = "HEAD") -> str | None:
    """`refusal` of `sha` against `main` (integrate.py: `HEAD` of its tree; a check before the merge: `main`), its
    results read from `ci`."""
    chain = git("rev-list", "--first-parent", f"--max-count={CHAIN}", sha, f"^{main}").stdout.split() or [sha]
    base = git("merge-base", main, sha, check=False).stdout.strip() or "main"
    return refusal(sha, [(s, found_of(Path(ci), s, k == 0)) for k, s in enumerate(chain)], base)
