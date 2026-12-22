"""`kit ready`: the builder's last word on a commit. Every refusal comes before the first record."""
import hashlib
import re
from pathlib import Path

import common
from branch import check, shared

HEADINGS = ("## What changed", "## Try", "## Removed tests")
KIT = "tools/kit/"


def ready(batch: str) -> int:
    shared.modern_git()
    b = shared.need(batch)
    if b["below"] in ("queued", "merged", "closed"):
        common.refuse(f"{batch} is {b['below']}", f"kit batch {batch}")
    with common.lock(f"ready-{batch}"):
        tree = Path(b["tree"])
        base, head = _commits(batch, b["branch"], tree)
        report = _report(batch)
        _kit_files(tree, base, head)
        gone = _level(batch, head)["tests_gone"]
        lines = removed(report)
        if lost := [name for name in gone if name not in lines]:
            common.refuse(f"tests gone and not named: {shared.names(lost)}",
                          'under "## Removed tests", for each: - <old> -> <new>, or - <old> -> none: <why>')
        if before := shared.hook("before_ready"):
            if reasons := before(b):
                common.refuse(f"the project says: {'; '.join(reasons)}", f"see to each, then kit ready {batch}")
        line = f"READY FOR REVIEW {batch} base={base[:12]} head={head[:12]}"
        old = common.read(shared.folder(batch) / "ready.json")
        new = {"id": batch, "base": base, "head": head, "round": 1 + len(verdicts(batch, "changes")),
               "needs_yes": [name for name in gone if lines[name] == "none"], "at": shared.now()}
        new["asked_at"] = _asked_at(new["needs_yes"], old or {})
        if again := bool(old) and old["head"] == head:  # the report may say something else now: it is in no commit
            new |= {"round": old["round"], "at": old["at"]}
            if new == old:
                print(line)
                return 0
        common.write(shared.folder(batch) / "ready.json", new)
        if not again:
            check.launch(batch, head, tree)  # says so itself when it cannot: rule `regate` tries again
    print(line)
    shared.tick()
    return 0


def verdicts(batch: str, verdict: str | None = None) -> list[dict]:
    """The reviews on record, the oldest first."""
    found = [common.read(p) for p in shared.folder(batch).glob("review-*.json") if re.fullmatch(r"review-\d+", p.stem)]
    return sorted((x for x in found if verdict in (None, x["verdict"])), key=lambda x: x["n"])


def _asked_at(names: list[str], old: dict) -> str | None:
    """The time from which the owner's yes counts: a name the last record did not ask for makes it anew."""
    if not names:
        return None
    return old.get("asked_at") if set(names) <= set(old.get("needs_yes", [])) and old.get("asked_at") else shared.now()


def removed(report: str) -> dict[str, str]:
    """{old test: its new name, or "none"}, from the lines under the third heading. A "none" needs its why."""
    out, on = {}, False
    for line in report.splitlines():
        if line.startswith("## "):
            on = line.strip() == HEADINGS[2]
        elif on and (row := re.match(r"\s*[-*]\s+(.+?)\s+->\s+(\S.*)", line)):
            old, new = (x.strip().strip("`") for x in row.groups())
            if not re.match(r"none\b", new):
                out[old] = new
            elif re.match(r"none\s*:\s*\S", new):
                out[old] = "none"
    return out


def _commits(batch: str, branch: str, tree: Path) -> tuple[str, str]:
    """(merge base with main, head) of a lane that is ready to be judged."""
    if not tree.is_dir():
        common.refuse(f"the lane {tree} is gone", f"git worktree add {tree} {branch}")
    if (on := shared.git("branch", "--show-current", cwd=tree).stdout.strip()) != branch:
        common.refuse(f"the lane is on {on or 'no branch'}, not on {branch}", f"git switch {branch} in {tree}")
    if files := shared.dirty(tree):
        common.refuse(f"not committed: {shared.names(files)}", f"commit or remove them, then kit ready {batch}")
    head = shared.sha("HEAD", tree)
    if shared.in_main(head):
        common.refuse(f"{branch} has no commit of its own", "commit your work first")
    base = shared.git("merge-base", "refs/heads/main", head).stdout.strip()
    if not base:
        common.refuse(f"{branch} and main share no commit", "start it from main")
    if files := shared.compose("refs/heads/main", head)[1]:
        common.refuse(f"{batch} conflicts with main in {shared.names(files)}",
                      f"in its lane, git merge main, then kit ready {batch}")
    return base, head


def _report(batch: str) -> str:
    path = shared.folder(batch) / "report.md"
    text = common.read(path) or ""
    have = {x.strip() for x in text.splitlines()}
    if missing := [x for x in HEADINGS if x not in have]:
        common.refuse(f"{path} lacks {', '.join(missing)}", "write them; nothing removed: say none")
    return text


def _kit_files(tree: Path, base: str, head: str) -> None:
    """The project's copy of the kit is changed by `kit deploy` alone. The lane is clean, so its files are the head's;
    the manifest is the lane's too, for a deploy brings its own."""
    if not shared.told("diff", "--name-only", base, head, "--", KIT):
        return
    want = (common.read(tree / KIT / "manifest.json") or {}).get("files", {})
    have = shared.told("ls-files", "-z", "--", KIT, cwd=tree).split("\0")
    have = {x.removeprefix(KIT) for x in have if x} - {"manifest.json"}
    odd = [x for x in sorted(have | set(want)) if x not in have or want.get(x) != hashlib.sha256(
        (tree / KIT / x).read_bytes().replace(b"\r\n", b"\n")).hexdigest()]
    if odd:
        common.refuse(f"{KIT} is a copy, changed here: {shared.names(odd)}", "change it in the kit, then kit deploy")


def _level(batch: str, head: str) -> dict:
    done = shared.kit("level", batch)
    level = common.read(shared.folder(batch) / "level.json")
    if done.returncode or not level or level["head"] != head:
        common.refuse(f"no review level for {head[:12]}: {shared.said(done)}", f"kit level {batch} says more")
    return level
