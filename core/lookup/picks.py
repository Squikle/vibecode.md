"""Which tests `kit test` runs: its own options told from the runner's, each path mapped to the folder it runs from, and
for a changed file that is no test the tests that name it."""
import fnmatch
import re
from pathlib import Path

from lookup import texts

CHOOSING = {"-k", "-m", "-p", "-o", "-c", "--rootdir", "--confcutdir", "--deselect", "--ignore", "--ignore-glob"}
VALUED = CHOOSING | {"-W", "-n", "-s", "-t", "--basetemp", "--junitxml", "--junit-xml"}
OWN = {"--repo": "repo", "--in": "inside", "--python": "python"}  # `kit test`'s own options with a value
FLAGS = ("--all", "--why", "--pytest")
CASE = re.compile(r"^(.+?\.py):(\w.*)$")  # `x.py:case`: `::` with one colon
TEST_FILES = ("test_*.py", "*_test.py")  # a test file's name; any other file given is a changed file
COMMON = 3  # a name more files share is too common to find a file's tests by: a longer path tail is the needle


def split(argv):
    """`kit test`'s own options out of the runner's args: `(options, flags, rest)`."""
    options, flags, rest = dict.fromkeys(OWN.values()), set(), []
    items = iter(argv)
    for arg in items:
        name, eq, value = arg.partition("=")
        if name in OWN:
            options[OWN[name]] = value if eq else next(items, "")
            if not options[OWN[name]]:  # else the whole discovery would run in place of what was meant
                texts.bad(f"{name} needs a value", f"kit test {name} <value>")
        elif arg in FLAGS:
            flags.add(arg)
        else:
            rest.append(arg)
    return options, flags, rest


def path_at(args):
    """The places of the path args: not an option, not an option's value (`-k test_x.py` stays)."""
    return [k for k, arg in enumerate(args) if not arg.startswith("-") and (k == 0 or args[k - 1] not in VALUED)]


def choosing(args):
    """Those of pytest's args that say which tests it takes. The others may write a report, which a second call spoils."""
    def is_one(arg):
        return (arg.partition("=")[0] if arg.startswith("--") else arg[:2]) in CHOOSING
    return [arg for k, arg in enumerate(args) if is_one(arg) or k and args[k - 1] in CHOOSING]


def test_path(arg, run, prefix, tests):
    """`arg` as a path from `run` (the tree's `prefix` folder): `<prefix>/x`, `./x` and `x` give `x`; a bare name the
    one test file that ends in it; `x.py:case` gives `x.py::case`. One that is nowhere stays as given."""
    file, sep, case = arg.partition("::")
    if not sep and (one := CASE.match(arg)):
        file, sep, case = one[1], "::", one[2]
    if Path(file).is_absolute():
        return file + sep + case
    rel = file.replace("\\", "/").removeprefix("./")
    rel = rel[len(prefix) + 1:] if prefix and rel.startswith(prefix + "/") else rel
    named = [t for t in tests if t.endswith("/" + rel)]
    found = rel if (run / rel).exists() else named[0] if len(named) == 1 else None
    return found + sep + case if found else arg


def test_paths(args, run, prefix, tests):
    at = set(path_at(args))
    return [test_path(arg, run, prefix, tests) if k in at else arg for k, arg in enumerate(args)]


def must_be_there(args, run, tests):
    for arg in (args[k] for k in path_at(args)):
        file = arg.partition("::")[0]
        if not (run / file).exists():  # an absolute path joins as itself
            near = texts.nearest(file, tests)
            texts.bad(f"no such test path: {arg}" + f"; nearest: {', '.join(near)}" * bool(near), "name one that is there")


def ran(args):
    """The first line: the paths the runner got, as they are from its folder."""
    return "ran: " + (" ".join(args[k] for k in path_at(args)) or "(no path: the runner's own discovery)")


def unreached(folder, run, tests):
    """A row on the test files under `folder` that unittest passes over without a word, or none: it enters only a folder
    with an `__init__.py`, and takes only `test*.py`."""
    top, out = (run / folder).resolve(), []
    for path in ((run / t).resolve() for t in tests if is_test(t)):
        between = [p for p in path.parents if p.is_relative_to(top) and p != top] if path.is_relative_to(top) else None
        if between is not None and path.is_file() and (
                not path.name.startswith("test") or any(not (p / "__init__.py").is_file() for p in between)):
            out.append(path.relative_to(top).as_posix())
    more = f", +{len(out) - texts.NEAREST} more" if len(out) > texts.NEAREST else ""
    return [f"  not run: {', '.join(out[:texts.NEAREST])}{more} (unittest enters only a folder with an __init__.py and takes "
            "only test*.py: name them, or use --pytest)"] if out else []


def needle(rel, every):
    """`rel`'s shortest path tail (its name first) held by at most `COMMON` of `every`: a test that names it names this
    file, not one of many alike (`AGENTS.md`, `README.md`)."""
    parts = rel.split("/")
    for n in range(1, len(parts) + 1):
        tail = "/".join(parts[-n:])
        if sum(f == tail or f.endswith("/" + tail) for f in every) <= COMMON:
            return tail
    return rel


def is_test(rel):
    """A test file: `test_*.py`, or `*_test.py` in a `tests`/`test` folder (elsewhere that is a tool)."""
    path = Path(rel)
    return fnmatch.fnmatch(path.name, TEST_FILES[0]) or \
        (fnmatch.fnmatch(path.name, TEST_FILES[1]) and bool({"tests", "test"} & set(path.parts[:-1])))


def named(args, run, every, tests):
    """`args` with each changed file (a file that is no test) replaced by the `tests` whose text names it (`needle`; a
    `.py` also by its module in an import line), a line per test added and per changed file no test names, and those
    files."""
    at, out, rows, lost, added, read = set(path_at(args)), [], [], [], {}, {}
    tests = [t for t in tests if is_test(t)]
    for k, arg in enumerate(args):
        if k not in at or "::" in arg or not (run / arg).is_file() or is_test(arg):
            out.append(arg)
            continue
        rel = Path(arg).as_posix()
        tail, stem = needle(rel, every), Path(rel).stem
        said = re.compile(r"(?<![\w.-])" + re.escape(tail) + r"(?![\w-])")
        imported = re.compile(r"^[ \t]*(?:from|import)[ \t][^\n]*\b" + re.escape(stem) + r"\b", re.M)
        hit = False
        for t in tests:
            if t not in read:  # each test read once; one deleted but still tracked reads as empty
                read[t] = (run / t).read_text(encoding="utf-8", errors="replace") if (run / t).is_file() else ""
            why = f"it names {tail}" if said.search(read[t]) else \
                f"it imports {stem}" if rel.endswith(".py") and imported.search(read[t]) else ""
            if why:
                hit = added.setdefault(t, f"added {t}: {why} (touched {rel})") is not None
        if not hit:
            rows.append(f"touched {rel}: no test names {tail}")
            lost.append(rel)
    return out + [t for t in added if t not in out], [*added.values(), *rows], lost
