"""`kit gate <word> ...`: run a project's tests on an exact commit; publish `main` (`REFERENCE.md`)."""
import argparse
import importlib.util
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

HERE = str(Path(__file__).resolve().parent)
FILES = {"flow": "gate_flow", "hold": "gate_hold", "lock": "lock", "take-over": "gate_place"}  # each with a main() of its own; the rest: gate.py


def main(argv: list[str]) -> int:
    argv = argv[1:] if argv[:1] == ["gate"] else argv  # `kit.py` hands its command word on; by hand there is none
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    try:
        if argv[:1] == ["ship"]:
            argv = his_word(argv)
        own = "" if argv[:1] in (["take-over"], ["--of"]) else project_gate()  # those: the kit's own file, whoever runs the tests
        if argv and (argv[0] == "ship" or argv[0].startswith("-") and "ship" in argv) and (stop := left_out(argv, own)):
            return stop
        if argv and (argv[0] == "run" or argv[0].startswith("-") and "run" in argv):
            no_stranger(argv, own)
        if own:
            return forward(own, argv)
        name = FILES.get(argv[0]) if argv else None
        return importlib.import_module(name).main(argv[1:]) if name else gate_file().main(argv, heard=argv[:1] == ["ship"])
    except SystemExit as e:  # a refusal: text on stderr is "cannot run" (2), never a red gate's 1
        if isinstance(e.code, str):
            print(e.code, file=sys.stderr)
            return 2
        return e.code or 0


def left_out(argv: list[str], own: str) -> int:
    """Nothing is published while the owner has said neither yes nor no to what a job in it takes away (`branch/missing.py`).
    A gate that stands alone knows of no jobs. The project's `own` gate does not look for a secret as `gate_ship.ship` does, so that
    is asked here."""
    top = Path(HERE).parent
    if not (top / "branch" / "missing.py").is_file():
        return 0
    import gate_core as core
    if str(top) not in sys.path:
        sys.path.insert(0, str(top))
    import common
    from branch import missing, send, server, shared
    if argv[0] == "--of":  # a job on the hidden folder: its commits are there
        common.OF = argv[1]
    argv = argv[argv.index("ship") + 1:]
    try:
        if own := own and "origin" in shared.told("remote").split():  # when this fails, what is known of the server says too much, never too little
            shared.git(*server.FETCH, wait=server.FETCH_S, env={**os.environ, **send.ENV})
        # each word that is a commit: the first may be what `--batch` names, and a branch has that name too
        for sha in [at for x in argv if not x.startswith("-") and (at := shared.sha(x, cwd=core.caller()))] or [core.trunk(common.main_checkout())]:
            missing.hold(whole := shared.sha(sha) or sha)
            if own and (why := secret(whole, shared.sha(server.ORIGIN))):
                print(f"SHIP {sha[:8]} SECRET: {why}; nothing pushed; fix: tell the owner. It is theirs to take it out of the commits, or, if no secret is in them, to publish them by hand and then ship again")
                return 1
    except common.Refused as e:
        if e.code != 3:
            raise SystemExit(str(e))
        print(f"SHIP {sha[:8]} NOT-NOW: {e.why}; fix: {e.fix}")
        return 3
    return 0


def secret(sha: str, there: str | None) -> str:
    """What in `sha` is a secret, "" for nothing: a file by its name or a key in a line, in any commit that `there` lacks, the server's
    `main` (`kit send` looks for the same). A gate that stands alone does not know their forms."""
    top = Path(HERE).parent
    if not (top / "branch" / "send.py").is_file():
        return ""
    import gate_core as core
    if str(top) not in sys.path:
        sys.path.insert(0, str(top))
    import common
    from branch import send, shared
    new, known = [sha, *(["--not", there] if there else [])], there or core.EMPTY_TREE
    try:
        if files := send._secrets(new, known):
            return f"by its name this is a secret, and git keeps it for good: {shared.names(files)}"
        if files := send._keys(new, known):
            return f"a key stands in the lines of {shared.names(files)}, and git keeps it for good; if it opens anything, the owner replaces it where it comes from"
    except common.Refused as e:
        raise SystemExit(str(e))
    return ""


def no_stranger(argv: list[str], own: str) -> None:
    """Tests are programs of the commit they come with. So one that nothing of ours holds, fetched by hand from a pull request or a fork, runs
    none: `kit start --from` refuses it too, and `kit pulls take` is the way in. A gate that stands alone knows of no jobs. Which word
    names that commit only the parser says, and of the project's `own` gate not even that: so each other word that is a commit is asked too."""
    top = Path(HERE).parent
    if not (top / "branch" / "start.py").is_file():
        return
    import gate_core as core
    if str(top) not in sys.path:
        sys.path.insert(0, str(top))
    import common
    from branch import shared, start
    if argv[0] == "--of":
        common.OF = argv[1]
    try:
        here = core.caller()  # as `gate.py` reads the word
        runs = "HEAD" if own else gate_file().parser().parse_args(argv).sha
        for sha in [shared.sha(x, cwd=here) for x in (runs, *argv[argv.index("run") + 1:]) if not x.startswith("-")]:
            if sha and not start.ours(sha, here):
                common.refuse(f"no branch or job of ours holds {sha[:12]}, so its tests are a stranger's programs: nothing ran",
                              "a pull request: kit pulls look <n>, then the coordinator's kit pulls take <n> --words \"<the owner's words>\"; one of ours: give it a branch")
    except common.Refused as e:
        raise SystemExit(str(e))


def his_word(argv: list[str]) -> list[str]:
    """`ship` without its `--words "<quote>"`, which is looked up in the owner's chats. An agent needs one, unless the owner said it
    once for all (`kit owner set ship auto`): that is how the tick's own push goes."""
    ap = argparse.ArgumentParser(prog="kit gate ship", add_help=False, allow_abbrev=False)
    ap.add_argument("--words")
    said, argv = ap.parse_known_args(argv)
    if said.words is None and not os.environ.get("OPENCODE_SESSION_ID"):
        return argv
    sys.path.insert(1, os.path.dirname(HERE))
    import common
    if "roles" not in sys.modules:
        import kit
        kit.built()
    from roles import owner
    try:
        if said.words is not None:
            print(f"OWNER ship{owner._whole(owner._said(said.words))}", file=sys.stderr)
        elif common.owner("ship") != "auto":
            common.refuse("`kit gate ship` by an agent, without the owner's words", '--words "<their words>", letter by letter; else ask them')
    except common.Refused as e:
        raise SystemExit(str(e))
    return argv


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
    """The project's gate run with these words in the caller's folder (`core.stand`); its exit code. A file the command names is
    the main checkout's, else the hidden folder's, so a lane is not judged by a gate it changed. `run` gets `--attached`: this
    call waits for it."""
    import gate_core as core
    homes = [at for at in (core.main_checkout(core.checkout()) or core.main_tree(), core.kit.HOME) if at]
    words = [w.strip('"') for w in shlex.split(command, posix=os.name != "nt")]
    words = [next((str(at / w) for at in homes if (at / w).is_file()), w) for w in words]
    more = ["--attached"] if argv[:1] == ["run"] and "--attached" not in argv else []
    core.stand()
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
