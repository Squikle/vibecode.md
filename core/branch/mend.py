"""`kit mend`: the small mistakes that a reviewer found and could put right go into the lane as one commit. This code makes
it; the reviewer's own right to edit stays `.work/**`. Only on top of its own verdict "ready", at the very commit it judged,
only in files that the job changed, never in a test or a guard, and one mend for one review. The gate runs again.
Shut: nobody would read such a mend, so `mend` refuses at its first line, and nothing below that is reached."""
import os
import tempfile
from pathlib import Path

import common
from branch import check, core_change, ready, records, shared

SHUT = "no mend goes in unread", "name it in the review"
LINES = 20  # changed ones: each taken out and each put in counts
BACK = "or leave it to the builder: kit review {} --verdict changes"


def mend(batch: str, patch: str) -> int:
    common.refuse(*SHUT)
    file, me = Path(patch).resolve(), os.environ.get("OPENCODE_SESSION_ID")
    if not me or me != common.engine().session_id("reviewer", batch):
        common.refuse(f"kit mend is for the reviewer of {batch}", "its builder commits in the lane")
    if not file.is_file():
        common.refuse(f"no file {file}", "git diff > .work/<batch>/mend.patch, in a clone at the head you judged")
    with common.lock(f"ready-{batch}", 60), common.lock("merge", 60):  # no merge takes the old head meanwhile
        b = shared.need(batch)
        if b["below"] in ("queued", "merged", "closed"):
            common.refuse(f"{batch} is {b['below']}", f"kit batch {batch}")
        tree = Path(b["tree"])
        base, head = ready._commits(batch, tree)
        last = _verdict(b, head, me)
        new = _made(tree, base, head, file, batch, last)
        shared.told("merge", "-q", "--ff-only", new, cwd=tree)
        level, here, n = ready._level(batch, new), shared.folder(batch), last["n"] + 1
        while (here / f"review-{n}.md").exists():
            n += 1
        said, text = common.read(here / last["file"]) or "", _text(file).decode("utf-8", "replace").replace("\r\n", "\n")
        common.write(here / f"review-{n}.md", f"{said.rstrip()}\n\n## Mended by its reviewer\n\n```diff\n{text.strip()}\n```\n")
        common.write(here / f"review-{n}.json", {
            "id": batch, "n": n, "head": new, "level": level["level"], "verdict": "ready", "file": f"review-{n}.md", **records.stamp(),
            "by": me, "base": base, **({"core": last["core"]} if "core" in last else {}), "mend": {"of": head, "files": shared.told("diff", "--name-only", "-z", head, new).split("\0")[:-1]}})
        common.write(here / "ready.json", {**{k: v for k, v in b["ready"].items() if k != "answers"}, "base": base, "head": new, **records.stamp()})
        check.launch(batch, new, tree)
    ready.beside(batch, new)
    print(f"MENDED {batch} head={new[:12]}, its gate runs; the merge follows it")
    shared.tick()
    return 0


def _verdict(b: dict, head: str, me: str) -> dict:
    """The review that this mend goes with."""
    batch, every = b["id"], records.verdicts(b["id"])
    last = every[-1] if every else {}
    if last.get("head") != head or last.get("by") != me:
        common.refuse(f"no verdict of yours at {head[:12]}", f"judge it first: kit review {batch} --head {head[:12]} --verdict ready --file <review.md>")
    if last["verdict"] != "ready":
        common.refuse(f"review {last['n']} asks for changes", "the builder makes them, these too")
    if last.get("mend"):
        common.refuse(f"{batch} was mended once since its review", f"judge {head[:12]} anew, {BACK.format(batch)}")
    if (b["ready"] or {}).get("head") != head:
        common.refuse(f"{head[:12]} was not handed in", f"its builder: kit ready {batch}")
    return last


def _made(tree: Path, base: str, head: str, file: Path, batch: str, last: dict) -> str:
    """The commit with the patch, on top of `head` and in no branch yet. Every refusal is here."""
    from guard import level
    new = _tree(tree, head, file)
    rows = [x.split("\t", 2) for x in shared.told("diff", "--numstat", "-z", "--no-renames", head, new).split("\0")[:-1]]
    kinds = [x.split() for x in shared.told("diff", "--raw", "-z", "--no-renames", head, new).split("\0")[::2] if x]
    back = BACK.format(batch)
    if not rows:
        common.refuse("the patch changes nothing", "say in the review what is left")
    if odd := [name for out, _, name in rows if out == "-"] or [x for x in kinds if x[4] != "M" or x[0][1:] != x[1]]:
        common.refuse("a mend changes lines of text files that are there, and nothing else" + f": {odd[0]}" * isinstance(odd[0], str), back)
    if (lines := sum(int(x) for row in rows for x in row[:2])) > LINES:
        common.refuse(f"the patch changes {lines} lines, a mend at most {LINES}", back)
    theirs = set(shared.told("diff", "--name-only", "-z", "--no-renames", base, head).split("\0"))
    if odd := [name for *_, name in rows if name not in theirs]:
        common.refuse(f"{batch} does not change {shared.names(odd)}", back)
    if core_change.on_vibecode() and (odd := [name for *_, name in rows if core_change.RULES.match(name.casefold())]):
        common.refuse(f"nobody would read it, and on vibecode itself its builder makes the change: {shared.names(odd)}", back)
    commit = shared.told("commit-tree", "-p", head, "-m", f"Mend what review {last['n']} of {batch} found small.", new).strip()
    judged = level.of(tree, head, commit)
    if judged["tests_edited"] or judged["fixed"]:
        common.refuse(f"no mend in a test or a guard: {shared.names(judged['tests_edited'] or judged['why'][:1])}", back)
    return commit


def _text(file: Path) -> bytes:
    """The patch in UTF-8: Windows PowerShell writes `>` in UTF-16."""
    raw = file.read_bytes()
    return raw.decode("utf-16", "replace").encode("utf-8") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.removeprefix(b"\xef\xbb\xbf")


def _tree(tree: Path, head: str, file: Path) -> str:
    """`head` with the patch, in an index of its own. A shell may have written it with other line ends."""
    text = _text(file)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as own:
        env, form = {**os.environ, "GIT_INDEX_FILE": str(Path(own) / "index")}, Path(own) / "patch"
        for body in dict.fromkeys((text, text.replace(b"\r\n", b"\n"))):
            form.write_bytes(body)
            shared.told("read-tree", head, env=env)
            if not (done := shared.git("apply", "--cached", "--whitespace=nowarn", form, env=env)).returncode:
                return shared.told("write-tree", env=env).strip()
    common.refuse(f"the patch does not fit {head[:12]}: {shared.said(done)}", "make it with git diff, in a clone at that commit")
