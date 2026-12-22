"""Merge a finished, gated batch branch into the checked-out main and do the bookkeeping.

Usage (from main's worktree): python3 -I -X utf8 tools/work/integrate.py <branch> <id> [<id> ...] [--covers <id> ...]
    [--no-row] [--ungated "<why>"] [--allow-test-skip "<why>"] [--allow-gate-lists "<why>"]

With no `git remote` (no `gate.py ship` will run) it logs the merge in docs/MERGES.md (merge-log.py) and commits it.

- First checks each id's report (the main tree's `.work/<id>/report.md` or `report-N.md`, the last written first:
  tools/work/cause.py `reports`), its HANDOVER row and its cause (merge-cause: the branch's spec, or a `From:` line
  naming a `ref` in a report or `.work/<id>/brief.md`, or the brief itself): a missing one stops with nothing merged.
  No row is fine for a report or brief that says `Row: none` on top, a batch with no BACKLOG row, or `--no-row`.
  A report's Try command with a relative path and no absolute folder to run it from stops it (RELATIVE TRY,
  cause.py `try_refusal`). A test name the branch's test files lose that no report names under `## Removed tests`
  stops it (TEST GONE, kept_tests.py). So do a skip or focus marker added to a test file the merge base had
  (TEST SKIP ADDED; `--allow-test-skip "<why>"` lets it through), an existing test loosened (EXISTING TESTS WEAKENED,
  no flag: the report's `## Existing test changes` says why) and an edit of the gate's lists (GATE LISTS,
  `--allow-gate-lists "<why>"`); each why goes into the merge commit (tools/work/kept_tests.py `refusal`).
  `--covers <id>`: a row the branch completes besides its ids, with no
  report of its own: its HANDOVER row comes from an id's report; its BACKLOG row and spec go like an id's.
- A branch already in main: ALREADY MERGED, nothing done. Run with the branch checked out: ON THE BRANCH, exit 1.
  Else the lessons of a merge print first (`lessons.py for merge`: the act reads them, not a session's start).
- Merges only a head with a counting gate of its own (`<main tree>/.work/ci/<sha8>.json`, GREEN or KNOWN-RED, mode
  auto; tools/work/merge_gate.py): else NO GATE ON HEAD or GATE NOT DONE, nothing merged. `--ungated "<why>"` merges
  anyway (the gate itself is down, never "it is slow") and writes `UNGATED: <why>` into the merge commit.
- Stops before the merge on another session's work in this tree: a staged change, or an unstaged one on a file the
  merge writes (MAIN TREE CHANGED); any other is left alone (LEFT ALONE) and stays out of the commit, which stages
  by name. A decision token (`DNEW-<branch>`, tools/work/merge_text.py) cited with no DECISIONS row of its own as the
  merge leaves it stops it too (NO DECISION ROW).
- git merge --no-ff --no-commit <branch>; git refusing it (an untracked file in the way) stops with MERGE REFUSED. A
  conflict in HANDOVER, BACKLOG or a report file keeps main's side (the merge rewrites them below, the branch's new
  BACKLOG rows kept); one in DECISIONS where both sides only add rows keeps both, main's first; any other prints
  CONFLICTS LEFT and the files, exits 1. Resolve, `git add`, run again with the same arguments: it resumes.
- Builds the doc vault of the merged docs (the reports and the decision numbers in) in a temp folder
  (tools/vault/vaultify.py --src): a miss prints VAULT MISS lines and stops with nothing committed; fix, `git add`,
  run again: it resumes.
- Each finished row leaves docs/BACKLOG.md (renumbered 1..n) for docs/reports/archive/backlog-merged.md, word for
  word: each id, each --covers id, a row whose spec is in done/, a row whose status says merged. Each spec moves to
  docs/specs/done/ unless a BACKLOG row or a `.work/inbox` line still names it (SPEC KEPT OPEN).
- Adds each HANDOVER row to docs/HANDOVER.md section 1, and moves its oldest rows to
  docs/reports/archive/built-so-far.md while the file is over its budget less `HANDOVER_ROOM`; appends each report
  as one `##` part to docs/reports/built.md.
- Decisions: each `DNEW-<branch>` token takes main's next number, in DECISIONS' order, in every file the branch
  changes and in the report; then each `| NEW |` decision row the number after the highest.
- Commits the merge, the files it wrote staged by name: "Merge <branch>: <ids>."
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse, itertools, os, pathlib, re, shutil, subprocess, tempfile, time

# Parsed before anything runs: a `-h` once read as a branch name and the merge went on.
_ap = argparse.ArgumentParser(prog="integrate.py", description="Merge a finished batch branch into the checked-out "
                              "main and do the bookkeeping (BACKLOG, specs, HANDOVER, the report, DECISIONS).")
_ap.add_argument("branch", help="the batch branch to merge")
_ap.add_argument("ids", nargs="+", metavar="id", help="a batch id the branch completes (its .work/<id>/report.md)")
_ap.add_argument("--covers", nargs="+", default=[], metavar="id", help="a row the branch completes besides its ids: "
                 "no report of its own, its HANDOVER row in an id's report; its rows dropped, its spec moved to done/")
_ap.add_argument("--no-row", action="store_true", help="a tooling batch with no HANDOVER row: merge with none")
_ap.add_argument("--ungated", metavar="why", help="merge a head with no gate of its own: the gate is down, never a slow one")
_ap.add_argument("--allow-test-skip", metavar="why", help="merge a skip or focus added to an existing test file")
_ap.add_argument("--allow-gate-lists", metavar="why", help="merge an edit of tools/ci/known-reds.json or blind-ok.json")
_args = _ap.parse_args()

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))  # `python3 -I` leaves it off
import lessons  # noqa: E402
import merge_gate  # noqa: E402
import merge_vault  # noqa: E402
import kept_tests  # noqa: E402
from cause import handover_rows, report_cause, reports, row_cause, row_none, spec_at, try_refusal  # noqa: E402
from merge_text import (BACKLOG_ROW, DNEW, SETTLED, archived, backlog_after, number_folder, numbered,  # noqa: E402
                        renumber, report_part, shelved, still_built, take_row, token_numbers, unrowed, with_built)

branch, ids = _args.branch, _args.ids
covers = [c for c in _args.covers if c not in ids]
DEC, REPORT = "docs/DECISIONS.md", "docs/reports/built.md"
ARCHIVE = "docs/reports/archive/backlog-merged.md"  # each dropped BACKLOG row, word for word
BUILT = "docs/reports/archive/built-so-far.md"  # HANDOVER's oldest "Built so far" rows, word for word
HANDOVER_KB = 30  # FILE_KB["docs/HANDOVER.md"] of tools/work/check-docs.py; a test holds the two equal
HANDOVER_ROOM = 512  # left under the budget for the planning edits between two merges
SHARED = {"docs/HANDOVER.md", "docs/BACKLOG.md", ARCHIVE, BUILT, REPORT}  # a conflict here keeps main's side
WRITES = SHARED | {DEC} | {f"docs/specs/{d}{i}.md" for i in [*ids, *covers] for d in ("", "done/")}


os.environ["VIBECODE_MAIN"] = "1"  # main_hook.mjs's permit: this merge, its resume and its log move main


def git(*a, check=True):
    r = subprocess.run(["git", *a], capture_output=True, text=True, encoding="utf-8")
    if check and r.returncode:
        sys.exit(f"git {' '.join(a)} failed:\n{r.stderr}")
    return r


top = pathlib.Path(git("rev-parse", "--show-toplevel").stdout.strip())
common = pathlib.Path(git("rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip()).parent
os.chdir(top)  # every path below is the repository's
RESUMED, head, UNGATED = merge_gate.head(git, branch, _args.ungated, {"TEST SKIP ADDED": _args.allow_test_skip,
                                                                       "GATE LISTS": _args.allow_gate_lists})  # read once: every step takes this sha
if not RESUMED and git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == branch:  # it is its own ancestor
    sys.exit(f"ON THE BRANCH: {branch} is checked out, so the merge would go into it: `git switch main` first")
if not RESUMED and git("merge-base", "--is-ancestor", head, "HEAD", check=False).returncode == 0:
    print(f"ALREADY MERGED: {branch} ({head[:8]}) is in main; nothing done")
    sys.exit(0)
if lessons.of_act(common, "merge", None, common / ".work"):  # read at the merge they govern (lessons.py)
    print(lessons.for_text(common, "merge", None, common / ".work"))


def read(f):
    p = top / f
    return p.read_bytes().decode("utf-8").replace("\r\n", "\n") if p.is_file() else ""


def shown(f, rev):
    got = subprocess.run(["git", "show", f"{rev}:{f}"], capture_output=True)
    return got.stdout.decode("utf-8", "replace").replace("\r\n", "\n") if got.returncode == 0 else ""


def changed(*a):
    return [f for f in git("diff", "--name-only", "-z", *a).stdout.split("\0") if f]


def backlog_has(i):  # a BACKLOG row of `i` on main or the branch: a batch without one is a tooling batch
    return any(re.search(r"(?m)^\| \d+ \| `" + re.escape(i) + "`", shown("docs/BACKLOG.md", rev)) for rev in ("HEAD", head))


# Each report and its row, checked before the merge starts: a row in backticks or a code fence matched nothing,
# and the batch merged with no HANDOVER row.
built_rows, sections, covered, said = [], [], {}, []
for i in ids:
    if not (found := reports(i, common)):  # the newest is the report (a rescued batch); a row it lacks: an older one's
        sys.exit(f"NO REPORT {common / '.work' / i / 'report.md'}: nothing merged")
    texts = [p.read_bytes().decode("utf-8", "replace").replace("\r\n", "\n") for p in found]
    if len(found) > 1:
        print(f"REPORT: {found[0]} (newest of {len(found)})")
    rows, lines = next((got for t in texts if (got := handover_rows(t, i))[0]), ([], []))
    if not rows and not _args.no_row:
        why_none = ('its report or brief says "Row: none"' if row_none(i, common) else
                    "" if backlog_has(i) else "no BACKLOG row on main or the branch")
        if not why_none:
            sys.exit(f'NO HANDOVER ROW in {found[0]}: a line starting "| `{i}` |" or "| {i} |", alone or after '
                     '"HANDOVER row:" (not in a code fence), the first line under "## HANDOVER row", a "Row: none" '
                     "line on top, or --no-row; nothing merged")
        print(f"NO ROW: {i} merges with no HANDOVER row ({why_none})")
    # Its cause: `gate.py ship` writes it to docs/MERGES.md, so a batch with none never merges.
    if spec_at(i, head, git) or report_cause(i, common):
        pass
    elif rows and (got := row_cause(i, lambda rel: shown(rel, "HEAD") + shown(rel, head))):  # ship: the HANDOVER row
        print(f"CAUSE: {i} has no spec: {got[0][len(i) + 4:-1]}")
    else:
        sys.exit(f'NO CAUSE for {i}: no docs/specs/{i}.md on {branch}, no "From:" line naming a `ref` in its reports '
                 f"or .work/{i}/brief.md, no brief, no BACKLOG row with a HANDOVER row; nothing merged")
    if why := try_refusal(texts[0]):  # a Try the owner cannot run as written
        sys.exit(f"{why}, in {found[0]}; nothing merged")
    said.append(texts[0])
    built_rows += take_row(i, rows, lines)
    for c in covers:
        if c not in covered and (got := next((g for t in texts if (g := handover_rows(t, c))[0]), None)):
            covered[c] = got
    held = set(lines) | {l for c in covers if c in covered for l in covered[c][1]}  # rows leave the report's part
    sections.append(report_part("\n".join(l for l in texts[0].split("\n") if l not in held).strip(), i))
for c in covers:
    if c in covered:
        built_rows += take_row(c, *covered[c])
    elif not _args.no_row:
        sys.exit(f'NO HANDOVER ROW for {c} (covered): no line starting "| `{c}` |" in the reports of {", ".join(ids)}; '
                 "add it there, or run with --no-row; nothing merged")
    else:
        print(f"NO ROW: {c} (covered) merges with no HANDOVER row (--no-row)")

existing = []  # a test the project had never leaves, skips or loosens in silence; code never changes untested
if not RESUMED:
    files = changed("--no-renames", base := git("merge-base", "HEAD", head).stdout.strip(), head)
    before, after = kept_tests.texts(files, lambda f: shown(f, base), lambda f: shown(f, head))
    existing = kept_tests.existing(before, after, files)
    if why := kept_tests.refusal(files, before, after, "\n".join(said), _args.allow_test_skip, _args.allow_gate_lists):
        sys.exit(f"{why}; nothing merged")

# A head with no review it owes or no gate of its own never merges; a resumed merge is checked once settled.
if not RESUMED and (why := merge_gate.review(git, top, common, head, ids, shown, existing)
                    or not _args.ungated and merge_gate.check(git, common / ".work" / "ci", head)):
    sys.exit(why)

# Another session's open edits in this tree never ride in the merge commit (a resumed run's half-done merge is ours).
if not RESUMED:
    own = WRITES | set(changed(f"HEAD...{head}"))
    staged, unstaged = changed("--cached"), changed()
    if stop := staged + [f for f in unstaged if f in own and f not in staged]:
        sys.exit(f"MAIN TREE CHANGED: {', '.join(stop[:5])}{' ...' if len(stop) > 5 else ''} (staged, or a file this "
                 "merge writes): another session's work: commit or wait; nothing merged")
    if alone := [f for f in unstaged if f not in own]:
        print(f"LEFT ALONE: {len(alone)} changed files, not the merge's: {', '.join(alone[:5])}")

# A token with no row of its own in DECISIONS as the merge leaves it would stay on main unnumbered (a batch built on
# another cites its parent's token, which the parent's merge numbered already).
if RESUMED:
    dec_left = read(DEC)
else:
    merged_tree = git("merge-tree", "--write-tree", "HEAD", head, check=False).stdout.split("\n")[0].strip()
    dec_left = shown(DEC, merged_tree or head)
if lost := unrowed(dec_left, {f: shown(f, head) for f in changed(f"HEAD...{head}")}
                   | {"its report": "\n".join(sections + built_rows)}):
    sys.exit(f"NO DECISION ROW for {lost[0]} ({lost[1]}): a token is numbered by its row `| {lost[0]} | ... |` in "
             f"{DEC} as this merge leaves it (a merged parent's token: cite its number; this branch's token is "
             f"`DNEW-{branch}`, its second `DNEW-{branch}-2`); nothing merged")

if not RESUMED:
    r = git("merge", "--no-ff", "--no-commit", "-m", f"Merge {branch}{UNGATED}", head, check=False)  # MERGE_MSG keeps the why
    if r.returncode and not git("rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).stdout.strip():
        said = (r.stderr + r.stdout).strip()
        print(said, file=sys.stderr)
        sys.exit(f"MERGE REFUSED: {said.splitlines()[-1] if said else f'git exit {r.returncode}'}; nothing merged")
conflicts = changed("--diff-filter=U")  # one path per NUL: a space is no cut
for f in conflicts:
    if f in SHARED:
        git("checkout", "--ours", f)
        git("add", f)
    elif f in SETTLED and (got := SETTLED[f](top, ":2", ":1", ":3")) is not None:  # ready-check's table
        (top / f).write_bytes(got.encode("utf-8"))
        git("add", f)
        print("DECISIONS: both sides' new rows kept, main's first" if f == DEC
              else f"{f}: settled (merge_text.SETTLED)")
left = changed("--diff-filter=U")
if left:
    print("CONFLICTS LEFT:\n  " + "\n  ".join(left))
    sys.exit(1)
if RESUMED:  # begun by hand, or settled by hand: the same checks, on what the commit takes from the index
    files = changed("--cached", "--no-renames", "HEAD")
    before, after = kept_tests.texts(files, lambda f: shown(f, "HEAD"), lambda f: shown(f, ""))
    whys = dict(re.findall(r"(?m)^(UNGATED|TEST SKIP ADDED|GATE LISTS): (.+)$", UNGATED))  # the first run's too
    if why := (kept_tests.refusal(files, before, after, "\n".join(said), whys.get("TEST SKIP ADDED"),
                                  whys.get("GATE LISTS"))
               or merge_gate.review(git, top, common, head, ids, shown, kept_tests.existing(before, after, files))
               or not whys.get("UNGATED") and merge_gate.check(git, common / ".work" / "ci", head)):
        sys.exit(f"{why}; the merge stays open: fix it and run again, or `git merge --abort`")


def appended(s):
    """The reports file `s` with this run's parts; a whole one already there is a resumed run's."""
    s = s or "# Reports of the merged batches\n"
    for sec in sections:
        if sec not in s:
            s = s.rstrip("\n") + "\n\n" + sec + "\n"
    return s


def vault_misses(numbers):
    """The vault built from the merged docs (this tree's `docs/` and `AGENTS.md`, copied, with this run's report
    parts and decision numbers) into a temp folder, never `.work/vault`: its misses, [] when clean. None with no
    vaultify.py (a project without the vault)."""
    if not any(p.is_file() for p in (top / "tools/vault/vaultify.py",
                                     pathlib.Path(__file__).resolve().parents[1] / "vault/vaultify.py")):
        return None
    with tempfile.TemporaryDirectory() as tmp:
        src = pathlib.Path(tmp) / "tree"
        src.mkdir()
        if (top / "docs").is_dir():
            shutil.copytree(top / "docs", src / "docs")
        if (top / "AGENTS.md").is_file():
            shutil.copy(top / "AGENTS.md", src / "AGENTS.md")
        rp = src / REPORT
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(appended(rp.read_text(encoding="utf-8") if rp.is_file() else ""), encoding="utf-8", newline="\n")
        number_folder(str(src / "docs"), numbers)
        # the build and its REPEATED HEADING check are ready-check's and the READY watch's too (`merge_vault.misses`)
        docs = {f for f in changed(f"HEAD...{head}", "--", "docs") if f.endswith(".md")} | {REPORT}
        return merge_vault.misses(src, pathlib.Path(__file__).resolve().parent, docs, say=print)


# The vault main's next build makes, built first from the merged docs: a table row of the wrong shape (a stray cell
# left where a row was dropped by hand) was found only after the merge. Two branches each clean can merge into a miss.
numbers = token_numbers(read(DEC))
missed = vault_misses(numbers)
if missed:
    for m in missed:
        print("VAULT MISS: " + m, file=sys.stderr)
    sys.exit("the VAULT MISS lines above are in the merged docs; nothing committed. Fix each here (`git add`, run "
             "again: it resumes) or on the branch (`git merge --abort`, fix, run again); a miss main holds already "
             "(.work/vault-alert.json names it) is fixed on main first")
print("vault check: " + ("no tools/vault/vaultify.py, skipped" if missed is None else "clean"))

WROTE = set()  # the paths the commit stages by name, never `git add -A`


def write(f, s):
    """`f` as `s`, its own line endings kept. The tree differing from the index before this run's first write of it:
    only another session's edit does that after the merge."""
    if f not in WROTE:
        WROTE.add(f)
        if git("diff", "--quiet", "--", f, check=False).returncode:
            print(f"FOREIGN IN MERGE: {f}")
    p = top / f
    old = p.read_bytes() if p.exists() else b""
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(s, encoding="utf-8", newline="\r\n" if b"\r\n" in old else "\n")


# Every finished row leaves, not only the ids given: a --covers id, a row whose spec is in done/, a status `merged`.
base_bl, merged_bl = shown("docs/BACKLOG.md", "HEAD"), read("docs/BACKLOG.md")
theirs = shown("docs/BACKLOG.md", head) if "docs/BACKLOG.md" in conflicts else None
why = {i: "" for i in ids} | {c: " (covered)" for c in covers}
bl_rows = [l for t in (base_bl, merged_bl, theirs or "") for l in t.split("\n") if BACKLOG_ROW.match(l)]
for l in bl_rows:
    key = BACKLOG_ROW.match(l).group(2)
    if (top / f"docs/specs/done/{key}.md").is_file():
        why.setdefault(key, " (spec done)")
    elif [*re.split(r"(?<!\\)\|", l), "", "", "", ""][4].strip().startswith("merged"):
        why.setdefault(key, " (merged)")
drop = set(why)
backlog = backlog_after(merged_bl, drop, theirs, base_bl)

# Each token, in DECISIONS' order, takes main's next number in every file the branch changes and in its report's
# parts and rows; numbered first, so a `| NEW |` row below takes the number after.
for t, n in numbers.items():
    print(f"DECISION: {t} -> {n}")
for f in changed(f"HEAD...{head}") if numbers else []:
    try:
        text = read(f)
    except UnicodeDecodeError:  # a binary file holds no citation
        continue
    if DNEW.search(text):
        write(f, numbered(text, numbers))
sections[:] = [numbered(x, numbers) for x in sections]
built_rows[:] = [numbered(r, numbers) for r in built_rows]
backlog = numbered(backlog, numbers)

if (top / "docs/HANDOVER.md").is_file():
    s = with_built(renumber(read("docs/HANDOVER.md"), drop), built_rows)
    s, shelf = shelved(s, built_rows, HANDOVER_KB * 1024 - HANDOVER_ROOM)
    if shelf:  # the archive first: a run stopped between the two leaves the rows in both, and the next adds none twice
        arch = read(BUILT) or "# Built so far, older rows (archive)\n"
        if not re.search(r"(?m)^\| Batch \|", arch):
            arch = arch.rstrip("\n") + "\n\n| Batch | What it gave |\n|---|---|\n"
        lines = arch.split("\n")
        at = next(k for k, l in enumerate(lines) if l.startswith("| Batch |")) + 2  # the newest move on top
        lines[at:at] = [r for r in shelf if r not in lines]
        write(BUILT, "\n".join(lines))
        print(f"HANDOVER: moved {len(shelf)} oldest rows to {BUILT}")
    if (size := len(s.encode("utf-8"))) > HANDOVER_KB * 1024 - HANDOVER_ROOM:
        print(f"HANDOVER OVER BUDGET: {size} B (every older row moved: the rest is the librarian's)")
    write("docs/HANDOVER.md", s)

if (top / "docs/BACKLOG.md").is_file():
    write("docs/BACKLOG.md", backlog)
gone = {}  # each dropped BACKLOG row as main held it (a new one: as the merge has it), in the file's order
for l in bl_rows:
    if (key := BACKLOG_ROW.match(l).group(2)) in drop:
        gone.setdefault(key, l)
table_head = next((ls[k:k + 2] for ls in [base_bl.split("\n")] for k, l in enumerate(ls) if l.startswith("| # |")),
                  ["| # | Batch | What | Status | Waits on | Same files as | Spec |", "|---|---|---|---|---|---|---|"])
if gone:
    write(ARCHIVE, archived(read(ARCHIVE) or "# BACKLOG rows of merged batches (archive)\n", list(gone.values()),
                            time.strftime("%Y-%m-%d"), table_head))
print("BACKLOG dropped: " + (", ".join(f"{k} #{BACKLOG_ROW.match(l).group(1)}{why[k]}" for k, l in gone.items()) or "none"))

if sections:
    write(REPORT, appended(read(REPORT)))

dec = read(DEC)
if re.search(r"(?m)^\| NEW \|", dec):
    nxt = itertools.count(max((int(x) for x in re.findall(r"(?m)^\| (\d+) \|", dec)), default=0) + 1)

    def new_row(m):
        n = next(nxt)
        print(f"decision {n}: {m.group(0).replace('| NEW |', f'| {n} |', 1)[:80]}")
        return m.group(0).replace("| NEW |", f"| {n} |", 1)
    dec = re.sub(r"(?m)^\| NEW \|.*$", new_row, dec)
    write(DEC, dec)

# A spec still built by another row stays open (a spec went to done/ with two of its parts still to build).
rows = [m.group(1, 2) + (m.string,) for m in filter(None, map(BACKLOG_ROW.match, backlog.split("\n")))]
for i in sorted(drop):
    spec, done = f"docs/specs/{i}.md", f"docs/specs/done/{i}.md"
    if not (top / spec).is_file():
        continue
    if where := still_built(spec, rows, str(common / ".work" / "inbox")):
        print(f"SPEC KEPT OPEN: {spec}: {where}")
        continue
    (top / "docs/specs/done").mkdir(parents=True, exist_ok=True)
    git("mv", spec, done)
    if spec in WROTE:  # its numbered text moved with it, unstaged
        WROTE.add(done)
for m in filter(None, map(BACKLOG_ROW.match, backlog.split("\n"))):  # a row a missed --covers left on a done spec
    for x in re.findall(r"docs/specs/([\w.-]+)\.md", m.string):
        if (top / f"docs/specs/done/{x}.md").is_file() and not (top / f"docs/specs/{x}.md").is_file():
            print(f"BACKLOG ROW ON A DONE SPEC: {m.group(2)} #{m.group(1)} names docs/specs/{x}.md, now in done/")

# By path: `git mv` staged itself, the integrator staged what it resolved; the commit takes the index alone.
if staged := sorted(f for f in WROTE if (top / f).exists()):
    git("add", "--", *staged)
git("commit", "-q", "-m", f"Merge {branch}: {', '.join(ids)}." + UNGATED)
print("merged:", git("log", "--oneline", "-1").stdout.strip())
# No remote: no `gate.py ship` ever runs, so the merge logs itself (kit-trial 2026-12-09: 3 merges, 0 entries).
if not git("remote").stdout.strip() and (top / "docs/MERGES.md").is_file() and (top / "tools/work/merge-log.py").is_file():
    sha = git("rev-parse", "--short=8", "HEAD").stdout.strip()
    log = subprocess.run([sys.executable, "-I", "-X", "utf8", "tools/work/merge-log.py", "--batch", ids[0], "--sha", sha,
                          "--what", f"{branch}: {', '.join(ids)}", "--up", "no: no remote, nothing deployed"],
                         cwd=top, capture_output=True, text=True, encoding="utf-8")
    if log.returncode or git("commit", "-q", "-m", f"Merge log: {ids[0]}", "--", "docs/MERGES.md", check=False).returncode:
        raise SystemExit(f"MERGES.md NOT LOGGED (merged): {(log.stdout + log.stderr).strip()[-300:]}; log it by hand: "
                         "python3 -I tools/work/merge-log.py --batch <id> --sha <sha8> --what .. --up ..")
    print(f"MERGES.md: {ids[0]} at {sha}")
