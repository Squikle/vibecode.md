"""`kit gate <word> ...`: run a project's tests on an exact commit; publish `main`."""
import sys


def main(argv: list[str]) -> int:
    print("gate: not built; fix: wait for lane gate's first batch", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
