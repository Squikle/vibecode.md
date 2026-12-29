"""One look of the watch: every check once, what each found, and `.work/kit/watch.json` for the page.

A check gives findings: {"key", "what", "since" (seconds), "mark", "tell"}. `key` stays the same while the thing stands and begins
with one of the check's words in `CHECKS`; a new `mark` is a new case of it, told anew. `tell`: the coordinator is to hear it; else only
the page has it. `told`: when another rule told it, so it is not new. A check that fails leaves the others alone, and what it found before still stands: not known is no alarm and no end. But
one that cannot tell for an hour on end says so: else a lock file that git left behind would keep it silent for ever."""
import time

import common
from owed import look as owed
from tick import facts
from watch import locks, machine, noted, outside, stands, tree
from watch.eyes import Unknown, Watch

BLIND_S = 4 * 60  # one failed look is nothing; the next one failed too: it is said
BLIND_KEPT_S = 3600  # so a git that fails every other time is said once
UNSURE_S = 3600
CHECKS = (
    (machine.asked, "what it was asked to watch", ("asked-",)),
    (machine.programs, "the owner's programs", ("program-",)), (machine.later, "what was set aside", ("later-",)),
    (machine.disk, "the disk", ("disk",)), (machine.python, "Python on the PATH", ("python-",)),
    (machine.walls, "the walls of this OpenCode", ("walls",)),
    (machine.hosts, "the other test machines", ("host-",)), (outside.pulls, "the open pull requests", ("pull-",)),
    (locks.holds, "the locks", ("lock-", "slot-")), (locks.waits, "the test parts that wait", ("wait-", "stuck-")),
    (locks.dead, "the test runs", ("gate-",)), (stands.no_merge, "the merges", ("no-merge",)),
    (stands.idle_slot, "the free places", ("idle-slot",)), (stands.chats, "the agents at work", ("chat-",)),
    (stands.stopped, "what was stopped", ("stopped-", "main-red", "held-")),
    (stands.behind, "what follows main", ("app-failed", "notes-")),
    (tree.changed, "the main folder", ("changed-",)), (tree.changed_hidden, "the hidden folder", (tree.HIDDEN,)),
    (owed.look, "what the owner is owed", ("owed-",)))


def look(b, now):
    """The findings, each with `quiet`: the entry that keeps it quiet, or None, and `awake` (`eyes.Watch`). Writes the page's file and its own memory."""
    kit = common.work() / "kit"
    try:
        memory = common.read(kit / "watch-seen.json") or {}
    except common.Refused:  # only what it said already is in there: each finding is told once more
        memory = {}
    w, found, blind, unsure = Watch(b, now, memory, machine.mtime(kit / "watch-seen.json")), [], {}, {}
    for check, name, words in CHECKS:
        fault = None if w.back else (memory.get("blind") or {}).get(words[0])
        try:
            found += check(w)
        except Exception as e:
            found += [x for key, x in w.was.items() if key.startswith(words)]
            w.seen.update({key: x for key, x in w.old.items() if key.startswith(words)})
            if isinstance(e, Unknown):
                since = unsure[words[0]] = not w.back and (memory.get("unsure") or {}).get(words[0]) or now
                if now - max(since, w.awake) >= UNSURE_S:
                    fault = {"at": since, "last": now, "why": str(e), "ends": True}  # it is over with the first look that can tell
            else:
                fault = {"at": fault["at"] if fault else now, "last": now, "why": " ".join(str(e).split())[:200] or type(e).__name__}
        if fault and now - fault["last"] < BLIND_KEPT_S:
            if not fault.get("ends"):
                blind[words[0]] = fault
            found.append({"key": f"blind-{words[0].strip('-')}", "since": fault["at"], "mark": "-", "tell": fault["last"] - fault["at"] >= BLIND_S,
                          "what": f"the watch cannot look at {name}: {fault['why']}"})
    common.write(kit / "watch-seen.json", {"awake": w.awake, "seen": w.seen, "found": found, "blind": blind, "unsure": unsure, "said": w.said})
    out = [{**x, "quiet": noted.hushed(w.said, x["key"], now), "awake": w.awake} for x in found]
    common.write(kit / "watch.json", [
        {"key": x["key"], "what": x["what"], "since": facts.iso(x["since"]), "quiet_until": (x["quiet"] or {}).get("until"),
         "why": (x["quiet"] or {}).get("why")} for x in out])  # at every look: the file's age says when somebody last looked
    return out


def shown():
    """(what the last look found, how many minutes ago that was, or None: never)"""
    path = common.work() / "kit" / "watch.json"
    found = common.read(path)
    return found or [], None if found is None else int((time.time() - path.stat().st_mtime) // 60)
