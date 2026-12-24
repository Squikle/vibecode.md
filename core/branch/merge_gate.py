"""A merge needs a gate on the exact head it merges. Why: a reviewer's `git merge main` made a new head after the
lane's GREEN; the merge went in on the older head's gate and main went red. `refusal` is pure: the head's first-parent
chain with each commit's result in, the refusal line or None out. `check` reads git (through `kit merge`'s `git`) and
`<main tree>/.work/ci` (`core/gate/gate.py` writes `<sha8>.json` there)."""
import json
import sys
from pathlib import Path

PASS = ("GREEN", "KNOWN-RED")
MODES = ("auto", "all")  # the plan picked from the diff, or `--all`; never a hand-picked `--parts` or an `--only` run
CHAIN = 30  # first-parent commits looked back from the head for the branch's newest gate


def counts(result: dict, base: str) -> str:
    """"" when `result` counts as a gate of the head, whose merge base with `main` is `base`; else why not, after "its gate <sha8> ".
    One with a base of its own (`--base <head>~1`) says nothing of the commits before it."""
    verdict, mode = result.get("verdict"), result.get("mode")
    if verdict not in PASS:
        return f"is {verdict}"
    if mode not in MODES:
        return f"is an --{mode} run, which never counts (auto or all)" if mode else "has no mode, which never counts"
    if not (since := result.get("since")):
        return "does not say since where it looked"
    return "" if since == base else f"looked at what changed since {since[:8]}, and the branch left main at {base[:8]}"


def refusal(head: str, chain: list, base: str) -> str | None:
    """None when the head's own result counts; else the line `kit merge` stops with. `chain`: [(sha, found)], the
    head first, then its first parents; `found`: a result dict, "running", "unreadable: <why>" or None."""
    h8, found = head[:8], chain[0][1] if chain else None
    if found == "running":
        return f"GATE NOT DONE: the gate of {h8} is running: wait for it; nothing merged"
    if isinstance(found, dict):
        why = counts(found, base) if found.get("sha") == head else f"names {str(found.get('sha'))[:8]}, not the head"
        if not why:
            return None
        says = f"its gate {why}"
    elif isinstance(found, str):
        says = f"its result is {found} (missing evidence never passes)"
    else:
        last = next(((k, s, f) for k, (s, f) in enumerate(chain) if k and isinstance(f, dict)), None)
        says = (f"the last gate {last[1][:8]} ({last[2].get('verdict')}) is {last[0]} commit{'s' * (last[0] > 1)} "
                "behind") if last else "no gate at all"
    return (f"NO GATE ON HEAD {h8}: {says}; gate the head, then run again: kit gate run {h8} "
            f"--base {base[:8]}; nothing merged")


def _gate_core():
    folder = Path(__file__).resolve().parents[1] / "gate"
    sys.path.insert(0, str(folder))
    try:
        import gate_core
        return gate_core
    except (ImportError, SystemExit):
        return None
    finally:
        sys.path.remove(str(folder))


def newest(ci: Path, sha: str) -> bool:
    """The result of `sha` is of its newest run (`gate_core.py`'s `ended`). A later run that goes on, was killed or
    wrote no result leaves the older one's green behind, and that one no longer counts."""
    folder = ci / sha[:8]
    if not (folder / "gate.pid").is_file():
        return True
    gate_core = _gate_core()
    return bool(gate_core) and gate_core.ended(folder, ci / f"{sha[:8]}.json")


def live(ci: Path, sha: str) -> bool:
    """A gate of `sha` (not an `--only` one) still runs: its `gate.pid` lives (`gate.py`'s `live`). False without
    `core/gate/gate.py`."""
    pid = ci / sha[:8] / "gate.pid"
    if not pid.is_file():
        return False
    gate_core = _gate_core()
    if not gate_core:
        return False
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
    if head and path == ci / f"{sha[:8]}.json" and not newest(ci, sha):
        return "older than its newest run, which left none"
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path else None
    except (OSError, ValueError) as error:
        return f"unreadable: {path.name} ({error.__class__.__name__})"


def check(git, ci: Path, sha: str, main: str = "HEAD") -> str | None:
    """`refusal` of `sha` against `main` (kit merge: `HEAD` of its tree; a check before the merge: `main`), its
    results read from `ci`."""
    chain = git("rev-list", "--first-parent", f"--max-count={CHAIN}", sha, f"^{main}").stdout.split() or [sha]
    base = git("merge-base", main, sha, check=False).stdout.strip() or "main"
    return refusal(sha, [(s, found_of(Path(ci), s, k == 0)) for k, s in enumerate(chain)], base)
