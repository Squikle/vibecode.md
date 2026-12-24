"""`kit pack <id>`: what a reviewer needs of a batch, in one file: what became weaker first, then the change."""
import argparse
import os
import re
from collections import defaultdict

import common
from branch import records, shared
from pack import change, paper, parts, reading, weak

CAP = 200_000  # characters, about 50,000 tokens
LEAST = 20_000
COMMITS = 40
LEFT = 60  # files left out that are named one by one
HELP = """Writes .work/<id>/pack.md for the commit at the batch's tip: new skips, the last gate, tests that got weaker, what `kit prove`
found, each edited test's diff, the report, the spec's rules, a map of the touched files, the code, then new tests and docs.
It is one file with a limit (--cap): what did not fit is named at its end, with the command that shows it. An edited test is
always in it, whatever its size. Git only, no model.
Exit 0: written. 1: refused."""


def main(argv):
    ap = argparse.ArgumentParser(prog="kit pack", description=HELP, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    ap.add_argument("id")
    ap.add_argument("--cap", type=int, default=CAP, help=f"its size in characters (default {CAP}, at least {LEAST})")
    a = ap.parse_args(argv[1:])
    if a.cap < LEAST:
        common.refuse(f"--cap {a.cap} is too small", f"at least {LEAST}")
    for name in [x for x in os.environ if x.upper().startswith("GIT_")]:
        del os.environ[name]
    b, base, head = change.of(a.id)
    text, files, left = build(b, base, head, a.cap)
    path = shared.folder(a.id) / "pack.md"
    common.write(path, text)
    print(f"PACK {a.id} {head[:8]}: {len(text)} characters (about {len(text) // 4} tokens), {files} files, {left} left out -> {path.as_posix()}")
    return 0


def build(b, base, head, cap):
    batch, folder = b["id"], shared.folder(b["id"])
    counts = change.files(base, head)
    files = sorted(counts, key=change.order)
    hunks = defaultdict(list)
    for file, gone, came in change.hunks(change.diff(base, head)):
        hunks[file].append((gone, came))
    rec, report, span = parts.level(folder, head), parts.report_of(folder), f"{base[:12]} {head[:12]}"
    top = cap // 5  # for a part above the diffs, at most
    again = f"`kit ready {batch}` makes one"
    tests = [p for p in files if change.is_test(p) or p.endswith(".rs") and "#[test]" in change.text(base, p)]  # Rust keeps tests in the code
    before, after = ({p: change.text(at, p) for p in tests} for at in (base, head))
    olds = sorted(reading.existing(before, after), key=lambda p: not reading.CODE.search(p)) + [p for p in change.LISTS if p in counts]
    tables = {p: tuple(reading.table_rows(x[p], p.endswith(".py")) for x in (before, after)) for p in tests if before[p] and after[p] and reading.CODE.search(p)}
    jobs, whole, tight = parts.jobs(head), bodies(base, head, counts, 3), bodies(base, head, counts, 0)

    page = paper.Paper(cap)
    page.put(f"# Pack of `{batch}` {head[:8]}, against {base[:8]}: {b['title']}")
    page.put("Read it whole, from the top. If your tool shows only a part, read on from the next line. What was left out stands at the end.")
    note = len(page.out)
    page.section("New skips: tests that ran before and do not now", parts.skipped(rec, report, again), f"tests_skipped in {(folder / 'level.json').as_posix()}", top // 4)
    page.section("The last gate", parts.gate(head)[:42], f"`kit gate status {head[:8]}`", top // 4)
    page.section("Tests that may have got weaker (read these lines before the code)",
                 parts.gone(rec, report, again) + weak.section({p: hunks[p] for p in tests}, reading.weakened(before, after), tables, olds), f"`git diff {span}` of the test files", top // 2)
    page.section("What `kit prove` found (for you to judge)", parts.proved(folder, batch, head), f"{(folder / 'prove.json').as_posix()}", top // 2)
    log = shared.told("--no-pager", "log", "--no-merges", "--no-color", "--no-show-signature", f"--max-count={COMMITS + 1}", "--format=%h %s", f"{base}..{head}").splitlines()
    page.section("Commits", log[:COMMITS] + ["..."] * (len(log) > COMMITS), f"`git log {base[:12]}..{head[:12]}`", top // 4)
    loose = shared.dirty(b["tree"]) if b["tree"] and os.path.isdir(b["tree"]) else []
    page.section("Files", [change.ask("--stat=120", base, head).rstrip()]
                 + [f"NOT IN THIS PACK, not committed: {parts.some(loose, 12)} (`git -C \"{b['tree']}\" status`)"] * bool(loose), f"`git diff --stat {span}`", top // 2)

    def stat(p):
        a, r = counts[p]
        why = "its name says it may hold a key" if change.secret(p) else "binary" if a == "-" else f"+{a} -{r}: `git diff {span} -- \"{p}\"`"
        return f"- `{p}` {why}"

    def skip(p):
        return change.secret(p) or counts[p][0] == "-" or p.rsplit("/", 1)[-1] in change.LOCKS

    left = [p for p in files if skip(p)]
    waiting = [p for p in olds if p not in left] + [p for p in files if p not in olds and p not in left]

    def keep():  # room for the list at the end, should nothing more fit
        rows = sorted((len(paper.short(stat(p))) + 1 for p in left + waiting if p not in olds), reverse=True)
        return sum(rows[:LEFT]) + 2 * sum(len(paper.short(stat(p))) + 20 for p in olds if p in left or p in waiting) + 400

    def show(some, title=lambda p: ""):
        for p in some:
            head_, lines = f"### {p} (+{counts[p][0]} -{counts[p][1]}{title(p)})", whole[p]
            waiting.remove(p)
            free = keep()
            if not page.diff(head_, lines, free) and not page.diff(f"{head_}, the changed lines alone", tight[p], free):
                if p in olds and reading.CODE.search(p):
                    page.diff(f"{head_}, the changed lines alone", tight[p], must=True)
                    continue
                left.append(p)
                if p in olds:
                    page.put(""), page.put(f"NOT SHOWN, it is too long: {stat(p)[2:]}")

    if olds:
        page.section("Tests and gate lists that were there before and are changed (hold each against what was asked)", [f"NOT SHOWN: {stat(p)[2:]}" for p in olds if p in left], f"`git diff --stat {span}`", keep=keep())
        show([p for p in olds if p in waiting], lambda p: "; asserts: {} out, {} in".format(*weak.signs(p, hunks[p])[1:]))
    if page.over:
        page.out.insert(note, f"It is longer than its limit of {cap} characters: the edited tests are all in it.")
        page.size += len(page.out[note]) + 1
        page.cap += len(page.out[note]) + 1
    where, rules = parts.spec(head, batch, folder / "brief.md")
    for title, lines, how in (("The builder's report", parts.report(report), (folder / "report.md").as_posix()),
                              (f"The spec: {where}", rules, where), (f"Rows that name `{batch}`", parts.rows(head, batch), "the docs"),
                              ("The touched files", [x for p in files if (x := parts.map_row(head, p, hunks[p], jobs.get(p)))], "`kit map <file>`")):
        if lines:
            page.section(title, lines, how, top // 2, keep())
    if waiting:
        page.section("The change", [], "")
        show(list(waiting))
    if left:  # each edited test; then what did not fit, the longest first; then what is never shown. Neither pushes the other off the list
        never = [p for p in left if skip(p) and p not in olds]
        long = sorted((p for p in left if p not in never and p not in olds), key=lambda p: (-sum(map(int, counts[p])), p))[:LEFT - min(len(never), LEFT // 3)]
        named = [p for p in olds if p in left] + long + never[:LEFT - len(long)]
        page.section("Left out, and how to see it", [stat(p) for p in named] + [f"- and {len(left) - len(named)} more: `git diff --stat {span}`"] * (len(left) > len(named)), f"`git diff --stat {span}`")
    return page.text(), len(files), len(left)


def bodies(base, head, counts, around):
    """{file: its diff without git's header lines}, in one call."""
    blocks = re.split(r"(?m)^(?=diff --git )", change.diff(base, head, lines=around))[1:]
    if len(blocks) != len(counts):
        blocks = [change.diff(base, head, p, lines=around) for p in counts]
    return {p: _body(block) for p, block in zip(counts, blocks)}


def _body(block):
    lines = [x.rstrip("\r") for x in block.rstrip("\n").split("\n")]
    first = next((n for n, x in enumerate(lines) if x.startswith("@@")), None)
    return lines[first:] if first is not None else [x for x in lines if x and not x.startswith(("diff --git", "index "))]
