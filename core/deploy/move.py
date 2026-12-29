"""`kit move <project> --dry-run`: what the owner of a project with the older kit loses, what is to be carried over by hand and what stays. The
move itself goes by a page, `guide/move.md`: without `--dry-run` such a project is refused, as what
it carried over would land where the hidden folder never looks. `--undo` brings back what the real move of an earlier kit left half out."""
import contextlib
import datetime
import json
import os
import re
from pathlib import Path

import common
from deploy import back as way
from deploy import deploy, grown, look, older, once, remove

PAGE = common.HERE / "guide" / "move.md"
NAMES = {"pi": "pi", "claude": "Claude Code", "opencode": "OpenCode"}


def move(project, dry=False, leave=False, undo=False, models=(), branch=None, off=(), keep=(), past=()):
    top = deploy.enter(project)
    if undo:
        remove._idle(top)
        return older.undo(top, dry, past)
    if look.is_kit(top):
        common.refuse(f"{top} is the kit itself", "name another project", 2)
    if said := older.halted(top):
        if models and [*models] != (had := said.get("models", [])):  # what lies there half is of the other ones
            common.refuse(f"a move with {' '.join(f'--model {x}' for x in had) or 'no --model'} was cut off here", f"{_call('move', top)} --undo, then run this again")
        if branch and branch != said.get("with"):
            common.refuse(f"a move {'with ' + said['with'] if said.get('with') else 'without --with'} was cut off here", f"{_call('move', top)} --undo, then run this again")
        branch = said.get("with")
        if not dry:
            common.refuse(f"a move was cut off here, and none goes on: {top.name} moves by a page", f"{_call('move', top)} --undo, then {PAGE}")
        remove._idle(top)
        if taken := older.bring_back(top, dry, past):
            print(f"A move was cut off here, and a commit since then took {len(taken)} files of the older kit along. This brings them back, "
                  f"in a commit, and then the older kit as it was: {_call('move', top)} --undo\nThe files: {', '.join(taken)}\nNothing was changed.")
            return 0
    between = remove._tag(top) and way.between(top, remove.START)  # that run took the older kit out
    if not between and ((own := grown.stands(top)) or older.stands(top)):
        chats, seat = _chats(top)
        remove._idle(top)
        _, sha, version, files = look.source(None)
        if (off or keep) and not own:
            common.refuse("--off and --keep are for a project that made its agents itself", "leave them away", 2)
        plan = grown.plan(top, models, files, branch, off, keep) if own else older.plan(top, models, branch)
        again = "".join(f' {word} "{x}"' for word, some in (("--model", models), ("--with", [branch] * bool(branch)), ("--off", off), ("--keep", keep)) for x in some)
        deploy.tools_there(top, files)
        deploy.commits_there(top, files, deploy.title(version, sha))
        deploy.models_there(files, json.loads(plan.put[".kit/kit.json"]))
        _show(plan, chats, seat)
        if plan.open:
            common.refuse(*once.asks(plan.open))
        if dry:
            print(f"\nNothing was changed. To do it: {PAGE}. This look again: {_call('move', top)} --dry-run{again}" + " --leave-chats" * (seat != "opencode"))
            return 0
        if seat != "opencode" and not leave:
            common.refuse(f"this project was worked on in {NAMES[seat]}, and the new kit works in OpenCode only",
                          f"if that is right for you: {_call('move', top)}{again} --leave-chats")
        common.refuse(f"{top.name} has the older kit, and this command would write its settings where the new one never looks", f"go by the page {PAGE}")
    common.refuse(f"no older kit in {top.name}, so there is nothing to look at", f"to put the new kit in: {_call('deploy', top)}")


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
    print(f"{plan.top.name}: from the older kit to the new one\n\nWHERE YOUR CODE GOES")
    print(*(f"- {row}" for row in plan.goes), "\nWHAT YOU LOSE", sep="\n")
    for tool, (many, last) in chats.items():
        when = datetime.date.fromtimestamp(last).isoformat()
        print(f"- {many} chat{'s' * (many > 1)} in {NAMES[tool]}, the newest of {when}: they stay "
              + ("in OpenCode's list, but the work goes on in a new coordinator chat" if tool == "opencode" else
                 f"on this computer, and {NAMES[tool]} still opens them, but the work goes on in a new chat in OpenCode"))
    for title, rows in (("", plan.lost), ("CARRY OVER BY HAND (this look writes nothing)", plan.carried), ("SWITCH OFF BY HAND, ON THE DAY OF THE MOVE", plan.off), ("STAYS AS IT IS", plan.stays)):
        if rows or title != "SWITCH OFF BY HAND, ON THE DAY OF THE MOVE":
            print(*([f"\n{title}"] if title else []), *(f"- {row}" for row in rows), sep="\n")
    if some := deploy.left_out():
        print("\nSTAYS OUT OF THE NEW CHATS (your own setup of OpenCode; in your other projects it works as before)", *(f"- {row}" for row in some),
              "To have one thing of it here, say its name; to have all of it, say so.",
              '(for the agent: what they name goes into "let_in" in .kit/kit.json, by section 3 of move.md)', sep="\n")
    print(f"\n{len(plan.drop - {*plan.put})} files of {'its own' if plan.version == grown.Grown.version else 'the older kit'} go. Each file as it was stays in git: git show {common.git('rev-parse', '--short', 'HEAD', cwd=plan.top)}:<file>")
