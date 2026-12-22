"""`kit gate <word> ...`: run a project's tests on an exact commit; publish `main` (`REFERENCE.md`)."""
import sys
from pathlib import Path

HERE = str(Path(__file__).resolve().parent)
FILES = {"flow": "gate_flow", "hold": "gate_hold", "lock": "lock"}  # each with a main() of its own; the rest: gate.py


def main(argv: list[str]) -> int:
    argv = argv[1:] if argv[:1] == ["gate"] else argv  # `kit.py` hands its command word on; by hand there is none
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    name = FILES.get(argv[0]) if argv else None
    try:
        return __import__(name).main(argv[1:]) if name else __import__("gate").main(argv)
    except SystemExit as e:  # a refusal: text on stderr is "cannot run" (2), never a red gate's 1
        if isinstance(e.code, str):
            print(e.code, file=sys.stderr)
            return 2
        return e.code or 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
