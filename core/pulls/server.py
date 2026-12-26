"""What GitHub knows of the pull requests, by the owner's own `gh`, and their commits, by git. All of it is somebody else's: it is
shown in quotes or written into a file, and never becomes part of a command line. The one call that sends is `close`."""
import json
import os
import re

import common
from branch import send, shared
from pulls import room

FIELDS = "number,title,author,createdAt,additions,deletions,changedFiles,headRefOid,baseRefName,isDraft,mergeable,state,files"
MOST = 200
HIDDEN = r"[\x00-\x08\x0b-\x1f\x7f-\x9f\xad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u2028-\u202e\u2060-\u206f\u3164\ufe00-\ufe0e\ufeff\uffa0\U000e0000-\U000e0fff]"
AGAIN = "look at the net and at `gh auth status`, then run this again; nothing was changed"


def plain(text, most=80):
    """Their words as one line that no quote, line end or hidden sign in them can leave."""
    text = " ".join("".join(c if c.isprintable() else " " for c in str(text or "")).split()).replace('"', "'").replace("`", "'")
    return text if len(text) <= most else text[:most - 3] + "..."


def marked(text, numbers=False):
    """Their code, to be read: a `>` in front of each line, so that `git apply` or a file made of it gets nothing it can use, and signs that nobody sees are named."""
    rows = text.removesuffix("\n").split("\n")
    return "\n".join(f"{n if numbers else ''}>{' ' * numbers}{re.sub(HIDDEN, lambda m: f'<U+{ord(m[0]):04X}>', x.removesuffix(chr(13)))}" for n, x in enumerate(rows, 1)) + "\n"


def _env():
    return {**os.environ, **send.ENV, "GH_NO_UPDATE_NOTIFIER": "1", "GH_TELEMETRY": "0"}  # it asks and tells GitHub nothing but our question


def _gh(*args, wait=send.TOOL_S):
    """(exit code, what it printed, the last line of what went wrong)"""
    exe = send._tool("gh") or common.refuse("no `gh` on the path, or only a batch file, which would read a title as commands",
                                            "the owner installs GitHub's `gh` and signs in: gh auth login", 2)
    place = send.place(send._url()) or common.refuse("`origin` is a folder, no address on GitHub", "nobody can send a pull request there", 2)
    done = common.run([exe, *args, "--repo", "/".join(place)], wait, cwd=common.main_checkout(), env=_env())
    return done.returncode, done.stdout, plain(shared.said(done), 200)


def _asked(*args, wait=send.TOOL_S):
    code, out, said = _gh(*args, wait=wait)
    try:
        if not code:
            return json.loads(out)
        why = said
    except ValueError:
        why = "what it says cannot be read"
    common.refuse(f"no answer from GitHub: {why}", AGAIN, 3)


def _pull(row):
    who, head = (row.get("author") or {}).get("login") or "", str(row.get("headRefOid"))
    if not re.fullmatch(r"[0-9a-f]{40,64}", head):
        common.refuse(f"GitHub names no commit for #{int(row['number'])}", AGAIN, 3)
    return {**row, "n": int(row["number"]), "head": head, "who": re.sub(r"[^A-Za-z0-9_/-]", "", who)[:40] or "somebody",
            "files": [str(x.get("path")) for x in row.get("files") or []]}


def every(fields=FIELDS, wait=send.TOOL_S):
    return [_pull(x) for x in _asked("pr", "list", "--state", "open", "--limit", str(MOST), "--json", fields, wait=wait)]


def one(n, more=""):
    return _pull(_asked("pr", "view", str(n), "--json", FIELDS + more))


def open_(n, more=""):
    pull = one(n, more)
    return pull if pull["state"] == "OPEN" else common.refuse(f"#{n} is {str(pull['state']).lower()} on GitHub", "kit pulls lists what is open")


def fetch(pull):
    """Its commits, into the room beside the project: no file of it is written anywhere, so nothing of it can run."""
    n = pull["n"]
    if not room.has(n, pull["head"]):
        if wrong := room.bring(n, _env()):
            common.refuse(f"the commits of #{n} do not come: {wrong}", AGAIN, 3)
        if not room.has(n, pull["head"]):
            common.refuse(f"#{n} has other commits by now", f"kit pulls look {n}; nothing was changed", 3)


def base(pull):
    done = room.git("merge-base", shared.told("rev-parse", "refs/heads/main").strip(), pull["head"])
    return done.stdout.strip() if done.returncode == 0 else common.refuse(f"#{pull['n']} has no commit in common with main", "close it, on the owner's word")


def close(n, reason, told):
    """`told`: the reason stands there already, from a run that was cut off."""
    code, _, said = _gh("pr", "close", str(n), *([] if told else [f"--comment={reason}"]))
    if code:
        common.refuse(f"#{n} may still be open: {said}", "run the same line again: it looks first and sends nothing twice", 3)
