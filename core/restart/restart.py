"""`kit restart`. The shell that asks hangs on OpenCode and ends with it, so a process outside waits, restarts and tells the cut ones.
Each step stands in `.work/kit/restart.json` before it is done: whatever kills this, `kit restart` goes on from there."""
import contextlib
import os
import subprocess
import sys
import time
from datetime import datetime
from itertools import groupby

import common
from engine import said as quotes

UP_S, TAKEN_S = 120, 90  # for the server to answer; for OpenCode to take up a cut turn by itself, which it does in 2 to 7 s
UNDONE = ("cutting", "telling", "failed")
BACK = "OpenCode restarted at {at}. "
CUT = "It cut {what}. "
REST = "The shell is gone, but a program that it had started may still run: look for it, and end it if it is yours. "
ON = "Look what of it is done, start again only what you still need, then go on where you stood."


def _tool():
    if common.settings()["engine"] != "opencode":
        common.refuse("only OpenCode can be restarted", 'the setting "engine" of .kit/kit.json names another tool', 2)
    from restart import tool
    return tool


def _file(name="restart.json"):
    return common.work() / "kit" / name


def _clock(seconds):
    return datetime.fromtimestamp(seconds).strftime("%H:%M")


def lines(cut, me=None):
    """What a restart cuts, project by project."""
    if cut is None:
        return ["what it cuts is not known: OpenCode does not answer"]
    out = [f"cuts {sum(bool(x['works']) for x in cut)} at work and {sum(len(x['jobs']) for x in cut)} in the background"]
    for project, some in groupby(sorted(cut, key=lambda x: x["project"]), key=lambda x: x["project"]):
        out.append(f"{project}:")
        for x in some:
            what = [f"at work: {x['works']}"] * bool(x["works"] and x["id"] != me) + [f"in the background: {job}" for job in x["jobs"]]
            out.append(f"  {x['role']} \"{x['title']}\" ({x['id']}){', this chat' * (x['id'] == me)}{': ' * bool(what)}{'; '.join(what)}")
    return out


def ask(minutes, words=None, dry=False, off=False, tool=None):
    tool, me = tool or _tool(), os.environ.get("OPENCODE_SESSION_ID")
    if me and (role := tool.role(me)) != "coordinator":
        common.refuse(f"`kit restart` is the coordinator's, and this is {role or 'a chat nobody knows'}: it cuts every agent on this machine", "say in your report why it is needed")
    if off:
        with common.lock("restart-stage"):  # so the cut does not begin between the look and the word
            if (was := common.read(_file()) or {"stage": "none"})["stage"] != "asked":
                common.refuse("too late: the restart has begun to cut" if was["stage"] in UNDONE else "no restart waits, so there is none to call off", "nothing to do")
            common.write(_file(), {**was, "stage": "off"})
        print(f"called off: the restart of {was['at']}. Nothing was cut")
        return 0
    if not dry and not words:
        common.refuse("a restart cuts every agent on this machine, so it needs the owner's words", '--words "<their words>"; what it would cut: kit restart --dry', 2)
    if not (server := tool.server() or _until(tool.server, 5)):
        why, fix = ("it runs and is slow or hangs", "wait and try again; to end it is the owner's") if tool.lives() else (
            "none runs", "`opencode service start` starts one. One started by `opencode serve` is restarted where it was started: a service would be a second one beside it")
        common.refuse(f"OpenCode's background server does not answer: {why}", fix, 2)
    try:
        cut = tool.cut()
    except common.Refused as e:
        cut = None
        print(e)
    print("\n".join(lines(cut, me)))
    if dry:
        return 0
    found = common.engine().owner_said(words, days=1) or common.refuse(
        f"the owner did not write {words!r} in a chat of this project in the last day", "quote one message letter by letter, or ask them")
    if common.locked("restart"):
        raise common.Held("a restart is under way", f"wait for its message; {_file('restart.log')}", 3)
    was = common.read(_file())
    if was and was["stage"] in UNDONE and server != was["server"]:  # does the old one still run, then nothing was cut: a new one, with its own minutes
        print(f"the restart of {was['at']} was not finished: this finishes it and tells those it cut. For one more, ask again after its message")
    elif was and was["stage"] in ("done", "off") and was["said"] >= found["at"]:
        common.refuse(f"these words are of {found['at']}, and the restart of {was['at']} was for them", "one yes is one restart: ask again")
    else:
        go = time.time() + minutes * 60
        common.write(_file(), {"stage": "asked", "at": datetime.now().isoformat(timespec="seconds"), "go": go, "by": me, "words": words, "said": found["at"],
                               "server": server, "since": time.time() * 1000, "cut": cut, "told": {}})
        print(f"restarts at {_clock(go)}; who does not go on by themselves is told")
    print(f'the owner, {found["at"]}: "{quotes.shown(common.engine(), found)}"')
    common.detach([*common.kit_cmd(), "restart", "--job"], cwd=common.home(), log=_file("restart.log"))
    return 0


def _until(true, seconds):
    end = time.monotonic() + seconds
    while True:
        got = None
        with contextlib.suppress(common.Refused, OSError):  # a look that fails is a "not yet": a file is half written, OpenCode is being replaced
            got = true()
        if got or time.monotonic() >= end:
            return got
        time.sleep(1)


def job(tool=None):
    """Runs outside OpenCode. Killed at any point it can run again: nothing is cut twice and nobody is told twice."""
    try:
        return _job(tool or _tool())
    except common.Held:
        raise
    except Exception as e:  # nobody sees this process end
        _screen(f"`kit restart` stopped half-way: {e}\n\nDoes OpenCode run (opencode service status)? Then, in the coordinator's chat: \"restart OpenCode\". That finishes it.")
        raise


def _job(tool):
    with common.lock("restart", wait=0):
        def keep(**new):
            it.update(new)
            common.write(_file(), it)

        def up():  # another server than the one that was to go
            return tool.server() not in (None, it["server"]) and tool.answers()
        while (it := common.read(_file())) and it["stage"] == "asked" and (left := it["go"] - time.time()) > 0:
            time.sleep(min(left, 5))
        with common.lock("restart-stage"):
            it = common.read(_file())
            if not it or it["stage"] in ("done", "not cut", "off"):
                return 0
            if it["stage"] == "asked":
                keep(stage="cutting", since=time.time() * 1000)
        said = ""
        if _until(tool.server, 10) == it["server"]:  # a busy one misses a look; else it is gone already: this job was killed after the cut, or somebody was faster
            with contextlib.suppress(common.Refused):
                it["cut"] = tool.cut()  # as it is now, not when it was asked
            keep(since=time.time() * 1000)
            said = tool.restart()
        if not _until(up, UP_S):
            said += "\n" + tool.start()  # once; then it is the owner's
            if not _until(up, UP_S):
                runs = (tool.lives() or _until(tool.server, 10)) == it["server"]  # by its process: one that hangs was not cut either
                keep(stage="not cut" if runs else "failed")  # not cut: to ask again is a new restart, with its own minutes
                return _failed(it, said.strip(), runs, tool)
        keep(stage="telling", back=it.get("back") or time.time())
        if unheard := _tell(it, keep, tool):
            keep(stage="failed")  # so the same command tells those who are left
            _screen(unheard + "\n\nNobody in OpenCode could be told this. `kit status` says what stands in the way. Then, in the coordinator's chat: \"restart OpenCode\". That tells those who are left.")
            return 1
        keep(stage="done")
        _file("restart-failed.txt").unlink(missing_ok=True)
    return 0


def _tell(it, keep, tool):
    """Waits until nothing of what was cut hangs any more. OpenCode takes up a cut turn by itself and says why; it does not wake a
    session that waits for a command in the background. Those are told, and a turn that nobody took up. Returns the summary when
    nobody got it."""
    at, end, key = _clock(it["back"]), time.monotonic() + TAKEN_S, f"restart {it['at']}"
    lost, mine = {}, ""  # `lost` is not in the record: a second run tries them again
    open_ = [x for x in it["cut"] or [] if x["id"] not in it["told"]]
    while open_:
        late = time.monotonic() > end
        for x in list(open_):
            try:
                went, cut = tool.went_on(x["id"], it["since"], x["works"]), tool.hit(x["id"], x["calls"], late)
                # One text whether it went on or not: a second run may find it otherwise, and the same key takes no other text.
                text = CUT.format(what=", ".join(cut or ["your turn"])) + REST * bool(cut) + ON
                if x["id"] == it["by"]:
                    if cut is None:
                        continue
                    mine, fate = text * bool(cut), None
                elif x["closed"]:
                    fate = "closed, not told"
                elif x.get("stopped"):  # a message would wake it
                    fate = "stopped by the owner, not told"
                elif not late and (cut is None or x["works"] and not went):
                    continue
                elif not cut and (went or not x["works"]):
                    fate = "went on by itself" if went else "its command had ended before"
                else:
                    told = tool.tell(x["id"], BACK.format(at=at) + text, key)
                    fate = "gone" if not told else "went on by itself, told what may still run" if went else "told"
            except common.Refused as e:  # just after a start a guard may not stand yet
                if not late:
                    continue
                lost[x["id"]] = f"NOT TOLD: {e.why}"
            else:
                if fate:
                    keep(told={**it["told"], x["id"]: fate})
            open_.remove(x)
        time.sleep(bool(open_))
    fates = {**it["told"], **lost}
    text = "\n".join([BACK.format(at=at) + f"Cut besides you: {'not known, OpenCode did not answer' if it['cut'] is None else len(fates)}. A program that a cut command had started may still run, with nobody who hears it.", *(
        f"- {x['project']}: {x['role']} \"{x['title']}\" ({x['id']}): {fates[x['id']]}" for x in it["cut"] or [] if x["id"] in fates), *[mine] * bool(mine)])
    print(text)
    if it["by"] and not _until(lambda: _reach(tool, it["by"], text, " without ".join([key, *lost])), 30) or lost and not it["by"]:
        return text


def _reach(tool, sid, text, key):
    try:
        return tool.tell(sid, text, key) is not None
    except common.Refused as e:
        print(e)


def _failed(it, said, runs, tool):
    """Tried twice, never again. OpenCode is down, so no chat can say it: the file opens on the owner's screen."""
    said = "\n".join(line for line in said.splitlines() if line.strip(" {}") and not line.startswith((" ", "}")))  # no list of its own code
    how, do = ("runs again after a restart and does not answer yet", "1. Wait some minutes. `opencode service start` or a new window would end it, with all that it has taken up: only when it stays so, that is right.") if tool.lives() else (
        "does not come up again after a restart", "1. In a terminal: opencode service start")
    text = "\n".join([f"OpenCode {'was not restarted, it runs on as before' if runs else how} ({datetime.now():%Y-%m-%d %H:%M}).", "",
                      f"What it said: {said or 'nothing'}", "", *([] if runs else [do,
                      "2. Then, in the coordinator's chat: \"restart OpenCode\". That restarts nothing, it tells those who still wait.", "", "Cut:", *lines(it["cut"])])])
    if runs and it["by"] and _reach(tool, it["by"], text, f"restart {it['at']} failed"):
        common.write(_file("restart-failed.txt"), text + "\n")
        return 1
    _screen(text)
    return 1


def _screen(text):
    print(text)
    common.write(_file("restart-failed.txt"), text + "\n")
    show(_file("restart-failed.txt"))


def show(path):
    """Opens a text on the owner's screen."""
    with contextlib.suppress(OSError):
        if common.WIN:
            os.startfile(path)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
