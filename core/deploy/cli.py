"""`kit deploy`, `kit move`, `kit status`: the kit's copy in a project."""
import argparse

import common
from deploy import deploy, look, move, remove


def main(argv):
    ap = argparse.ArgumentParser(prog="kit")
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("deploy", allow_abbrev=False)
    p.add_argument("project")
    p.add_argument("--from", dest="where", metavar="SHA|FOLDER", help="default: the kit's main; an older commit takes the kit back to it")
    p.add_argument("--words", help="the owner's, letter by letter: for a --from that is no commit on a branch or tag of the kit's own clone")
    p.add_argument("--dry-run", action="store_true", help="every check, and nothing written")
    p.add_argument("--remove", action="store_true", help="take the kit out of the project: its files, git hooks and timer")
    p.add_argument("--back", metavar="COMMIT", help="with --remove, for a kit in the project's own git and not in .vibecode: where to go back to, by default the tag before-core; HEAD: only the kit goes")
    p = sub.add_parser("move", allow_abbrev=False)
    p.add_argument("project")
    p.add_argument("--dry-run", action="store_true", help="what you lose, what to carry over by hand and what stays; nothing written")
    p.add_argument("--leave-chats", action="store_true", help="yes, on in OpenCode, for a project worked on in pi or Claude Code")
    p.add_argument("--undo", action="store_true", help="go back from a move that stopped while it took the older kit out; with --dry-run it says what that would do")
    p.add_argument("--model", metavar="ROLE=PROVIDER/ID#EFFORT", action="append", default=[], help="the model of this role from now on, "
                   "for one that OpenCode does not have")
    p.add_argument("--with", dest="branch", metavar="BRANCH", help="the project's own changes for the new kit: its files go in, and out, with the move")
    p.add_argument("--off", metavar="NAME", action="append", default=[], help="this timer or plug-in of the project is switched off, and on again with the way back")
    p.add_argument("--keep", metavar="NAME", action="append", default=[], help="this timer, hook or plug-in of the project goes on beside the new kit")
    p.add_argument("--past-hook", metavar="HOOK", action="append", default=[], choices=deploy.HOOKS, help="with --undo: this git hook of the project does not look at the commit that brings the older kit back")
    p = sub.add_parser("status", allow_abbrev=False)
    p.add_argument("project", nargs="?", help="default: the project you stand in")
    a = ap.parse_args(argv)
    if a.command == "status":
        return look.status(a.project)
    if a.command == "move":
        return move.move(a.project, a.dry_run, a.leave_chats, a.undo, a.model, a.branch, a.off, a.keep, a.past_hook)
    if a.remove and a.where:
        common.refuse("--remove takes no --from", "leave one of them away", 2)
    if a.back and not a.remove:
        common.refuse("--back goes with --remove", "add --remove", 2)
    return remove.remove(a.project, a.back, a.dry_run) if a.remove else deploy.deploy(a.project, a.where, a.dry_run, words=a.words)
