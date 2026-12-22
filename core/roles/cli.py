"""`kit roles`, `kit spawn`, `kit owner`: who may do what (README.md beside this file)."""
import sys


def main(argv: list[str]) -> int:
    print("gate: not built; fix: wait for the roles lane", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
