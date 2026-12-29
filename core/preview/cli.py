"""`kit preview`: work that is not merged, in the browser. All of it is in `preview.py`; here is only where this kit keeps things."""
import contextlib
import json

import common
from branch import shared, state
from preview import preview
from walk import walk

HOW = "kit preview on | <job> | off | status [--json]"
HELP = f"""{HOW}
Opens work that is not merged yet in the browser, on a second copy of the app, by `second` in `.kit/app.json`. The owner's app and its data stay as they are, unless the copy has the address of a server of theirs written into it.

  on      all open jobs together. One that does not fit with the others is left out, and named with the file
  <job>   this job alone, as it would be once merged
  off     ends it, and returns when it is gone
  status  the address, what is in, what was left out, what moved since
  --json  the same as data

`on` and `<job>` answer at once with "starting"; `status` tells the address once it is there. Only commits count. One preview at a time: another one takes
its place once it answers. Opened again it is the same copy, or a new one when something moved. It ends by itself {preview.LIFE_S / 3600:g} hours after it was last opened.

Exit 0: done, or on its way. 1: refused, did not start, or did not go. 3: not now, run it again."""
OVER = ("merged", "closed")


def main(argv):
    said = [x for x in argv[1:] if x != "--json"]
    if said in (["-h"], ["--help"]):
        print(HELP)
        return 0
    if said == ["--keep"]:  # the program behind it, started by `_keeper`
        return preview.keep(_place())
    if len(said) != 1 or said[0].startswith("-"):
        common.refuse(f"kit preview does not know {' '.join(argv[1:]) or 'what to open'}", HOW, 2)
    try:
        return _do(said[0], "--json" in argv)
    except preview.Wrong as e:
        common.refuse(e.why, e.fix)
    except preview.NotNow as e:
        common.refuse(str(e), "run it again in a moment", 3)


def _do(what, data):
    place = _place()
    if what == "off":
        left = preview.off(place)
        got = {"state": "off", **({"left": left} if left else {})}
        print(json.dumps(got, ensure_ascii=False) if data else f"preview: it did not go: {left}" if left else "preview: off, nothing of it runs")
        return int(bool(left))
    if what == "status":
        got = preview.status(place)
    else:
        got = preview.press(place, None if what == "on" else _job(what))
    print(json.dumps(got, ensure_ascii=False) if data else preview.text(got))
    if not data and got["state"] == "starting":
        print("  `kit preview status` tells the address once it is there")
    return int(got["state"] == "failed")


def _job(name):
    job = shared.need(name)
    if common.OF:
        common.refuse(f"{name} changes {common.OF}, not the app", "kit batch lists the open ones; kit preview <one that changes the app>")
    if job["below"] in OVER:
        common.refuse(f"{name} is {job['below']}, so it is no open work", "look at your own app" if job["below"] == "merged" else "kit batch lists the open ones")
    if not job["tree"] or not job["head"] or shared.in_main(job["head"]):
        common.refuse(f"{name} has no commit yet that main lacks, so there is nothing to see", "open it after its first commit")
    return name


def _jobs():
    """The open jobs with a commit. One of vibecode's own changes the kit, not the app."""
    return [{"id": b["id"], "commit": b["head"]} for b in state.batches() if b["tree"] and b["head"] and b["below"] not in OVER and not (b["batch"] or {}).get("of")]


def _settings(job=None, tree=None):
    """The app.json for the checkout `tree`, or for the job's own folder, as `kit walk` takes it; where that has none, main's."""
    tree = tree or job and (state.of(job) or {}).get("tree")
    at = common.desk(tree) / ".kit" / "app.json" if tree else None
    return at if at and at.is_file() else common.home() / ".kit" / "app.json"


def _place():
    return preview.Place(common.project(), common.work() / "preview", walk.walk_copy.folder(), _settings, common.work() / "app" / "here.json", _jobs,
                         [(x, common.main_tree() / x) for x in common.settings()["links"]], shared.link, _keeper, walk.IDLE)


def _keeper():
    log = common.work() / "preview" / "logs" / "keeper.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):  # Windows keeps one that is open
        log.unlink(missing_ok=True)
    common.detach([*common.kit_cmd(), "preview", "--keep"], cwd=common.home(), log=log)
