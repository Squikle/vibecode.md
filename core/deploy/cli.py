"""`kit deploy`, `kit status`: the kit's copy in a project."""
import argparse

from deploy import deploy, look


def main(argv):
    ap = argparse.ArgumentParser(prog="kit")
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("deploy", allow_abbrev=False)
    p.add_argument("project")
    p.add_argument("--from", dest="where", metavar="SHA|FOLDER", help="default: the kit's main; an older commit is the way back")
    p.add_argument("--dry-run", action="store_true", help="every check, and nothing written")
    p = sub.add_parser("status", allow_abbrev=False)
    p.add_argument("project", nargs="?", help="default: the main checkout of the project you stand in")
    a = ap.parse_args(argv)
    return look.status(a.project) if a.command == "status" else deploy.deploy(a.project, a.where, a.dry_run)
