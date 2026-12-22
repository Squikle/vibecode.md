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
    p.add_argument("--dry-run", action="store_true", help="every check, and nothing written")
    p.add_argument("--remove", action="store_true", help="take the kit out of the project: its files, git hooks and timer")
    p.add_argument("--back", metavar="COMMIT", help="with --remove: where to go back to, by default the tag before-core; HEAD: only the kit goes")
    p = sub.add_parser("move", allow_abbrev=False)
    p.add_argument("project")
    p.add_argument("--dry-run", action="store_true", help="what you lose, what is carried over and what stays; nothing written")
    p.add_argument("--leave-chats", action="store_true", help="yes, on in OpenCode, for a project worked on in pi or Claude Code")
    p = sub.add_parser("status", allow_abbrev=False)
    p.add_argument("project", nargs="?", help="default: the main checkout of the project you stand in")
    a = ap.parse_args(argv)
    if a.command == "status":
        return look.status(a.project)
    if a.command == "move":
        return move.move(a.project, a.dry_run, a.leave_chats)
    if a.remove and a.where:
        common.refuse("--remove takes no --from", "leave one of them away", 2)
    if a.back and not a.remove:
        common.refuse("--back goes with --remove", "add --remove", 2)
    return remove.remove(a.project, a.back, a.dry_run) if a.remove else deploy.deploy(a.project, a.where, a.dry_run)
