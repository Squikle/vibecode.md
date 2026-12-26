"""Which review a change needs, from its files alone: `of(repo, base, head)`. `levels.json` names the files; what it does
not name, and each new file, gets the full review. `kit level` adds a raise or a lower and writes `level.json`."""
import json
import re
from collections import Counter
from datetime import datetime
from fnmatch import fnmatchcase
from pathlib import Path

import common
from guard import skips

LEVELS = ("quick", "read", "full")
KIT = "tools/kit/"  # where the kit lies in the hidden folder; the project itself holds none
CODE = re.compile(r"\.(?:py|[cm]?[jt]sx?|go|rs|java|kt|cs|rb|php|swift|c|cc|cpp|h|vue|svelte)$", re.I)
BESIDE = re.compile(r"(?:^|/)(?:tests?|__tests__|e2e|spec)/|(?:^|[/_.-])(?:tests?|specs?)[_.-][^/]*$|[_.-](?:tests?|specs?)\.\w+$|[a-z0-9](?:Tests?|Spec)\.\w+$")  # a test, or what one stands on


def of(repo, base: str, head: str) -> dict:
    """The shape of `level.json` for what changed from `base` (the merge base) to `head`. `repo`: the batch's lane."""
    lists = json.loads((Path(__file__).parent / "levels.json").read_text(encoding="utf-8"))
    ours, own = common.settings(), common.engine().OWN
    fields = common.git("diff", "--name-status", "--no-renames", "-z", base, head, cwd=repo).split("\0")
    rows = [(path, status[0]) for status, path in zip(fields[::2], fields[1::2])]
    docs = common.docs_folder() + "/"

    def judge(path, status):
        """(level, does nobody lower it, why) of one file."""
        if re.search(r"~\d", path):
            return "full", True, "Windows may open another file by this name (`KIT~1`)"
        if common.OF and (not path.startswith(docs) or path.rsplit("/", 1)[-1].casefold() in ("agents.md", "claude.md")):
            return "full", True, "a file of vibecode itself: the kit, its settings, guards or roles"
        def among(names):  # on Windows `.OpenCode/` is the same folder
            return _fits(path.casefold(), [x.casefold() for x in names])
        if among([KIT, *lists["fixed"], *ours["fixed"], *own["guarded"]]):
            return "full", True, "a guard"
        if among(own["generated"]):
            return "full", True, "an agent file, not proven to be what `kit roles gen` makes"
        if among(common.engine().LOADS):
            return "full", True, "the coding tool loads it by itself"
        if status == "A":
            return "full", False, "a new file"
        if _fits(path, lists["quick"]):
            return "quick", False, "names and prices"
        if _is_test(path, lists):
            return "full", False, "a test"
        return ("read", False, "text") if _fits(path, ours["docs"]) else ("full", False, "logic")

    found = sorted(((path, *judge(path, status)) for path, status in rows),
                   key=lambda x: (-LEVELS.index(x[1]), not x[2], x[0]))
    tests = [(p, s) for p, s in rows if _is_test(p, lists)]
    gone, off = _lost(repo, base, head, lists, [p for p, s in tests if s == "D"]) if tests else ([], [])
    off = sorted({*off, *(p for p, s in rows
                          if skips.switches(p, lambda: "" if s == "A" else _text(repo, base, p), lambda: "" if s == "D" else _text(repo, head, p)))})
    why = ["a test is gone"] * bool(gone) + ["a test is skipped"] * bool(off) + [f"{path}: {text}" for path, _, _, text in found]
    return {"head": head, "level": "full" if gone or off or not found else found[0][1],
            "fixed": bool(gone or off) or any(x[2] for x in found), "why": why, "tests_edited": [p for p, s in tests if s != "A"],
            "tests_gone": gone, "tests_skipped": off, "no_test": [] if any(_beside(p, lists) for p, _ in rows) else
            [p for p, _ in rows if CODE.search(p) and not p.startswith((KIT, ".kit/")) and not _fits(p, (*own["guarded"], *own["generated"]))],
            "raised": None, "lowered": None}


def _beside(path, lists):
    return _is_test(path, lists) or bool(BESIDE.search(path))


def _fits(path, patterns):
    """`x/` is a folder with all in it, anything else a pattern whose `*` also takes a `/`."""
    return any(path.startswith(p) if p.endswith("/") else fnmatchcase(path, p) for p in patterns)


def _is_test(path, lists):
    return _fits(path.rsplit("/", 1)[-1], lists["tests"])


def _text(repo, commit, path):
    """The commit has this file: git failing to show it is a refusal, never an empty file, in which no test is switched off."""
    return common.git("show", f"{commit}:{path}", cwd=repo)


def _lost(repo, base, head, lists, deleted):
    """(gone, skipped), by name. Gone: `base` has the test and `head` has not; one that moved to another file is not gone, and
    a deleted file in which no name was found stands for itself. Skipped: it ran before, and now it is there and does not run,
    or only on a condition; one behind a comment sign is both."""
    paths = [f":(glob)**/{p}" for p in lists["tests"]]
    text = common.git("diff", "--no-renames", "--no-color", "--no-ext-diff", "--no-textconv", "--text", "-U1000000",
                      "--src-prefix=a/", "--dst-prefix=b/", base, head, "--", *paths, cwd=repo)
    old, new, named, still, ran = Counter(), Counter(), set(), set(), {skips.OFF: Counter(), skips.MAYBE: Counter()}
    for part in re.split(r"^diff --git ", text, flags=re.M)[1:]:
        top, _, body = part.partition("\n@@ ")
        lines = body.split("\n")[1:]
        path = next((x[6:].rstrip("\t") for x in top.split("\n") if x.startswith(("--- a/", "+++ b/"))), "")
        was, now = ([x[1:] for x in lines if x[:1] in (sign, " ")] for sign in "-+")
        before = skips.names(path, was)
        old.update(before)
        new.update(skips.names(path, now))
        if before:
            named.add(path)
        runs = skips.python if path.endswith(".py") else skips.script
        for side, sign in ((was, 1), (now, -1)):
            for name, state in runs("\n".join(side)):
                for least in ran:
                    ran[least][name] += sign * (state > least)
                if sign < 0:
                    still.add(name)
        still.update(re.findall(r"^[ \t]*#.*?\bdef[ \t]+(test\w*)", "\n".join(now), re.M) if path.endswith(".py")
                     else (m[2] for m in skips.NAMES["js"].finditer("\n".join(now))))
    lost = old - new
    off = {name for name in old if max(x[name] for x in ran.values()) > lost[name] or (lost[name] and name in still)}
    return sorted({*lost, *(p for p in deleted if p not in named)}), sorted(off)


def level(batch: str, up=None, down=None, why=None) -> int:
    from branch import state
    rec = (state.of(batch) or {}).get("batch")
    if not rec or not rec["tree"]:
        common.refuse(f"no open batch {batch} with a lane", "kit batch lists them")
    from branch import shared
    head = shared.tip(shared.need(batch)) or common.refuse(f"{batch} has no commit", "kit batch lists them")
    base = common.git("merge-base", "refs/heads/main", head, cwd=common.main_checkout())
    if base == head:
        common.refuse(f"{batch} has no commit of its own", "commit your work first")
    with common.lock(f"level-{batch}"):
        file = common.work() / batch / "level.json"
        old = common.read(file) or {"head": None, "raised": None, "lowered": None}
        got = of(rec["tree"] if Path(rec["tree"]).is_dir() else common.main_checkout(), base, head)
        got["raised"], got["lowered"] = old["raised"], old["lowered"] if old["head"] == head and (old["lowered"] or {}).get("level") != LEVELS[0] else None
        said = {"level": up or down, "why": why, "at": datetime.now().isoformat(timespec="seconds")}
        if up:  # free, and it stays: a smaller one takes nothing from it
            got["raised"], got["lowered"] = max(said, got["raised"] or said, key=lambda x: LEVELS.index(x["level"])), None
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
    for word, names in (("test edited", got["tests_edited"]), ("test gone", got["tests_gone"]), ("test skipped", got["tests_skipped"]), ("changed, and no test did", got["no_test"])):
        for name in names:
            print(f"  {word}: {name}")
    return 0
