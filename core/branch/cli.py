"""The commands of `branch/`: a batch from start to merged. `argv[0]` is the command's own word."""
import argparse
import os

import common
from branch import check, drop, merge, ready, review, shared, start, state


CALLERS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_NAMESPACE",
           "GIT_PREFIX")  # a git hook hands these on: every git call here would look at the hook's repository


def main(argv: list[str]) -> int:
    for name in CALLERS:
        os.environ.pop(name, None)
    a = _parser().parse_args(argv)
    if a.command in ("start", "review", "merge", "drop"):
        return {"start": start.start, "review": review.review, "merge": merge.merge, "drop": drop.drop}[a.command](a)
    if a.command == "ready":
        return ready.ready(a.id)
    if a.command == "check":
        return check.wrapper(a.id, a.wrapper) if a.wrapper else check.check(a.id)
    return batch(a.id)


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="kit")
    sub = ap.add_subparsers(dest="command", required=True)

    def command(name: str, **id_) -> argparse.ArgumentParser:
        p = sub.add_parser(name, allow_abbrev=False)
        p.add_argument("id", **id_)
        return p
    p = command("start")
    p.add_argument("--title")
    p.add_argument("--brief", metavar="FILE")
    p.add_argument("--touch", metavar="A,B", help="the folders and files it may change")
    p.add_argument("--from", dest="base", metavar="REF", help="default: main")
    p.add_argument("--no-spawn", action="store_true", help="no builder, no slot, never queued")
    command("ready")
    command("check").add_argument("--wrapper", metavar="SHA", help=argparse.SUPPRESS)
    p = command("review")
    p.add_argument("--head", required=True, metavar="SHA")
    p.add_argument("--verdict", required=True, choices=("ready", "changes"))
    p.add_argument("--file", required=True)
    p = command("merge")
    p.add_argument("--head", metavar="SHA", help="default: the ready one")
    p.add_argument("--unreviewed", metavar="WHY", help="with no review that says ready; never for fixed files")
    p = command("drop")
    p.add_argument("--keep-branch", metavar="WHY", help="ends a batch that is not merged")
    p.add_argument("--with-hidden", action="store_true", help="also files that only a personal ignore list hides")
    command("batch", nargs="?")
    return ap


def batch(name: str | None) -> int:
    """One line for each batch that is not closed or whose branch `main` lacks, and for `main`."""
    if name != "main":
        every = state.batches()
        if name and name not in [b["id"] for b in every]:
            shared.need(name)
        waits = state.queue(every)
        kept = state.unmerged(every)
        for b in every:
            if name == b["id"] or not name and (b["state"] != "closed" or b["id"] in kept):
                why = b["stop"]["why"] if b["stop"] else waits.get(b["id"])
                if b["id"] in kept:
                    why = f"NOT MERGED, kept on branch {b['branch']}: {(b['closed'] or {}).get('why') or 'no reason'}"
                head = kept.get(b["id"]) or b["head"] or "-"
                print(f"BATCH {b['id']} {b['state']} head={head[:12]} since {b['since']}"
                      f"{f' ({why})' if why else ''}")
    if name in (None, "main"):
        m, tip = state.main(), shared.sha("refs/heads/main")
        word = "running" if m["running"] else "unknown" if m["stop"] else "red" if m["red"] else \
            "green" if m["covered"] == tip else "not gated"
        out = f"BATCH main {word} head={tip[:12]} since {m['since'] or '-'}"
        if m["stop"]:
            out += f" ({m['stop']['why']})"
        if m["red"]:
            out += f" (red at {m['red'][:12]})"
        if m["shipped"] and m["covered"] != m["shipped"]:
            out += f"; not shipped: {m['covered'][:12]}, kit gate ship {m['covered'][:12]}"
        if m["ship_error"]:
            out += f"; the last ship failed: {m['ship_error']}"
        print(out)
    return 0
