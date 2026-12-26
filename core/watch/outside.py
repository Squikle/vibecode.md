"""What waits for us at a server: the open pull requests, which nobody sees until somebody types `kit pulls`. Also the owner's own, for they may
come from another computer of theirs."""
import contextlib

import common
from watch import noted

ASK_S, ANSWER_S = 3600, 20
KEPT_S = 86400  # with no answer for so long nobody knows whether they are still open
MOST = 5  # named one by one; the rest is a number
GITHUB = ("github.com", "ssh.github.com")
FIELDS = "number,author,headRefOid,headRefName,isCrossRepository"  # no title and no text: a stranger wrote those, and what is said here goes into a chat


def pulls(w):
    """Those that are open and that nobody looked at as they stand now. Asked by the owner's own `gh`, as `kit pulls` does. Where that cannot be, it
    is silent: with no `gh`, no sign-in, no net, or an `origin` that is not on GitHub, which is not even asked. But an answer that stays away for a day
    after there was one is said, once: else nobody would know that nobody looks any more. Off until the owner turns it on (`kit pulls hourly on`)."""
    from pulls import book
    if not book.hourly():
        return []
    seen = w.first("pulls")
    if w.now - seen.get("asked", 0) >= ASK_S:
        seen["asked"] = w.now
        if (rows := _open()) is not None:
            seen.update(open=rows, heard=w.now, said=False)
    if w.now - seen.get("heard", 0) >= KEPT_S:
        if "heard" not in seen or w.now - max(seen["heard"], w.awake) < KEPT_S:
            return []
        seen["said"] = seen.get("said") or bool((w.b.acts.get("watch:pull-unheard:-:page") or {}).get("done"))
        return [{"key": "pull-unheard", "since": seen["heard"], "mark": "-", "tell": not seen["said"],
                 "what": f"GitHub gave no answer since {w.clock(seen['heard'])}, so nobody hears of a new pull request. Is `gh` still signed in? gh auth status"}]
    known, quiet = book.all_(), lambda key: noted.hushed(w.said, key, w.now)
    rows = [x for x in seen["open"] if not _looked(known.get(str(x["n"])) or {}, x["head"])]
    rows.sort(key=lambda x: (f"pull-{x['n']}" not in w.was, -x["n"]))  # a new one does not push out one that was told
    # One that is marked takes no place of the five, nor do those that a marked `pull-more` counts: a new one beside them is named.
    held = {*(w.old.get("pull-more") or {}).get("known", ())} if quiet("pull-more") else None
    marked = [x for x in rows if quiet(f"pull-{x['n']}")]
    loud = [x for x in rows if x not in marked and str(x["n"]) not in (held or ())]
    named = marked + (loud[:MOST] if held is None else loud)
    out = [{"key": f"pull-{x['n']}", "since": w.first(f"pull-{x['n']}", x["head"])["at"], "mark": x["head"][:8], "tell": True,
            "what": f"pull request #{x['n']} of {x['who']} is open on GitHub, and nobody looked at it: kit pulls look {x['n']}"} for x in named]
    if rest := {str(x["n"]) for x in rows if x not in named}:
        more = w.first("pull-more")
        if rest - {*more.get("known", ())}:  # one more came to them
            more.update(known=sorted(rest), told=w.now)
        out.append({"key": "pull-more", "since": more["at"], "mark": str(int(more["told"])), "tell": True,
                    "what": f"{len(rest)} more pull requests are open, and nobody looked at them: kit pulls"})
    return out


def _open():
    """[{"n", "who", "head"}] without the one that `kit send` opened, or None: nobody can say. None of them where no GitHub is."""
    from branch import send, shared
    from pulls import server
    with contextlib.suppress(common.Refused, LookupError, OSError, TypeError, ValueError):
        if "origin" not in shared.told("remote").split() or (send.place(send._url()) or ("",))[0].lower() not in GITHUB:
            return []
        ours = send.branch() if send.on() else None  # a stranger may call a branch so too, but only in a fork of theirs
        return [{key: x[key] for key in ("n", "who", "head")} for x in server.every(FIELDS, ANSWER_S) if x.get("isCrossRepository") or x.get("headRefName") != ours]
    return None


def _looked(kept, head):
    return head in ((kept.get("look") or {}).get("head"), (kept.get("taken") or {}).get("head"))
