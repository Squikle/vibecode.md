"""The tick part's commands: `kit tick once | mode <rule|all> off|live | resume <id>|main`."""
import sys

WORDS = {"once": 0, "mode": 2, "resume": 1}


def main(argv: list[str]) -> int:
    word, rest = (argv or [""])[0], argv[1:]
    if WORDS.get(word) != len(rest):
        print("usage: kit tick once | mode <rule|all> off|live | resume <id>|main", file=sys.stderr)
        return 2
    print("not built", file=sys.stderr)
    return 2
