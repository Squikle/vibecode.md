"""Once, not twice: what a project that made its agents itself already does by the clock, by a git hook or by a plug-in, and the new kit
does too. Each such thing has a row here that says who does it from the move on, or that it ends. What is in no row stops the move until the owner says
`--off` or `--keep`. A row switches something off only when the new kit has the part that does it, and only as the new kit is turned on.
`.work/kit/once.json` keeps each old value, written down before it is changed, so `back` finds it also after a run that was cut off."""
import html
import json
import os
import re
import subprocess
from pathlib import Path

import common
from deploy import look

SWITCHES = "ci/machines.json"  # in `.work`: what the project's own hooks do on this computer
NIGHTLY, JOBS, HOOK = "tools/ci/nightly.py", "tools/jobs/jobs.py", "tools/vault/hook.py"
KITS_JOBS = ("role-telemetry", "coord-audit", "flow-mine", "watchdog")  # they watch the agents' own work, as the new kit does
PLUGS = {"spawn-gate.ts": ("guard/", "the new kit's guards say who may start whom"), "core-keep.ts": ("guard/", "the new roles' texts hold the coordinator's rules"),
         "alive-alarm.js": ("watch/", "the new kit's alarm.js tells the chat in a message of its own, for each program that you name to it: kit watch add")}
WARNS = ("relpath-guard.ts",)  # it only warns, and nothing of the new kit does the same
GUARD, PAGE = "vibecode-main-guard", "<!-- kit Now"  # in a text of the kit: a git hook that keeps `main`, the page of the owner
HOOKS = re.compile(rb"(?<![\w.-])tools/(?:kit|vault|preview|docs)/")  # the new kit's own, and three that it does not double or that ask `SWITCHES`

SCRIPT = re.compile(r"""(?<![^\s"'])(?:[A-Za-z]:)?[\w./-]*\w\.(?:py|[cm]?js|ts|ps1|sh|bat|cmd|rb)(?![^\s"'])""")  # a word of its own in a command


class Found:
    def __init__(self):
        self.off, self.stays, self.new, self.open = [], [], [], []  # [(what it is, why)]; the first are dicts that `_turn` knows


def look_at(top, has, plugs, off, keep):
    """`has(path)`: is this of the new kit there? `plugs`: the plug-ins that would stay."""
    out = Found()
    for thing in [*_timers(top), *_hooks(top), *({"kind": "plug-in", "name": name} for name in plugs)]:
        name = thing["name"]
        if thing.get("kits"):
            out.new.append((thing, "an earlier copy of the kit wrote it, and the new one's text takes its place"))
        elif name in keep:
            out.stays.append((thing, "you said so"))
        elif name in off and thing["kind"] != "hook":
            out.off.append((thing, "you said so"))
        elif row := _row(thing):
            part, why = row
            if part and not has(part):
                out.stays.append((thing, "the new kit has no part for it yet"))
            else:
                (out.off if part else out.stays).append((thing, why))
        else:
            out.open.append(thing)
    return out


def _row(thing):
    """(the part of the new kit that does it from now on, in words), ("", why it stays), or None: no row."""
    if thing["kind"] == "plug-in":
        return ("", "it only warns") if thing["name"] in WARNS else PLUGS.get(thing["name"])
    if thing["kind"] == "hook":
        return ("", "the new kit has nothing in its place") if thing["known"] else None
    if NIGHTLY in thing["said"]:
        return "kit.py", "it ends: the new kit has no run at night"
    if job := re.search(rf"/{re.escape(JOBS)}[\"']? run ([\w.-]+)\s*$", thing["said"]):
        if job[1] in KITS_JOBS:
            return "habits/", "`kit habits` does it"
        return "", f"a job of your own, and {JOBS}, which runs it, stays too"
    return None


def words(thing):
    return f"the {thing['kind']} \"{thing['name']}\"" if thing["kind"] != "plug-in" else f"the plug-in {thing['name']}"


def runs(one):
    """When a timer runs, and its script. Never its whole command or message: a password may stand there, and no pattern knows each form of one."""
    script = SCRIPT.search(one["said"])
    return f"{one['when']}, " * bool(one.get("when")) + ("sends a message" if one.get("message") else f"runs {script[0].rpartition('/')[2]}" if script else "runs a command")


def asks(some):
    return ("these work at this project too, and nobody has said what becomes of them: " + ", ".join(words(one) + (f" ({runs(one)}; the whole of it stands in {'OpenCode' if one['kind'] == 'timer' else 'the Task Scheduler'})" if one.get("said") else "") for one in some),
            'for each, as the owner says: --off "<name>" when the new kit or nobody is to do it, --keep "<name>" when it is to go on; '
            "a git hook is kept, or the owner switches it off by hand")


# What there is

def _folders(top):
    rows = common.git("worktree", "list", "--porcelain", cwd=top).splitlines()
    some = {*(row.partition(" ")[2] for row in rows if row.startswith("worktree ")), str(common.main_tree()), str(top)}
    return sorted({_flat(folder) for folder in some})


def _flat(text):
    return os.path.normcase(text).replace("\\", "/")


def _names(text, folders):
    return any(re.search(re.escape(folder) + r"(?![\w.-])", _flat(text)) for folder in folders)


def _timers(top):
    """Those of OpenCode that are on and of the computer's own clock, when they run something in this project or write to a chat of it."""
    folders, out = _folders(top), []
    for one in common.engine().timers():
        said, here = one["said"].replace("\\", "/"), _names(one["folder"], folders)
        loose = one["kind"] == "message" or not re.search(r"[A-Za-z]:/|(?<![\w.:/])/\w", said)  # no full path: it means the folder it runs in
        if not re.fullmatch(r"kit-tick [0-9a-f]{8}", one["name"]) and (_names(said, folders) or here and loose):
            out.append({"kind": "timer", "id": one["id"], "name": one["name"], "said": said, "when": one.get("when"), "message": one["kind"] == "message"})
    return out + [{**one, "said": one["said"].replace("\\", "/")} for one in tasks(common.run(["schtasks", "/Query", "/XML", "ONE"], 120).stdout if common.WIN else "") if _names(one["said"], folders)]


def tasks(text):
    """The tasks of Windows that are on, out of `schtasks /Query /XML ONE`: the same words in every language."""
    out = []
    for name, body in re.findall(r"<!-- \\(.*?) -->\s*(<Task .*?</Task>)", text, re.S):
        settings = re.search(r"<Settings>(.*?)</Settings>", body, re.S)
        if not (settings and "<Enabled>false</Enabled>" in settings[1]):
            said = " ".join(re.findall(r"<(?:Command|Arguments|WorkingDirectory)>(.*?)</", body, re.S))
            out.append({"kind": "task of Windows", "name": html.unescape(name), "said": html.unescape(said)})
    return out


def _hooks(top):
    some = [(at.name, at.read_bytes()) for at in look.hooks(top)]
    return [{"kind": "hook", "name": name, "known": bool(HOOKS.search(text)), "kits": GUARD.encode() in text and "." not in name} for name, text in some]


# Switching

def _at():
    return common.work() / "kit/once.json"


def begin(off, keep):
    """Before the move writes its commit. A run that goes on keeps what stands there."""
    said = common.read(_at()) or {"done": _texts()}
    common.write(_at(), {**said, **{key: sorted({*said.get(key, []), *some}) for key, some in (("off", off), ("keep", keep))}})


def _texts():
    """What the new kit writes its own text over, as it is now: `Now.md`, and a git hook that an earlier copy of the kit put there."""
    some = [(at, "the page", PAGE) for at in [common.work() / "vault/live/Now.md"] if at.is_file()]
    some += [(at, "the git hook", GUARD) for at in look.hooks(common.main_tree()) if not at.suffix and GUARD.encode() in at.read_bytes()]
    return [{"kind": "text", "name": f"{what} {at.name}", "at": str(at), "mark": mark, "mode": at.stat().st_mode, "was": at.read_bytes().decode("utf-8")} for at, what, mark in some]


def pending():
    return common.read(_at())


def switch(top):
    """What the new kit does from now on is switched off, in words. Refuses, and changes nothing, while a thing is in no row."""
    if not (said := pending()):
        return []
    has = lambda path: (top / look.KIT / path).exists()  # noqa: E731
    found = look_at(top, has, [], said["off"], said["keep"])
    if found.open:
        common.refuse(*asks(found.open))
    out = []
    changes = {}
    if has("app/") and (common.read(top / ".kit/app.json") or {}).get("follows") and (common.read(common.work() / SWITCHES) or {}).get("autodeploy"):
        changes["autodeploy"] = False
    if has("vault/") and (top / HOOK).is_file() and (common.read(common.work() / SWITCHES) or {}).get("vault") is not False:
        changes["vault"] = False
    if changes:
        _file(said, SWITCHES, changes)
        out.append(f"{', '.join(changes)} in .work/{SWITCHES}")
    for thing, _ in found.off:
        _write_down(said, thing)
        _turn(thing, False)
        out.append(words(thing))
    return out


def _write_down(said, one):
    if one not in said["done"]:
        said["done"].append(one)
        common.write(_at(), said)


def _file(said, path, new):
    """`new` into one file of `.work`, its old text written down first."""
    at = common.work() / path
    was = at.read_bytes().decode("utf-8") if at.is_file() else None
    text = json.loads(was.lstrip("﻿")) if was else {}
    now = json.dumps({**text, **new}, indent=2, ensure_ascii=False) + "\n"
    _write_down(said, {"kind": "file", "name": path, "was": was, "now": now, "new": new})
    _put(at, now)


def _put(at, text, mode=None):
    at.parent.mkdir(parents=True, exist_ok=True)
    new = at.with_name(at.name + ".new")
    new.write_bytes(text.encode("utf-8"))
    if mode:
        new.chmod(mode)
    common._again(lambda: new.replace(at), at)


def _turn(thing, on):
    """Is it as wanted? False: it is not there any more."""
    if thing["kind"] == "timer":
        return common.engine().timer_turn(thing["id"], on)
    done = common.run(["schtasks", "/Change", "/TN", "\\" + thing["name"].lstrip("\\"), "/ENABLE" if on else "/DISABLE"], 60)
    if done.returncode and not on:
        common.refuse(f"Windows did not switch off {words(thing)}: {(done.stderr or done.stdout).strip()}", "switch it off in the Task Scheduler of Windows, then run this again")
    return not done.returncode


def back(dry=False):
    """All of it on again, the last first; what it did, in words. A run that is cut off goes on with the rest."""
    if not (said := pending()):
        return []
    out = []
    while said["done"]:
        one = said["done"][-1] if not dry else said["done"].pop()
        if one["kind"] == "file":
            out.append(f".work/{one['name']}")
            if not dry:
                _file_back(one)
        elif one["kind"] == "text":
            at = Path(one["at"])
            here = at.read_bytes().decode("utf-8", "replace") if at.is_file() else None
            if here != one["was"] and (here is None or one["mark"] in here):  # else he wrote it anew since
                out.append(one["name"])
                if not dry:
                    _put(at, one["was"], one["mode"])
        else:
            there = dry or _turn(one, True)
            if not there:  # what it ran is known here alone
                common.write(gone := _at().with_name("once-gone.json"), [*(common.read(gone) or []), one])
            out.append(words(one) if there else f"{words(one)} is gone, so it stays off: {runs(one)}; the whole of it stands in {gone}")
        if not dry:
            said["done"].pop()
            common.write(_at(), said)
    if not dry:
        _at().unlink(missing_ok=True)
    return out


def _file_back(one):
    at = common.work() / one["name"]
    here = at.read_bytes().decode("utf-8") if at.is_file() else None
    if here in (one["now"], one["was"], None):
        if one["was"] is None:
            return at.unlink(missing_ok=True)
        return _put(at, one["was"])
    try:  # he changed it since: only what the move set goes back
        here, was = (json.loads((text or "{}").lstrip("﻿")) for text in (here, one["was"]))
    except ValueError:
        return print(f"left, no JSON any more: {at}. Before the move it said: {one['was']}")
    for key, value in one["new"].items():
        if here.get(key) == value:
            here.pop(key)
            here.update({key: was[key]} if key in was else {})
    _put(at, json.dumps(here, indent=2, ensure_ascii=False) + "\n")
