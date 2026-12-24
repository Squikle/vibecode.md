"""What a batch changed: from which commit to which, its files and what kind each is. For `kit pack` and `kit prove`; both only
read commits, so neither looks into the lane's folder."""
import re
from pathlib import Path

import common
from branch import shared
from pack import reading

HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
LISTS = (".kit/ci.json", ".kit/known-reds.json", ".kit/blind-ok.json")  # they judge a gate
LOCKS = {"package-lock.json", "pnpm-lock.yaml", "yarn.lock", "uv.lock", "poetry.lock", "Cargo.lock", "go.sum", "composer.lock", "Gemfile.lock"}
DATA = (".md", ".json", ".csv", ".txt")
HELPER = re.compile(r"(?:^|/)(?:tests?|testing|__tests__|__snapshots__|__mocks__|mocks|__fixtures__|fixtures|tests?[_-]?data)/"  # what tests use, data too
                    r"|(?:^|[/_.-])[tT]est[._-]?(?:[kK]it|[uU]tils?|[hH]elpers?)[./]|\.(?:fixtures?|mocks?)\.\w+$")
# What a user may have set in their own git, set back: a diff reads the same on every machine
PLAIN = ("--no-color", "--no-ext-diff", "--no-textconv", "--no-relative", "--src-prefix=a/", "--dst-prefix=b/", "--inter-hunk-context=0",
         "--diff-algorithm=myers", "--indent-heuristic", "--submodule=short", "--ignore-submodules=none")
ALONE = ("--no-pager", "-c", "core.attributesFile=")  # a list of their own may call a kind of file binary, for `git grep` too


def of(batch):
    """(the batch, the commit it began at, its head). One that is in `main` already: as it was handed in."""
    b = shared.need(batch)
    ready = b["ready"] or {}
    head = shared.tip(b)
    if not head:
        common.refuse(f"{batch} has no commit: its folder is gone", "kit batch lists the batches that have one")
    base = shared.git("merge-base", "refs/heads/main", head).stdout.strip()
    if base == head and ready.get("head") == head:
        base = ready["base"]
    if not base or base == head:
        common.refuse(f"{batch} has no commit of its own" if base else f"{batch} and main share no commit", "commit the work first")
    return b, base, head


def ask(*args, renames=False):
    return shared.told(*ALONE, "diff", *PLAIN, "-M" if renames else "--no-renames", *args)


def diff(base, head, *paths, lines=0, renames=False):
    return ask(f"-U{lines}", base, head, "--", *paths, renames=renames)


def moved(base, head):
    """{the new name of a renamed file: its old one}."""
    said = ask("--name-status", "--diff-filter=R", "-z", base, head, renames=True).split("\0")
    return {new: old for old, new in zip(said[1::3], said[2::3])}


def files(base, head):
    """{path: (lines in, lines out)}; ("-", "-") for a binary one."""
    rows = [x.split("\t", 2) for x in ask("--numstat", "-z", base, head).split("\0") if x]
    return {path: (a, r) for a, r, path in rows}


def text(commit, path):
    """A file at a commit; "" where it has none."""
    done = shared.git("show", f"{commit}:{path}")
    return "" if done.returncode else done.stdout.removeprefix("﻿")


def is_test(path):
    """A test, or what a test leans on: a helper, a fixture, a snapshot, what sets its runner up."""
    return reading.is_test(path) or bool(reading.RUNNER.search(path) or HELPER.search(path))


def order(path):
    """(0 code, 1 what builds and runs it, 2 tests, 3 data and docs; the path)."""
    if path.endswith(DATA):
        return 3, path
    return (2 if is_test(path) else 0 if reading.CODE.search(path) else 1), path


def hunks(said):
    """[(file, [(old line, text out)], [(new line, text in)])] of a `-U0` diff; the file is the new name, or the old one of a file that is gone."""
    out, file, ahead, old, new = [], "", False, 0, 0
    for line in said.split("\n"):
        if line.startswith("diff --git "):
            file, ahead = "", True
        elif line.startswith(("--- ", "+++ ")) and ahead:
            name = line[4:].rstrip("\t").strip('"')
            file = file if name == "/dev/null" else name[2:]
        elif m := HUNK.match(line):
            ahead = False
            out.append((file, [], []))
            old, new = int(m[1]), int(m[3])
        elif out and not ahead and line[:1] == "-":
            out[-1][1].append((old, line[1:].rstrip("\r")))
            old += 1
        elif out and not ahead and line[:1] == "+":
            out[-1][2].append((new, line[1:].rstrip("\r")))
            new += 1
    return out


def secret(path):
    """Does its name say that it may hold a key? No agent reads such a file."""
    return any(Path(path).match(x) for x in common.SECRETS)
