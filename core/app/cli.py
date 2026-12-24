"""`kit app`: the owner's app follows `main`. All of it is in `follow.py`; here is only where this kit keeps things."""
from pathlib import Path

import common
from app import follow

HOW = "kit app kick | run | status"
HELP = f"""{HOW}: the owner's app restarts after a merge, by `.kit/app.json`.

  kick    restarts it in the background; nothing when the state of `main` is up, on its way, or did not start
  run     restarts it now in any case, and waits for it; also where "follows" is false
  status  which version runs, and whether `main` is newer. Exit 1: the last start failed; 3: not sure what runs"""


def main(argv):
    if argv[1:] in (["-h"], ["--help"]):
        print(HELP)
        return 0
    if len(argv) != 2 or argv[1] not in ("kick", "run", "status"):
        common.refuse(f"kit app does not know {' '.join(argv[1:]) or 'what to do'}", HOW, 2)
    top = common.main_checkout()
    place = follow.Place(top, top / ".kit" / "app.json", common.work() / "app")
    try:
        return follow.do(argv[1], place, follow.walk(follow.settings(place), Path(common.kit_cmd()[-1])))
    except follow.Wrong as e:
        common.refuse(e.why, e.fix)
