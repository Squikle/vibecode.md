"""What the machine says: the owner's programs, the day of what was set aside, the disk, which Python is found first, and the other
machines that run tests."""
import re
import shutil
from pathlib import Path

import common
from tick import facts
from watch import noted
from watch.eyes import Unknown, gate

DISK_GB, AGAIN_GB = 20, 22  # below the first no job starts (`tick/rules/open.py`); told anew only once it was over the second
NAMES = ("python", "python3")
ASK_S, ANSWER_S = 3600, 10
STUB = "Python was not found"
SLOW = f"it gives no answer in {ANSWER_S} s"
HOST_ASK_S, HOST_ANSWER_S = 30 * 60, 20
HOST_S, HOST_GB = 3 * 3600, 3  # a closed lid is normal, hours are not; a test run fails with less than that


def asked(w):
    if w.unread:
        raise RuntimeError(f"{w.unread}. Until it is mended, the last that could be read holds")
    return []


def programs(w):
    out = []
    for p in w.said["programs"]:
        key, beat = f"program-{p['name']}", mtime(Path(p["file"]))
        began = beat or facts.seconds(p["at"])
        if began > w.now:  # written before the clock was set back
            began = w.first(f"beat-{p['name']}", str(began))["at"]
        mark, old = str(int(began)), w.was.get(key)
        stopped_before = bool(old) and old["mark"] == mark  # a sleep of the machine does not start it again
        if stopped_before or w.now - max(began, w.awake) > noted.limit(p["every"]) * 60:
            when = f"it has not written its file since {w.clock(began)}" if beat else f"watched since {w.clock(began)}, it has never written its file"
            out.append({"key": key, "since": began, "mark": mark, "tell": True,
                        "what": f"the owner's program {p['name']} stopped: {when}, and it should every {p['every']} min ({p['file']})"
                                + (f". To start it: {p['how']}" if p.get("how") else "")})
    return out


def later(w):
    return [{"key": x["key"], "since": facts.seconds(x["until"]), "mark": x["until"].replace(":", ""), "tell": True,
             "what": f"it was set aside until {x['until'][:10]}, now it is due: {x['what']}. Done: kit watch done {x['key']}"}
            for x in w.said["later"] if facts.seconds(x["until"]) <= w.now]


def disk(w):
    free = facts.free_gb()
    if free >= (AGAIN_GB if "disk" in w.was else DISK_GB):
        return []
    return [{"key": "disk", "since": w.first("disk")["at"], "mark": "-", "tell": True,
             "what": f"the disk is nearly full, {free:.0f} GB are free: below {DISK_GB} GB no job starts, and test runs fail"}]


def python(w):
    """A system update may put a stub of its store before the real Python: then every bare `python` of the project fails. Asked when
    another file is found first, else once an hour."""
    out = []
    for name in NAMES:
        if not (first := shutil.which(name)):
            continue
        seen = w.first(f"python-{name}", first)
        if w.now - seen.get("asked", 0) >= ASK_S:
            if (fault := _fault(first)) == SLOW and not seen.get("slow"):  # a busy machine is no stub: asked again at the next look
                seen["slow"] = True
            else:
                seen.update(asked=w.now, said=fault, slow=False)
        if seen.get("said"):
            out.append({"key": f"python-{name}", "since": seen["at"], "mark": "-", "tell": True,
                        "what": f"the first `{name}` on the PATH does not run: {first}: {seen['said']}. Take it away (on Windows: Settings, App "
                                f"execution aliases) or put the folder of the real one first; `{'where.exe' if common.WIN else 'which -a'} {name}` shows the order"})
    return out


def _fault(first):
    """Why that is no Python, or ""."""
    try:
        got = common.run([first, "--version"], ANSWER_S)
    except OSError as e:
        return f"it gives no answer ({type(e).__name__})"
    if got.returncode == 124:
        return SLOW
    said = " ".join(f"{got.stdout} {got.stderr}".split())
    return f"it says {said[:120]!r}, exit {got.returncode}" if got.returncode or STUB in said else ""


def hosts(w):
    """The other machines that the tests run on (this machine's own settings of the gate): a run says so itself when it cannot reach one, this before
    one starts."""
    there, core = gate("hosts", "gate_core")
    out = []
    for host in there.hosts(common.read(core.machine_file()) or {}):
        name = host["name"]
        key, seen = f"host-{name}", w.first(f"host-{name}")
        if w.now - seen.get("asked", 0) >= HOST_ASK_S:
            got = common.run(there.ssh(host, "look"), HOST_ANSWER_S)
            free = re.search(r"^free_kb=(\d+)", got.stdout or "", re.M)
            seen.update(asked=w.now, answers=got.returncode not in (124, 255), gb=int(free[1]) / 2 ** 20 if free else None)
            if seen["answers"]:
                seen["heard"] = w.now
        since = seen.get("heard", seen["at"])
        if not seen["answers"] and (key in w.was or w.now - max(since, w.awake) >= HOST_S):
            out.append({"key": key, "since": since, "mark": str(int(since)), "tell": True,
                        "what": f"the test machine {name} does not answer since {w.clock(since)}: no test part runs there. Wake it, or let it sleep"})
        if seen["gb"] is not None and seen["gb"] < HOST_GB:
            out.append({"key": f"host-disk-{name}", "since": w.first(f"host-disk-{name}")["at"], "mark": "-", "tell": True,
                        "what": f"the disk of the test machine {name} is nearly full, {seen['gb']:.1f} GB are free: test runs fail there"})
    return out


def walls(w):
    """Did `/audit security` look at this OpenCode with this vibecode? After an update a guard may stand there loaded and blind, and only a
    refused call shows that. For the page alone: the owner decides whether it is looked at."""
    if not w.b.engine or not (kit := common.read(common.HERE / "manifest.json")):  # the kit's own repository has no copy, and no such command
        return []
    if not (version := w.b.engine.version(ANSWER_S)):
        raise Unknown("OpenCode does not say its version")
    name = f"opencode-{version}-vibecode-{kit['from'][:7]}"
    said = re.search(r"(?m)^[#*`\s]*(holds|stop)\b", common.read(common.work() / "security" / f"{name}.md") or "")  # a title may stand above it
    if said and said[1] == "holds":
        return []
    return [{"key": "walls", "since": w.first("walls", name)["at"], "mark": name, "tell": False, "what": f"OpenCode {version} with this vibecode: " + (
        f"its walls do not hold, see .work/security/{name}.md" if said else "walls not checked yet. /audit security")}]


def mtime(path):
    """When it was last written, 0: it is not there."""
    try:
        return path.stat().st_mtime
    except OSError:
        return 0
