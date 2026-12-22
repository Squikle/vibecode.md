"""`kit roles`, `kit spawn`, `kit owner`: who may do what (README.md beside this file). `argv[0]` is the command."""
import argparse
import sys

import common


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog=f"kit {argv[0]}", allow_abbrev=False)
    if argv[0] == "roles":
        from roles import roles
        ap.add_argument("what", choices=("gen", "check"))
        return roles.main(ap.parse_args(argv[1:]).what)
    common.refuse(f"kit {argv[0]}: not built", "wait for the roles lane", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))