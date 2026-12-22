"""`kit gate <word> ...`: run a project's tests on an exact commit; publish `main` (`REFERENCE.md`)."""
import importlib.util
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

HERE = str(Path(__file__).resolve().parent)
FILES = {"flow": "gate_flow", "hold": "gate_hold", "lock": "lock"}  # each with a main() of its own; the rest: gate.py


def main(argv: list[str]) -> int:
    argv = argv[1:] if argv[:1] == ["gate"] else argv  # `kit.py` hands its command word on; by hand there is none
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    try:
        if own := project_gate():
            return forward(own, argv)
        name = FILES.get(argv[0]) if argv else None
        return importlib.import_module(name).main(argv[1:]) if name else gate_file().main(argv)
    except SystemExit as e:  # a refusal: text on stderr is "cannot run" (2), never a red gate's 1
        if isinstance(e.code, str):
            print(e.code, file=sys.stderr)
            return 2
        return e.code or 0


def project_gate() -> str:
    """The project's own gate command: `"gate"` in the main checkout's `.kit/kit.json`; "" when it has none."""
    import gate_core as core
    try:
        command = json.loads(core.data("kit.json").strip() or "{}").get("gate", "")
    except (ValueError, AttributeError) as e:
        raise SystemExit(f"gate: .kit/kit.json does not parse ({e}), so whose gate runs is unknown; fix: correct it")
    if not isinstance(command, str):
        raise SystemExit("gate: `gate` in .kit/kit.json is not a text; fix: give the command as one text")
    return command.strip()


def forward(command: str, argv: list[str]) -> int:
    """The project's gate run with these words in the caller's folder; its exit code. A file the command names is the
    main checkout's, so a lane is not judged by a gate it changed. `run` gets `--attached`: this call waits for it."""
    import gate_core as core
    home = core.main_checkout(HERE) or core.main_tree()
    words = [w.strip('"') for w in shlex.split(command, posix=os.name != "nt")]
    words = [str(home / w) if (home / w).is_file() else w for w in words]
    more = ["--attached"] if argv[:1] == ["run"] and "--attached" not in argv else []
    try:
        return subprocess.run([*words, *argv, *more], **handed_on(core.NO_WINDOW)).returncode
    except OSError as e:
        raise SystemExit(f"gate: the project's gate `{command}` does not start ({e}); fix: `gate` in .kit/kit.json")


def handed_on(no_window: int) -> dict:
    """The caller's three streams for the project's gate. Away from a terminal it opens no window (Windows), and then
    each stream is named: a child without a window that is not given them reads and writes a console nobody sees."""
    if any(os.isatty(fd) for fd in (0, 1, 2)):
        return {}
    streams = {}
    for fd, name in enumerate(("stdin", "stdout", "stderr")):
        try:
            os.fstat(fd)
            streams[name] = fd
        except OSError:  # a caller with no streams at all
            streams[name] = subprocess.DEVNULL
    return {**streams, "creationflags": no_window}


def gate_file():
    """`gate.py`, loaded by its path: under `kit.py` the name `gate` is this folder's, as a package."""
    spec = importlib.util.spec_from_file_location("gate_py", Path(HERE) / "gate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
