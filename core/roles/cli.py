"""`kit roles`, `kit spawn`, `kit owner`: who may do what (README.md beside this file). `argv[0]` is the command."""
import argparse
import sys

import common

HOW = {"roles": "kit roles gen|check", "spawn": 'kit spawn <role> <batch> [--key <key>] [--note "<text>"]',
       "owner": 'kit owner set <key> <value> --words "<their words>", or kit owner yes <key> --words "<their words>"'}


class Args(argparse.ArgumentParser):
    def error(self, message):
        common.refuse(message, HOW[self.prog.split()[1]], 2)


def main(argv: list[str]) -> int:
    ap = Args(prog=f"kit {argv[0]}", allow_abbrev=False)
    if argv[0] == "roles":
        from roles import roles
        ap.add_argument("what", choices=("gen", "check"))
        return roles.main(ap.parse_args(argv[1:]).what)
    if argv[0] == "spawn":
        from roles import spawn
        for name in ("role", "batch", "--key", "--note"):
            ap.add_argument(name)
        return spawn.main(**vars(ap.parse_args(argv[1:])))
    from roles import owner
    ap.add_argument("what", choices=("set", "yes"))
    ap.add_argument("key")
    if argv[1:2] == ["set"]:
        ap.add_argument("value")
    ap.add_argument("--words", required=argv[1:2] == ["yes"])
    got = ap.parse_args(argv[1:])
    return owner.set_(got.key, got.value, got.words) if got.what == "set" else owner.yes(got.key, got.words)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
