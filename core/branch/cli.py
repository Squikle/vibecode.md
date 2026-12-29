"""The commands of `branch/`: a batch from start to merged. `argv[0]` is the command's own word."""
import argparse
import os

import common
from branch import backup, check, core_change, dead, drop, look, mend, merge, ready, review, say, send, server, shared, spare, start, state, tell
from find import mask


CALLERS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_NAMESPACE",
           "GIT_PREFIX")  # a git hook hands these on: every git call here would look at the hook's repository


def main(argv: list[str]) -> int:
    for name in CALLERS:
        os.environ.pop(name, None)
    a = _parser().parse_args(argv)
    if getattr(a, "id", None):
        shared.whose(a.id)
    if a.command in ("own", "start", "review", "merge", "drop"):
        return {"own": start.start, "start": start.start, "review": review.review, "merge": merge.merge, "drop": drop.drop}[a.command](a)
    if a.command == "ready":
        return ready.run_beside(a.id, a.beside) if a.beside else ready.ready(a.id)
    if a.command == "mend":
        return mend.mend(a.id, a.patch)
    if a.command == "tell":
        return tell.tell(a.text)
    if a.command == "say":
        return say.say(a.to, a.text, a.fyi)
    if a.command == "check":
        return check.wrapper(a.id, a.wrapper) if a.wrapper else check.check(a.id)
    if a.command == "pull":
        return merge.pull(a)
    if a.command == "backup":
        return backup.backup()
    if a.command == "send":
        return send.send(a.told, a.words)
    return batch(a.id)


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="kit")
    sub = ap.add_subparsers(dest="command", required=True)

    def command(name: str, **id_) -> argparse.ArgumentParser:
        p = sub.add_parser(name, allow_abbrev=False)
        p.add_argument("id", **id_)
        return p
    for name, of in ("start", None), ("own", "vibecode"):  # own: a job on vibecode itself, the kit, its settings and its docs
        p = command(name)
        p.set_defaults(of=of)
        p.add_argument("--title")
        p.add_argument("--brief", metavar="FILE")
        p.add_argument("--touch", metavar="A,B", help="the folders and files it may change")
        p.add_argument("--replaces", metavar="ID", help="an earlier batch: what it let the owner try goes when this one merges")
        p.add_argument("--goal", metavar="WORD", help="what several batches are for: the same word for each")
        p.add_argument("--from", dest="base", metavar="REF", help="default: main; a job's id: where that one stands")
        p.add_argument("--no-spawn", action="store_true", help="no builder, no slot, never queued")
        p.add_argument("--first", action="store_true", help="before all others in line, also one that waits there already")
        p.add_argument("--on", metavar="MACHINE", help="another computer that takes builders; can it not, the job starts here")
    command("ready").add_argument("--beside", metavar="SHA", help=argparse.SUPPRESS)
    command("check").add_argument("--wrapper", metavar="SHA", help=argparse.SUPPRESS)
    p = command("review")
    p.add_argument("--head", required=True, metavar="SHA")
    p.add_argument("--verdict", required=True, choices=("ready", "changes"))
    p.add_argument("--file", required=True)
    p.add_argument("--mend", metavar="PATCH", help="shut: no mend goes in unread; name it in the review")
    command("mend").add_argument("patch", help="shut: no mend goes in unread; the reviewer names it in the review")
    p = sub.add_parser("say", allow_abbrev=False)
    p.add_argument("to", help="another agent: its role, its job or the id of its chat, as far as it names one")
    p.add_argument("text")
    p.add_argument("--fyi", action="store_true", help="they need do nothing: it wakes nobody and waits for their next turn")
    p = sub.add_parser("tell", allow_abbrev=False)
    p.add_argument("--all", action="store_true", required=True, help="everyone at work on a job")
    p.add_argument("text")
    core_change.arguments(command("merge"))
    sub.add_parser("pull", allow_abbrev=False)
    sub.add_parser("backup", allow_abbrev=False)
    p = sub.add_parser("send", allow_abbrev=False)
    p.add_argument("--told", action="store_true", help="the owner knows which commits go along that have no review on record here, and said yes to it: with --words")
    p.add_argument("--words", metavar="THEIRS", help="with --told: that yes, letter by letter")
    p = command("drop", nargs="?")
    p.add_argument("--lock", nargs="+", metavar="NAME", help="no batch: lock files of git's that stand for good, as kit merge and kit pull name them")
    p.add_argument("--keep-branch", metavar="WHY", help="ends a batch that is not merged")
    p.add_argument("--with-hidden", action="store_true", help="also deletes, for good, files that only a personal ignore list hides: on the owner's word")
    p.add_argument("--dead", action="store_true", help="no batch: every worktree and branch, sorted into what goes, what to look at, what stays")
    p.add_argument("--go", action="store_true", help="with --dead: the first kind goes")
    p.add_argument("--keep", nargs="+", default=[], metavar="NAME", help="with --dead: folders or branches that stay")
    command("batch", nargs="?")
    return ap


def batch(name: str | None) -> int:
    """One line for each batch that is not closed, whose commits `main` lacks or that left files, and for `main`."""
    if name != "main":
        every = state.batches()
        if name and name not in [b["id"] for b in every]:
            shared.need(name)
        waits = state.queue(every)
        kept = state.unmerged(every)
        for b in every:
            left = spare.kept(b["id"])
            if name == b["id"] or not name and (b["state"] != "closed" or b["id"] in kept or left):
                why = b["stop"]["why"] if b["stop"] else waits.get(b["id"])
                if b["id"] in kept:
                    why = f"NOT MERGED, kept in {state.bundle(b['id']).relative_to(common.work().parent).as_posix()}: {(b['closed'] or {}).get('why') or 'no reason'}"
                why = "; ".join(x for x in (why, left) if x)
                head = kept.get(b["id"]) or b["head"] or "-"
                print(f"BATCH {b['id']} {b['state']} head={head[:12]} since {b['since']}"
                      f"{f' ({why})' if why else ''}")
                for line in look.lines(b) if name else ():
                    print(f"  {line}")
        for x, head in ({} if name else state.nobodys(every)).items():
            print(f"BATCH {mask.mask(common.seen(x))} gone head={head[:12]} (kept in .work/kit/kept/{mask.mask(common.seen(x))}.bundle; its record is gone, so whether it was merged is not known: look first)")
    if name in (None, "main"):
        common.OF = None
        m, tip = state.main(), shared.sha("refs/heads/main")
        word = "running" if m["running"] else "unknown" if m["stop"] else "red" if m["red"] else \
            "green" if m["covered"] == tip else "not gated"
        out = f"BATCH main {word} head={tip[:12]} since {m['since'] or '-'}"
        if m["stop"]:
            out += f" ({m['stop']['why']})"
        if m["red"]:
            out += f" (red at {m['red'][:12]})"
        if m["shipped"] and server.on():
            out += "; the server has what main lacks: kit pull" if m["behind"] else \
                "; the server has all of it" if server.has_all(m["shipped"]) else "; the server lacks some of it: " + (
                "the coordinator runs kit send" if send.on() else "the owner's line in Now.md")
        elif m["shipped"] and m["covered"] != m["shipped"]:
            out += f"; not shipped: {m['covered'][:12]}, on the owner's word the coordinator runs kit gate ship {m['covered'][:12]} --words \"<their words>\""
        if m["ship_error"]:
            out += f"; the last ship is not finished: {m['ship_error']}"
        print(out)
    if not name and (n := dead.lanes(every)) >= dead.MANY:
        print(f"{n} dead lanes: the coordinator runs kit drop --dead")
    return 0
