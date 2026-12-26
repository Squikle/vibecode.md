"""`kit roles`, `kit spawn`, `kit owner`: who may do what (README.md beside this file). `argv[0]` is the command."""
import argparse
import sys

import common

HOW = {"roles": "kit roles gen|check|depth, and `start`, which the guard calls", "spawn": 'kit spawn <role> <batch> [--key <key>] [--note "<text>" [--replaces <number>]]',
       "owner": 'kit owner set <key> <value> --words "<their words>", or kit owner yes <key> --words "<their words>" (`live.<machine>`: the coordinator may set that one up; `--drop` takes it back), or kit owner model <model> <provider>/<model>, '
                'or kit owner role <role> [<model>] [--effort <effort>] [--kind <word>] --words "<their words>" (`--drop`: back to what the kit has), '
                'or kit owner open <project>, which `vibecode` calls'}


class Args(argparse.ArgumentParser):
    def error(self, message):
        common.refuse(message, HOW[self.prog.split()[1]], 2)


def main(argv: list[str]) -> int:
    ap = Args(prog=f"kit {argv[0]}", allow_abbrev=False)
    if argv[0] == "roles":
        from roles import roles
        ap.add_argument("what", choices=("gen", "check", "depth", "start"))
        if (what := ap.parse_args(argv[1:]).what) == "start":
            from roles import start
            return start.main()
        return roles.main(what)
    if argv[0] == "spawn":
        from roles import spawn
        for name in ("role", "batch", "--key", "--note"):
            ap.add_argument(name)
        ap.add_argument("--replaces", type=int)
        return spawn.main(**vars(ap.parse_args(argv[1:])))
    from roles import owner
    ap.add_argument("what", choices=("set", "yes", "model", "role", "open", "live"))
    ap.add_argument("key")
    if argv[1:2] in (["open"], ["live"]):
        return (owner.opens if argv[1] == "open" else owner.live)(ap.parse_args(argv[1:]).key)
    if argv[1:2] == ["model"]:
        ap.add_argument("id")
        got = ap.parse_args(argv[1:])
        return owner.model(got.key, got.id)
    if argv[1:2] == ["role"]:
        ap.add_argument("model", nargs="?")
        for name in ("--effort", "--kind", "--since"):
            ap.add_argument(name)
        ap.add_argument("--drop", action="store_true")
        ap.add_argument("--words", required=True)
        got = ap.parse_args(argv[1:])
        return owner.role(got.key, got.model, got.effort, got.kind, got.drop, got.words, got.since)
    if argv[1:2] == ["set"]:
        ap.add_argument("value")
    else:
        ap.add_argument("--drop", action="store_true")
    ap.add_argument("--words", required=argv[1:2] == ["yes"] and "--drop" not in argv)
    got = ap.parse_args(argv[1:])
    return owner.set_(got.key, got.value, got.words) if got.what == "set" else owner.yes(got.key, got.words, got.drop)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
