"""`kit pictures`: a look is measured. All of it is in `run.py`; here is only where this kit keeps things."""
import common
from pictures import run

HOW = f"kit pictures {' | '.join(run.COMMANDS)}"


def main(argv):
    if argv[1:] in (["-h"], ["--help"]):
        print(f"{HOW}\n\n{run.__doc__}")
        return 0
    here = common.root()  # the checkout one stands in: a job's own look, not the one of `main`; the hidden folder has none
    top = common.project() if here == common.place("vibecode") else here
    says = common.desk(top) / ".kit"
    place = run.Place(top, says / "app.json", says / "looks.json", common.work() / "pictures")
    if len(argv) < 2 or argv[1] not in run.COMMANDS:
        common.refuse(f"kit pictures does not know {' '.join(argv[1:2]) or 'what to do'}", HOW, 2)
    try:
        return run.main(argv[1:], place)
    except run.Wrong as e:
        common.refuse(e.why, e.fix, 2)
