"""`kit ready`: the builder's last word on a commit. Every refusal comes before the first record."""
import os
import re
import sys
from pathlib import Path

import common
from branch import asks, check, land, missing, records, shared, state, to_try, why
from plan import rows
from view import ask

HEADINGS = ("## What changed", "## Try", "## Removed tests", missing.HEAD)
LISTS = ".kit/known-reds.json", ".kit/blind-ok.json"  # what the gate lets pass
BESIDE = "prove", "pack", "walk"  # in this order: the pack holds what `prove` found
PARTS = {"prove": "pack"}  # the part that brings a command, when it has another name
BESIDE_S = 2 * 3600
LESS = r"less\s*:\s*\S"  # behind the arrow of a test that is still there


def ready(batch: str) -> int:
    shared.modern_git()
    me, began = os.environ.get("OPENCODE_SESSION_ID"), shared.now()
    b = shared.need(batch)
    if b["below"] in ("queued", "merged", "closed"):
        common.refuse(f"{batch} is {b['below']}", f"kit batch {batch}")
    with common.lock(f"ready-{batch}"):
        tree = Path(b["tree"])
        base, head = _commits(batch, tree)
        report = _report(batch, tree)
        if wrong := to_try.fault(report, tree):
            common.refuse(wrong[0], f"{wrong[1]}; then kit ready {batch}")
        if wrong := missing.fault(report):
            common.refuse(wrong[0], f"{wrong[1]}; then kit ready {batch}")
        had = {x["n"] for x in asks.read(batch, report)}  # before the look into the chat: what gets its number there was not known to this report
        if blind := asks.unread(batch):
            print(f"kit: what was typed into this chat cannot be read ({blind}); kit merge looks again", file=sys.stderr)
        if early := sorted(asks.answers(report).keys() - had):
            common.refuse(f"its report has a line for {', '.join(map(str, early))}, and no wish had that number yet: the line would close one that nobody read",
                          f"take it out of the line, or, if {asks.path(batch)} has it now, read it there; then kit ready {batch}")
        if left := asks.open_(batch, report):
            common.refuse(f"asked, and the report says nothing of it: {'; '.join(asks.line(x) for x in left)}", asks.how(batch, left))
        _picks(batch)
        if odd := rows.by_hand(tree):
            common.refuse(f"the number of a decision comes from the merge: {'; '.join(odd)[:400]}",
                          f"write DNEW-{b['branch']} for it, in every file that names it; for a second one DNEW-{b['branch']}-2")
        if wrong := why.fault(b, tree, head, report):
            common.refuse(*wrong)
        if re.search(rf"(?mi)^{COVERS}$", _joined(report)):
            common.refuse("its report has a line Covers: that names nothing", "the rows that are done with this job: Covers: <row>, <row>; or take the line out")
        if odd := [x for x in covers(report) if x not in (*rows.order(), *rows.order(tree)) and not rows.Now(rows.Backlog(common.home())).over(x)]:
            common.refuse(f"its report covers {shared.names(odd)}, and no row of the backlog has that name", "names of rows alone: Covers: <row>, <row>")
        level = _level(batch, head)
        if covers(report) and level["level"] == "quick":  # that other rows are done is a claim, and nobody would look at it
            level = _level(batch, head, "--raise", "read", "--why", "its report says that more rows are done with it")
        if lost := unsaid(level, report) or thinner(base, head, report):
            common.refuse(*lost)
        notes(batch)
        sizes(tree)
        if before := shared.hook("before_ready"):
            if reasons := before(b):
                common.refuse(f"the project says: {'; '.join(reasons)}", f"see to each, then kit ready {batch}")
        line = f"READY FOR REVIEW {batch} base={base[:12]} head={head[:12]}"
        old = common.read(shared.folder(batch) / "ready.json")
        said = records.report(shared.folder(batch))
        new = {"id": batch, "base": base, "head": head, "round": 1 + len(records.verdicts(batch, "changes")), **records.stamp(),
               "report": said}
        if again := bool(old) and (old["base"], old["head"]) == (base, head):  # the report may say something else now: it is in no commit
            answers = _again(batch, said != old.get("report"))
            if not answers:
                new |= {key: old[key] for key in ("round", "at", "zone", "answers") if key in old}
            else:
                new["answers"] = answers
            if new == old and b["below"] != "conflict":
                heard = ask.went_on(me, batch, began)
                print(line)
                if heard:                                   # its merge waited for this
                    shared.tick()
                return 0
        common.write(shared.folder(batch) / "ready.json", new)
        ask.went_on(me, batch, began)
        if not again:
            check.launch(batch, head, tree)  # says so itself when it cannot: rule `regate` tries again
    beside(batch, head)
    print(line)
    shared.tick()
    return 0


def unsaid(level: dict, report: str) -> tuple[str, str] | None:
    """(why, fix): a test that is gone, or that ran before and is skipped now, or code that changed with no test, and the report says
    nothing of it."""
    lines = removed(report)
    if lost := [x for x in level["tests_gone"] if x not in lines]:
        return (f"tests gone and not named: {shared.names(lost)}",
                'under "## Removed tests", for each: - <old> -> <new>, or - <old> -> none: <why>')
    if off := [x for x in level.get("tests_skipped") or [] if not re.match(r"(skipped|none)\s*:\s*\S", lines.get(x, ""), re.I)]:
        return (f"tests that ran before and are skipped now, and the report does not say why: {shared.names(off)}",
                'let them run; or under "## Removed tests", for each: - <test> -> skipped: <why>. '
                'Settings that say which tests run changed, and all still run: - <file> -> none: <why>')
    if level.get("no_test") and not said(report, "No test"):
        return (f"code changed and no test did: {shared.names(level['no_test'])}",
                "a test that fails without the change; or, when no test can see it, a line of the report: No test: <why>")
    if not said(report, "Gate lists") and (lists := _lists(level["head"])):
        return f"it changes what the gate lets pass, and the report does not say why: {shared.names(lists)}", "take it back; or a line of the report: Gate lists: <why>"
    return None


def thinner(base: str, head: str, report: str) -> tuple[str, str] | None:
    """(why, fix): a test that is still there and checks less, and the report says nothing of it."""
    lines = {x for x, why in removed(report).items() if re.match(LESS, why, re.I)}
    if lost := [f"{x}{f' ({said})' * bool(said)}" for x, said in less(base, head).items() if not lines & {x, x.partition("::")[2], x.rpartition("/")[2], x.rpartition("::")[2].rpartition(".")[2]}]:
        return (f"checks less than before and not named: {shared.names(lost)}",
                'put it back; or under "## Removed tests", for each: - <that test or file> -> less: <why>. The owner reads the why after the merge')
    return None


def less(base: str, head: str) -> dict[str, str]:
    """{a test with fewer checks, or a test file with fewer cases in its tables: how many}. The cases of all changed test files are added up
    first: one that only moved to another file is not gone. One out here and a new one there is seen by the reviewer alone."""
    if not (common.HERE / "pack/reading.py").is_file():
        return {}
    from pack import change, reading
    tests = [x for x in change.files(base, head) if reading.CODE.search(x) and reading.is_test(x)]
    before, after = ({x: change.text(at, x) for x in tests} for at in (base, head))
    was, now = ({x: reading.table_rows(text, x.endswith(".py")) for x, text in some.items()} for some in (before, after))
    names = {y for text in after.values() for y in reading.test_names(text)}
    fewer = [x for x in tests if now[x] < was[x] and (after[x] or names & {*reading.test_names(before[x])})] if sum(now.values()) < sum(was.values()) else []  # a file whose tests are all gone: they are asked for
    return {**dict.fromkeys(reading.weakened(before, after), ""), **{x: f"{was[x]} cases before, {now[x] or 'none'} now" for x in fewer}}


def _lists(head: str) -> list[str]:
    return shared.told("diff", "--name-only", f"{land.MAIN}...{head}", "--", *LISTS).splitlines()


def said(report: str, key: str) -> str:
    """What stands behind `<key>:` in the lines of the report that begin so. A "none" says nothing, nor does the form `<why>`."""
    found = (x.strip() for x in re.findall(rf"(?mi)^[ \t>*-]*{key}\**:\**[ \t]*(\S.*)$", report))
    return ", ".join(x for x in found if not re.fullmatch(r"\W*(?:none|nothing|no|n/a|<why>)?\W*", x, re.I))


COVERS = r"([ \t>]*)([-*][ \t]+)?\**Covers\**:\**[ \t]*"


def _joined(report: str) -> str:
    """The report with the points below a bare `Covers:` in its line. Where that is a point itself, one beside it is a row only when
    it is a name and nothing more."""
    lines = report.splitlines()
    for n, line in enumerate(lines):
        if top := re.fullmatch(COVERS, line, re.I):
            for x in filter(str.strip, lines[n + 1:]):
                point = re.fullmatch(r"([ \t>]*)[-*][ \t]+(?!\*\*)(.*)", x)
                if not point or top[2] and len(point[1]) <= len(top[1]) and not re.fullmatch(r"`?[\w./-]+`?[ \t]*[.,]?", point[2].strip()):
                    break
                lines[n] += " " + point[2]
    return "\n".join(lines)


def covers(report: str) -> list[str]:
    """The other rows of the backlog that are done with this job, also as points below the word."""
    return list(dict.fromkeys(y for x in re.split(r"[\s,`]+", said(_joined(report), "Covers")) if (y := x.rstrip("."))))


def allowed(level: dict, report: str) -> dict:
    """What stands in the record of the merge: why a test may be skipped, why code has none, and why the gate lets more pass."""
    lines, lists, bare = removed(report), said(report, "Gate lists"), said(report, "No test")
    return {"skipped": [f"{x}: {lines[x].partition(':')[2].strip()}" for x in level.get("tests_skipped") or [] if x in lines]
            + [f"{x} checks less: {y.partition(':')[2].strip()}" for x, y in lines.items() if re.match(LESS, y, re.I)],
            "no_test": bare if bare and level.get("no_test") else None, "gate_lists": lists if lists and _lists(level["head"]) else None}


def notes(batch: str) -> None:
    """With notes built from the docs: would they still read well after the merge? A merge asks once more, since `main` moved on."""
    if not (shared.part("vault") and (common.work() / "kit" / "vault.json").is_file()):
        return
    done = shared.kit("vault", "check", batch)
    said = [x.removeprefix("vault: ") for x in done.stdout.splitlines() if x.startswith("vault: ")]
    if done.returncode == 1 and said:
        common.refuse(f"docs that no longer read well: {'; '.join(said[:shared.SHOWN])}", f"correct them, then kit ready {batch}")
    if done.returncode:
        print(f"kit: kit vault check {batch}: {shared.said(done)}", file=sys.stderr)


def sizes(tree: Path) -> None:
    """Docs of this job over their limit: said to who may trim them, and no reason to stop."""
    if shared.part("docs") and (common.desk(tree) / ".kit/docs.json").is_file():
        if over := [x[4:].strip() for x in shared.kit("docs", "check", cwd=tree).stdout.splitlines() if x.startswith("over ")]:
            print(f"kit: over a limit, which stops nothing; the librarian's round trims it: {'; '.join(over)}", file=sys.stderr)


def beside(batch: str, head: str) -> None:
    """What helps the reviewer and the merge, made beside the gate in a process of its own: nobody waits for it."""
    if any(shared.part(x) for x in BESIDE):
        common.detach([*common.kit_cmd(), "ready", batch, "--beside", head], cwd=common.home(), log=shared.folder(batch) / "beside.log")


def run_beside(batch: str, head: str) -> int:
    with common.lock(f"beside-{batch}", BESIDE_S):  # an earlier commit's may be at work: it ends with its next step
        b = shared.need(batch)
        todo = to_try.steps(common.read(shared.folder(batch) / "report.md") or "")
        for name in BESIDE:
            if name == "walk" and (common.OF or todo and to_try.NOTHING.match(todo[0])) or not shared.part(PARTS.get(name, name)):
                continue
            if shared.tip(b) != head:
                return 0
            done = shared.kit(name, batch, timeout=BESIDE_S)
            print(f"{shared.now()} {head[:12]} kit {name}: exit {done.returncode} {shared.said(done)}", flush=True)
    shared.tick()
    return 0


def _again(batch: str, reworded: bool) -> int | None:
    """The same commit once more: the number of the review that has not seen the report as it is now, or None. Refused while
    it would change nothing: the batch waits for its builder, who would take the word READY for the end of the job."""
    folder = shared.folder(batch)
    folder.joinpath("conflict.json").unlink(missing_ok=True)  # it is composed with `main` just now: that clash is gone
    b = shared.need(batch)
    if b["below"] == "red":
        common.refuse(f"{batch} is not ready: its gate is red at this very commit",
                      f"commit what makes it green, then kit ready {batch}; is the cause outside of it: kit check {batch}")
    if not b["review"] or b["below"] != "changes" and not reworded:
        return None
    n = b["review"]["n"]
    if not reworded:
        common.refuse(f"{batch} is not ready: review {n} asks for changes, and neither the commit nor the report is new",
                      f"commit the fix. Is a finding wrong or the owner's choice: write why, and your pick, into "
                      f"{folder / 'report.md'}. Then kit ready {batch}")
    return n


def gone(batch: str, head: str) -> dict[str, str]:
    """{each test that is gone at `head`: what the report says of it, a new name or "none: <why>"}"""
    level = records.whole(shared.folder(batch) / "level.json", "level")
    if not level or level["head"] != head:
        return {}
    lines = removed(common.read(shared.folder(batch) / "report.md") or "")
    return {name: lines.get(name, "the report says nothing of it") for name in level.get("tests_gone") or []}


def untested(batch: str, head: str) -> dict[str, str]:
    """{a test that is gone at `head` with none in its place: why}, in the words of the report."""
    found = ((name, re.match(r"none\s*:\s*(.+)", said, re.I)) for name, said in gone(batch, head).items())
    return {name: why[1] for name, why in found if why}


def removed(report: str) -> dict[str, str]:
    """{old test: its new name, or "none: <why>"}, from the lines under the third heading; a point may take more than one
    line. A "none" with no why is left out, in capital letters too."""
    out, on = {}, False
    whole = re.sub(r"(?m)^[ \t]*[-*] .*(?:\n[ \t]*[^\s*#-].*)+", lambda m: re.sub(r"\n[ \t]*", " ", m[0]), report)
    for line in whole.splitlines():
        if line.startswith("## "):
            on = line.strip() == HEADINGS[2]
        elif on and (row := re.match(r"\s*[-*]\s+(.+?)\s+->\s+(\S.*)", line)):
            old, new = (x.strip().strip("`") for x in row.groups())
            if not re.match(r"none\b(?!\s*:\s*\S)", new, re.I):
                out[old] = new
    return out


def _commits(batch: str, tree: Path) -> tuple[str, str]:
    """(merge base with main, head) of a lane that is ready to be judged."""
    shared.stands(batch, tree)
    if on := shared.git("branch", "--show-current", cwd=tree).stdout.strip():  # a push of all branches would take it along
        common.refuse(f"the lane is on the branch {on}, and a job has none", f"in {tree}: git switch --detach")
    if files := shared.dirty(tree):
        stray = tree / ".work" / batch / "report.md"  # committed, it would stand in the project's own history
        shared.refuse_open(tree, files, "not committed", f"only {shared.folder(batch) / 'report.md'} is read: move {stray} there" if stray.is_file()
                           else f"commit them, or delete those you made and do not need, then kit ready {batch}")
    head = shared.sha("HEAD", tree)
    if shared.in_main(head):
        common.refuse(f"{batch} has no commit of its own", "commit your work first")
    bases = shared.git("merge-base", "--all", "refs/heads/main", head).stdout.split()
    if not bases:
        common.refuse(f"{batch} and main share no commit", "start it from main")
    if files := shared.compose("refs/heads/main", head)[1]:
        common.refuse(f"{batch} conflicts with main in {shared.names(files)}",
                      f"in its lane, git merge main, then kit ready {batch}")
    if len(bases) > 1:  # a look from one of them is blind to what came by the other
        common.refuse(*state.moved(batch))
    return bases[0], head


def _report(batch: str, tree: Path) -> str:
    path = shared.folder(batch) / "report.md"
    text = common.read(path) or ""
    have = {x.strip() for x in text.splitlines()}
    if missing := [x for x in HEADINGS if x not in have]:
        stray = tree / ".work" / batch / "report.md"
        fix = f"only that file is read, and {stray} lies in the lane: move it there" if stray.is_file() else "write them; nothing removed: say none"
        common.refuse(f"{path} lacks {', '.join(missing)}", fix)
    return text


def _picks(batch: str) -> None:
    """The page shows the choice a question was asked with. A review may have turned it since."""
    for a in common.read(common.work() / "kit" / "asks.json") or []:
        if a["batch"] == batch and not a["done"] and a["by"] == os.environ.get("OPENCODE_SESSION_ID"):
            print(f'kit: the page says of "{a["ask"]}" that you went with "{a["pick"]}"; no longer so: '
                  f'kit ask {batch} "<the same question>" --choice "<what holds now> = <what happens then>" --choice "<the other way> = <what happens then>" --holds "<what waits for the answer, or none>"')


def _level(batch: str, head: str, *more) -> dict:
    done = shared.kit("level", batch, *more)
    level = common.read(shared.folder(batch) / "level.json")
    if done.returncode or not level or level["head"] != head:
        common.refuse(f"no review level for {head[:12]}: {shared.said(done)}", f"kit level {batch} says more")
    return level
