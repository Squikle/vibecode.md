"""`kit walk`: the Try steps in a real browser. All of it is in `walk.py`; here is only where this kit keeps things."""
import common
from branch import shared, state
from walk import walk

HOW = "kit walk <job> [<commit>] [--only <file> ...] | main | show [<job> | main | <commit>]"
HELP = f"""{HOW}
Walks the project's Try steps in a browser, on a second copy of the app, by `.kit/app.json`. One walk at a time on this machine.

  <job>   the job's branch as it stands in its folder, before its merge. With <commit>: only when the folder is at that one
  main    what is merged; it stands for every commit since the last walk of main
  show    the last walk of each, of one job, or the one of main that holds a commit
  --only  just these files, by name: for a proof. It never counts as the job's walk

Exit 0: all went well, or there is nothing to walk. 1: no pass: a step is broken or was not walked, or nobody could judge it. 3: not now, run it again."""


def main(argv):
    said = argv[1:]
    if said in (["-h"], ["--help"]):
        print(HELP)
        return 0
    only = said[said.index("--only") + 1:] if "--only" in said else None
    said = said[:said.index("--only")] if "--only" in said else said
    if not said or only == [] or any(x.startswith("-") for x in said) or len(said) > (2 if said[0] not in ("main",) else 1) or said[0] == "show" and only:
        common.refuse(f"kit walk does not know {' '.join(argv[1:]) or 'what to walk'}", HOW, 2)
    if said[0] == "show":
        return _show(*said[1:])
    if said[0] == "main":
        top, out = common.project(), common.work() / "app"
    else:
        job = shared.need(said[0])
        if not job["tree"]:
            common.refuse(f"{said[0]} has no folder of its own now ({job['state']})", "kit walk main, once it is merged")
        top, out = walk.Path(job["tree"]), shared.folder(said[0])
    place = walk.Place(top, common.desk(top) / ".kit" / "app.json", common.work() / "app" / "here.json", out, walk.turns_folder(), said[0], said[0] == "main")
    try:
        return walk.do(place, said[1] if len(said) > 1 else None, only or ())
    except walk.Wrong as e:
        common.refuse(e.why, e.fix)


def _show(which=None):
    main_ = common.work() / "app"
    if which == "main":
        return walk.show(main_)
    if which and state.of(which):
        return walk.show(shared.folder(which))
    if which:
        if not (found := walk.covering(main_, which)):
            common.refuse(f"no job {which}, and no walk of main holds such a commit", HOW)
        walk.say(found)
        return walk.EXITS[found["verdict"]]
    last = sorted((v for p in common.work().glob("*/walk.json") if (v := walk.walk_copy.read(p))), key=lambda v: v["at"], reverse=True)
    print("\n".join(walk.line(v) for v in last[:10]) or "walk: nothing walked yet")
    return 0

