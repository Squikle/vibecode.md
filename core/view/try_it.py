"""What the owner can try of a job, out of the `## Try` of its report (`branch/to_try.py` reads it)."""
from pathlib import Path

from branch.to_try import LONG, NOTHING, lane_in, shown, steps
from view.now import clean

GONE = " (That folder is gone since the merge: do it in the project's own.)"


def try_line(report, path, lane=None):
    """What `## Try` says, in one line; None when there is nothing to see. What does not fit is left out, and the line names the
    report, which is at `path`. That, and a `lane` of a merged job in it, is only in a report from before `kit ready` looked."""
    todo = steps(report)
    if not todo or NOTHING.match(todo[0]):
        return None
    (fits, whole), gone = shown(todo), GONE if lane and lane_in(report, Path(lane)) else ""
    line = clean(fits, LONG, code=True)
    return (line.rstrip(".") if whole else f"{line}{' The rest' if fits else 'How'} is in `{path}`") + gone
