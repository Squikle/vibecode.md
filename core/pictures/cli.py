"""`kit pictures`: a look is measured. All of it is in `run.py`; here is only where this kit keeps things."""
import common
from pictures import run

HOW = f"kit pictures {' | '.join(run.COMMANDS)}"


def main(argv):
    if argv[1:] in (["-h"], ["--help"]):
        print(f"{HOW}\n\n{run.__doc__}")
        return 0
    top = common.root()  # the checkout one stands in: a job's own look, not the one of `main`
    place = run.Place(top, top / ".kit" / "app.json", top / ".kit" / "looks.json", common.work() / "pictures")
    if len(argv) < 2 or argv[1] not in run.COMMANDS:
        common.refuse(f"kit pictures does not know {' '.join(argv[1:2]) or 'what to do'}", HOW, 2)
    try:
        return run.main(argv[1:], place)
    except run.Wrong as e:
        common.refuse(e.why, e.fix, 2)
