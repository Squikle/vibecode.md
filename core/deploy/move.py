"""`kit move <project>`: one command from the older kit to this one. `--dry-run` says what the owner loses, what is carried over
and what stays. The move itself stops at the first thing that is wrong and says where the project stands; the same command
goes on from there."""
import contextlib
import datetime
import io
import json
import os
import re
import sys
import tempfile
from pathlib import Path

import common
from deploy import deploy, look, older, remove
from deploy.look import KIT, ask

NAMES = {"pi": "pi", "claude": "Claude Code", "opencode": "OpenCode"}


def move(project, dry=False, leave=False):
    top = deploy.enter(project)
    if look.is_kit(top):
        common.refuse(f"{top} is the kit itself", "name another project", 2)
    if older.stands(top):
        chats, seat = _chats(top)
        remove._idle(top)
        plan = older.plan(top)
        kit, _, _, files = look.source(None)
        deploy.before_first(top, kit, files, plan.drop)
        _show(plan, chats, seat)
        if dry:
            print(f"\nNothing was changed. To do it: {_call('move', top)}" + " --leave-chats" * (seat != "opencode"))
            return 0
        if seat != "opencode" and not leave:
            common.refuse(f"this project was worked on in {NAMES[seat]}, and the new kit works in OpenCode only",
                          f"if that is right for you: {_call('move', top)} --leave-chats")
        print()
        older.take_out(plan)
    elif dry:
        print(f"No older kit in {top.name}. The move would " + (
            "test the project and turn the new kit on" if look.committed(top) else "put the new kit in, test the project and turn it on"))
        return 0
    return _in(top)


def _in(top):
    if not look.committed(top) or look.unsaved(top, look.in_head(top), look.compare(top, look.committed(top))[1]):
        print("2/5 Putting the new kit in, up to 2 minutes.", flush=True)
        code, said = _quietly(deploy.deploy, top)
        if code:
            back = None
            if not look.committed(top):  # what it had written goes again, else git would not revert over it
                _quietly(remove.remove, top, "HEAD")
                back = f'git -C "{top.as_posix()}" revert --no-edit ' + ask(top, "log", "-1", "--format=%h", "--diff-filter=D", "--", older.RECORD)
            guards = "guard not loaded" in said
            return _stop(top, "OpenCode runs, and has not taken up the new guards" if guards else said,
                         "the new kit is in, and does nothing by itself yet" if look.committed(top) else
                         "the older kit is out and the new one is not in. Your own files are as they were",
                         "close OpenCode, then " * guards, back)
    print("3/5 Checking it.", flush=True)
    code, said = _quietly(look.status, top)
    if code:
        return _stop(top, said, "the new kit is in, and does nothing by itself yet")
    parts = (common.read(top / ".kit/ci.json") or {}).get("parts")
    if parts:
        print(f"4/5 Running your tests ({', '.join(str(part.get('name')) for part in parts)}). This takes as long as they take.", flush=True)
        done = common.run(_kit(top, "gate", "run", "main"), 7200, cwd=top)
        if done.returncode:
            lines = [line for line in (done.stdout + done.stderr).splitlines() if line.strip()]
            return _stop(top, "your tests are not green: " + (lines[-1] if lines else f"exit {done.returncode}"),
                         "the new kit is in, and does nothing by itself yet", "repair the tests, then ")
    else:
        print("4/5 No tests: the project names none. Tell the coordinator how it is tested; until then no work gets into main.")
    print("5/5 Turning it on.", flush=True)
    done = common.run(_kit(top, "tick", "mode", "all", "live"), 300, cwd=top)
    if done.returncode:
        return _stop(top, (done.stderr or done.stdout).strip(), "the new kit is in and tested, and does nothing by itself yet")
    _list(top)
    print(f"\nDone: {top.name} works with the new kit{'' if parts else ', without tests so far'}.\n"
          "It is the same project, with its files and its history. Only the chat is new: ask it \"where were we?\".\n"
          "To open it, type vibecode in this folder.")
    return 0


def _list(top):
    """Into the list of projects that `vibecode` offers from any folder. A copy among the temporary files is no project."""
    if Path(tempfile.gettempdir()).resolve() in top.parents:
        return
    there = common.HERE.parent / "skills/vibecode/scripts"
    if (there / "projects.py").is_file():
        common.run([sys.executable, "-I", "-X", "utf8", "-c", "import sys; sys.path.insert(0, sys.argv[1]); import projects; "
                    "projects.remember(sys.argv[2])", there, top], 60)


def _stop(top, why, state, first="", back=None):
    print(f"\nSTOPPED: {' '.join(why.split())}\nWhere {top.name} stands: {state}.\nTo go on: {first}{_call('move', top)}\n"
          f"To go back: {back or _call('deploy', top) + ' --remove'}", file=sys.stderr)
    return 1


def _quietly(act, *args):
    """(exit code, what it printed): its lines are for who works on the kit."""
    said = io.StringIO()
    try:
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
            code = act(*args)
    except common.Refused as e:
        if git := re.match(r"(?s)git ([a-z-]+) .*?: (.+)", e.why):  # its own words, without a call and warnings that name every file
            lines = [line for line in git[2].splitlines() if line.strip() and not line.startswith("warning: ")]
            return e.code, f"git {git[1]} said: {' '.join(lines[-5:] or [git[2]])}"
        return e.code, f"{e.why}. What helps: {e.fix}"
    return code, said.getvalue()


def _kit(top, *args):
    return [sys.executable, "-I", "-X", "utf8", top / KIT / "kit.py", *args]


def _call(word, top):
    return f'{look.CALL}"{common.HERE / "kit.py"}" {word} "{top}"'


# What the owner reads first

def _chats(top):
    """({tool: (how many, the time of the newest)}, the tool this project was worked on in)."""
    home, path = Path.home(), str(top)
    pi = Path(os.environ.get("PI_CODING_AGENT_DIR") or home / ".pi/agent") / "sessions" / (
        "--" + re.sub(r"[/\\:]", "-", path.lstrip("/\\")) + "--")
    claude = Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude") / "projects" / re.sub(r"[^A-Za-z0-9]", "-", path)
    found = {"pi": [at.stat().st_mtime for at in pi.glob("*.jsonl")],
             "claude": [at.stat().st_mtime for at in claude.glob("*.jsonl") if _typed(at)], "opencode": []}
    with contextlib.suppress(common.Refused):
        found["opencode"] = common.engine().chat_times()
    chats = {tool: (len(times), max(times)) for tool, times in found.items() if times}
    seat = common.read(common.work() / "seat.json") or {}
    if isinstance(seat, dict) and seat.get("env") in NAMES:
        return chats, seat["env"]
    return chats, max(chats, key=lambda tool: chats[tool][1], default="opencode")


def _typed(at):
    """Did a person open this chat of Claude Code? Other programs, OpenCode among them, leave files there too."""
    with open(at, "rb") as file:
        return re.search(rb'"entrypoint":\s*"cli"', file.read(20000)) is not None


def _show(plan, chats, seat):
    if seat != "opencode":
        print(f"This project was worked on in {NAMES[seat]}. The new kit works in OpenCode only: from now on you open it there.\n")
    print(f"{plan.top.name}: from the older kit to the new one\n\nWHAT YOU LOSE")
    for tool, (many, last) in chats.items():
        when = datetime.date.fromtimestamp(last).isoformat()
        print(f"- {many} chat{'s' * (many > 1)} in {NAMES[tool]}, the newest of {when}: they stay "
              + ("in OpenCode's list, but the work goes on in a new coordinator chat" if tool == "opencode" else
                 f"on this computer, and {NAMES[tool]} still opens them, but the work goes on in a new chat in OpenCode"))
    for title, rows in (("", plan.lost), ("CARRIED OVER", plan.carried), ("STAYS AS IT IS", plan.stays)):
        print(*([f"\n{title}"] if title else []), *(f"- {row}" for row in rows), sep="\n")
    print(f"\n{len(plan.drop)} files of the older kit go. Each file as it was stays in git: git show {remove.START}:<file>")
