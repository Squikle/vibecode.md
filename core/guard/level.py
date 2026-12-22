"""Which review a change needs, from its files alone: `of(repo, base, head)`. `levels.json` names the files; what it does
not name, and each new file, gets the full review. `kit level` adds a raise or a lower and writes `level.json`."""
import json
import re
from collections import Counter
from datetime import datetime
from fnmatch import fnmatchcase
from pathlib import Path

import common

LEVELS = ("quick", "read", "full")
KIT = "tools/kit/"  # the kit's copy in a project: one change, made by `kit deploy`
# the line `kit status` proves a copy with; its exit code alone also covers `not proven`
PROVEN = re.compile(r"KIT \S+ (in sync$|behind )")
# the names of tests. JavaScript: `it(` and `test(`, not a method such as `/ab/.test(x)`
NAMES = {".py": re.compile(r"^[ \t]*(?:async[ \t]+)?def[ \t]+(test\w*)[ \t]*\(", re.M),
         "js": re.compile(r"(?<![.\w$])(?:it|test)(?:\.(?:only|skip|fixme|fails?|todo|concurrent))*"
                          r"(?:\.each\b[\s\S]*?[)`])?\(\s*(?P<q>['\"`])((?:\\.|(?!(?P=q)).)+)(?P=q)")}


def of(repo, base: str, head: str) -> dict:
    """The shape of `level.json` for what changed from `base` (the merge base) to `head`. `repo`: the batch's lane."""
    lists = json.loads((Path(__file__).parent / "levels.json").read_text(encoding="utf-8"))
    ours, own = common.settings(), common.engine().OWN
    fields = common.git("diff", "--name-status", "--no-renames", "-z", base, head, cwd=repo).split("\0")
    rows = [(path, status[0]) for status, path in zip(fields[::2], fields[1::2])]
    proven = any(p.startswith(KIT) for p, _ in rows) and _proven(repo, head)

    def judge(path, status):
        """(level, does nobody lower it, why) of one file."""
        if path.startswith(KIT):
            return ("quick", False, "the kit's copy, equal to its branch") if proven else (
                "full", True, "the kit's copy, and `kit status` does not prove it")
        if _fits(path.lower(), [x.lower() for x in (*lists["fixed"], *ours["fixed"], *own["guarded"])]):
            return "full", True, "a guard"  # on Windows `.OpenCode/` is the same folder
        if _fits(path, own["generated"]):
            return "full", True, "an agent file, not proven to be what `kit roles gen` makes"
        if status == "A":
            return "full", False, "a new file"
        if _fits(path, lists["quick"]):
            return "quick", False, "names and prices"
        if _is_test(path, lists):
            return "full", False, "a test"
        return ("read", False, "text") if _fits(path, ours["docs"]) else ("full", False, "logic")

    found = sorted(((path, *judge(path, status)) for path, status in rows),
                   key=lambda x: (-LEVELS.index(x[1]), not x[2], x[0]))
    tests = [(p, s) for p, s in rows if _is_test(p, lists) and not (proven and p.startswith(KIT))]
    gone = _gone(repo, base, head, lists, proven, [p for p, s in tests if s == "D"]) if tests else []
    why = [f"{path}: {text}" for path, _, _, text in found]
    return {"head": head, "level": "full" if gone or not found else found[0][1],
            "fixed": bool(gone) or any(x[2] for x in found), "why": ["a test is gone"] * bool(gone) + why,
            "tests_edited": [p for p, s in tests if s != "A"], "tests_gone": gone, "raised": None, "lowered": None}


def _fits(path, patterns):
    """`x/` is a folder with all in it, anything else a pattern whose `*` also takes a `/`."""
    return any(path.startswith(p) if p.endswith("/") else fnmatchcase(path, p) for p in patterns)


def _is_test(path, lists):
    return _fits(path.rsplit("/", 1)[-1], lists["tests"])


def _proven(repo, head):
    """Does `kit status` say that the copy in this lane is a commit of the kit's branch? It reads the lane's files."""
    if common.git("rev-parse", "HEAD", cwd=repo) != head or common.git("status", "--porcelain", "--", KIT, cwd=repo):
        return False
    done = common.run([*common.kit_cmd(), "status", repo], 120, cwd=common.main_checkout())
    return done.returncode == 0 and bool(PROVEN.match((done.stdout.splitlines() or [""])[0]))


def _gone(repo, base, head, lists, proven, deleted):
    """The tests `base` has and `head` has not, by name: one that moved to another file is not gone. A deleted file in
    which no name was found stands for itself."""
    paths = [f":(glob)**/{p}" for p in lists["tests"]] + ([f":(exclude){KIT}"] if proven else [])
    text = common.git("diff", "--no-renames", "--no-color", "--no-ext-diff", "--no-textconv", "--text", "-U1000000",
                      "--src-prefix=a/", "--dst-prefix=b/", base, head, "--", *paths, cwd=repo)
    old, new, named = Counter(), Counter(), set()
    for part in re.split(r"^diff --git ", text, flags=re.M)[1:]:
        top, _, body = part.partition("\n@@ ")
        lines = body.split("\n")[1:]
        path = next((x[6:].rstrip("\t") for x in top.split("\n") if x.startswith(("--- a/", "+++ b/"))), "")
        before = _names(path, [x[1:] for x in lines if x[:1] in ("-", " ")])
        old.update(before)
        new.update(_names(path, [x[1:] for x in lines if x[:1] in ("+", " ")]))
        if before:
            named.add(path)
    return sorted({*(old - new), *(p for p in deleted if p not in named)})


def _names(path, lines):
    if path.endswith(".py"):
        return NAMES[".py"].findall("\n".join(lines))
    code = "\n".join(x for x in lines if not x.lstrip().startswith(("//", "*", "/*")))
    return [m[2] for m in NAMES["js"].finditer(code)]


def level(batch: str, up=None, down=None, why=None) -> int:
    from branch import state
    rec = (state.of(batch) or {}).get("batch")
    if not rec or not rec["tree"]:
        common.refuse(f"no open batch {batch} with a lane", "kit batch lists them")
    head = common.git("rev-parse", "--verify", f"refs/heads/{rec['branch']}^{{commit}}")
    base = common.git("merge-base", "refs/heads/main", head)
    if base == head:
        common.refuse(f"{rec['branch']} has no commit of its own", "commit your work first")
    with common.lock(f"level-{batch}"):
        file = common.work() / batch / "level.json"
        old = common.read(file) or {"head": None, "raised": None, "lowered": None}
        got = of(rec["tree"] if Path(rec["tree"]).is_dir() else common.main_checkout(), base, head)
        got["raised"], got["lowered"] = old["raised"], old["lowered"] if old["head"] == head else None
        said = {"level": up or down, "why": why, "at": datetime.now().isoformat(timespec="seconds")}
        if up:  # free, and it stays
            got["raised"], got["lowered"] = said, None
        now = max(got["level"], (got["raised"] or got)["level"], key=LEVELS.index)
        if down:  # for this head alone
            if not (why or "").strip():
                common.refuse("a lower level needs its reason", f'kit level {batch} --lower {down} --why "<text>"')
            if got["fixed"]:
                common.refuse(f"nobody lowers {batch}: {got['why'][0]}", "let it be reviewed, or take that out of the batch")
            if LEVELS.index(down) >= LEVELS.index(now):
                common.refuse(f"{batch} is at {now}, and {down} is not lower", f"kit level {batch} --raise {down}")
            got["lowered"] = said
        got["level"] = got["lowered"]["level"] if got["lowered"] else now
        common.write(file, got)
    print(f"LEVEL {batch} {got['level']} fixed={'yes' if got['fixed'] else 'no'} head={head[:12]}")
    for word, names in (("edited", got["tests_edited"]), ("gone", got["tests_gone"])):
        for name in names:
            print(f"  test {word}: {name}")
    return 0
