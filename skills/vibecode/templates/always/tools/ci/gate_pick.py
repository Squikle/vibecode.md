"""The test-impact pick (`tools/ci/README.md`, "Pick"): an `auto` gate runs only the test files of a part the diff
reaches, by the project's map file (a part's `pick`, a path in the repository, read at the gated sha):

    {"whole": ["src/core/**"],                                 a change here runs every test file
     "map": [{"paths": ["src/ui/**"], "tests": ["tests/test_ui*.py"]}],   these files run those tests
     "imports": true}                                          a Python test file importing a changed module runs

A changed test file (`match`) runs itself. A changed non-test file of the part's `inputs` (else `paths`) runs the
test files its `map` rows name, each test file whose name (without `test_`, `_test`, `.spec`, `.test`) is a part of
its path (`src/ui/legend.py` runs `tests/test_legend.py`), and with `imports` each test file importing it. One no rule
takes, a `whole` hit, no map, a map error, or an empty pick: the part runs whole, never empty. Imports `gate_core` and
`gate_history`."""
import json
import re
from pathlib import PurePosixPath

import gate_core as core
import gate_history

IMPORT = re.compile(r"^\s*(?:from\s+(\w[\w.]*)\s+import\s+(.+)|import\s+(.+))")  # a relative import: none
SUFFIX, AFFIX = re.compile(r"(?:\.(?:spec|test))?\.[^.]+$"), re.compile(r"^test_|_test$")


def name_of(test: str) -> str:
    """A test file's name for the name rule: `tests/test_legend.py` and `e2e/legend.spec.ts` are `legend`."""
    return AFFIX.sub("", SUFFIX.sub("", PurePosixPath(test).name)).lower()


def modules(path: str) -> set[str]:
    """The dotted names a Python file is imported by: `src/pkg/mod.py` is `mod`, `pkg.mod`, `src.pkg.mod`."""
    if not path.endswith(".py"):
        return set()
    parts = path[:-3].split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return {".".join(parts[k:]) for k in range(len(parts))} - {""}


def imported(lines: list[str]) -> dict[str, set[str]]:
    """Each file's imported dotted names, from `git grep -n` lines (`<sha>:<path>:<n>:<text>`): `from a import b`
    gives `a` and `a.b`."""
    out: dict[str, set[str]] = {}
    for line in lines:
        _, path, _, text = line.split(":", 3)
        if not (m := IMPORT.match(text)):
            continue
        got = out.setdefault(path, set())
        if m.group(1):
            names = [n.strip().split(" ")[0] for n in m.group(2).strip("()\\ ").split(",")]
            got |= {m.group(1)} | {f"{m.group(1)}.{n}" for n in names if n.isidentifier()}
        else:
            got |= {n.strip().split(" ")[0] for n in m.group(3).split(",")}
    return out


def read_map(part: dict, config: dict, sha: str) -> dict:
    """The part's map file at `sha`; SystemExit with the plan's words when missing or not the map's shape."""
    done = core.run(["git", "show", f"{sha}:{part['pick']}"], cwd=config["main"])
    if done.returncode:
        raise SystemExit(f"no map: {part['pick']} not at {sha[:8]}")
    try:
        table = json.loads(done.stdout)
    except ValueError as e:
        raise SystemExit(f"map not read: {part['pick']}: {e}") from e
    rows = table.get("map", []) if isinstance(table, dict) else None
    if not isinstance(rows, list) or not all(isinstance(r, dict) and isinstance(r.get("paths"), list)
                                             and isinstance(r.get("tests"), list) for r in rows):
        raise SystemExit(f"map not read: {part['pick']}: `map` is a list of {{paths, tests}}")
    return table


def choose(changed: list[str], tests: list[str], part: dict, table: dict, uses: dict[str, set[str]]) -> list[str]:
    """The test files `changed` reaches; SystemExit with the words when the part runs whole."""
    inputs = part.get("inputs") or part.get("paths") or ["*"]
    if hit := [f for f in changed if core.matches(f, table.get("whole") or [])]:
        raise SystemExit(f"{hit[0]} is under `whole`")
    names: dict[str, list[str]] = {}
    for t in tests:
        names.setdefault(name_of(t), []).append(t)
    chosen = {f for f in changed if f in set(tests)}
    for path in changed:
        if path in chosen or not core.matches(path, inputs):
            continue
        got = {t for row in table.get("map", []) if core.matches(path, row["paths"])
               for t in tests if core.matches(t, row["tests"])}
        got |= {t for p in PurePosixPath(path).parts for t in names.get(p.split(".")[0].lower(), [])}
        mods = modules(path)
        got |= {t for t, used in uses.items() if used & mods}
        if not got:
            raise SystemExit(f"no rule takes {path}")
        chosen |= got
    if not chosen:
        raise SystemExit("none picked")
    return sorted(chosen)


def pick_part(part: dict, config: dict, sha: str, changed: list[str]) -> None:
    """`picked` (the files) and `runs` (one run of them) on a part with `pick`; else `pick_text` says why it runs
    whole. Never fails the plan."""
    try:
        if not (part.get("files_cmd") and part.get("match") and part.get("junit")) or part.get("remote"):
            raise SystemExit("`pick` needs `files_cmd`, `match` and `junit`, and a part on this machine")
        table = read_map(part, config, sha)
        tests = [f for f in gate_history.tracked(sha, config["main"]) if core.matches(f, part["match"])]
        uses: dict[str, set[str]] = {}
        if table.get("imports") and (py := [t for t in tests if t.endswith(".py")]):
            done = core.run(["git", "grep", "-n", "-E", "^[[:space:]]*(from|import)[[:space:]]", sha, "--", *py],
                            cwd=config["main"])
            uses = imported(done.stdout.splitlines()) if done.returncode in (0, 1) else {}
        picked = choose(changed, tests, part, table, uses)
    except (SystemExit, OSError, KeyError, TypeError, ValueError, AttributeError) as e:
        part["pick_text"] = f"{str(e)[:120]}: runs whole"
        return
    part.update(picked=picked, runs=[picked], pick_text=f"{len(picked)} of {len(tests)} files")


def pick_text(part: dict) -> str:
    """`plan`'s words: the files picked, or why the part runs whole."""
    if "pick_text" not in part:
        return ""
    got = part.get("picked") or []
    shown = ": " + " ".join(got[:8]) + (f" +{len(got) - 8}" if len(got) > 8 else "") if got else ""
    return f" pick=({part['pick_text']}{shown})"
