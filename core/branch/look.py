"""`kit batch <id>`: where a job stands before it is handed in. Reads only: `git status` in the lane is the same after it."""
import re
from pathlib import Path

import common
from branch import land, merge_gate, shared

PLAN_S = 60  # for the gate to say what it would run
SHOWN = 12  # of its parts


def lines(b: dict) -> list[str]:
    tip = b["tree"] and b["below"] not in ("queued", "merged", "closed") and shared.tip(b)
    if not tip:
        return []
    behind, ahead = shared.told("rev-list", "--left-right", "--count", f"{land.MAIN}...{tip}").split()
    open_ = shared.dirty(Path(b["tree"])) if Path(b["tree"]).is_dir() else []
    out = [f"{ahead} ahead of main, {behind} behind" + f"; not committed: {shared.names(open_)}" * bool(open_)]
    if ahead == "0":
        return out
    clash = shared.compose(land.MAIN, tip)[1]
    out.append(f"clashes with main in {shared.names(clash)}: its builder runs git merge main in the lane" if clash else "merges with main as it is")
    return out + _tests(tip) + _gate(tip)


def _tests(tip: str) -> list[str]:
    done = shared.kit("gate", *shared.of(), "plan", tip, timeout=PLAN_S)
    rows = [x.strip() for x in done.stdout.splitlines() if x.strip()]
    if done.returncode or not rows:
        return [f"which tests would run is not known: {shared.said(done)}"] if done.returncode else []
    runs = [x.removeprefix("run").strip() for x in rows[1:] if re.match(r"run\s", x)]
    return ["the gate would run: " + ("; ".join(runs[:SHOWN]) or "nothing") + f"; and {len(runs) - SHOWN} more" * (len(runs) > SHOWN)] \
        if rows[0].startswith("PLAN") else []


def _gate(tip: str) -> list[str]:
    """While a gate of that commit lives: who has the places and the locks it may wait for."""
    if not merge_gate.live(common.work() / "ci", tip):
        return []
    out, core = ["its gate is at work or waits"], merge_gate._gate_core()
    places = shared.kit("gate", "status", tip, timeout=PLAN_S).stdout.strip().splitlines()
    out += [x for x in places[-1:] if x.startswith("gate slots")]
    for path in sorted(common.work().glob("*.lock")):
        text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
        if text.strip() and core and core.live(path, text):
            who = text.splitlines()[0].strip()
            out.append(f"lock {path.stem}: {who}" + " (this gate)" * who.startswith(f"gate-{tip[:8]}"))
    return out
