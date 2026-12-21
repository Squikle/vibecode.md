"""`flow.py ready-check`: the checks that trip a merge only after a whole gate or at `integrate.py`, in one call (under
a minute, plus `red-green`'s test runs), each PASS or FAIL with its fix. A lane runs it before `gate.py run`; the
coordinator before a reviewer spawns.

python3 -I -X utf8 tools/work/flow.py ready-check <id> [--branch <b>] [--head <rev>] [--base <rev>] [--tree <folder>]
    [--brief <file>]
    <id>: the batch (`<main tree>/.work/<id>/report*.md`, the newest); --branch: its branch (default <id>); --head:
    the commit to check (default the branch's tip); --base: where its diff starts (default its merge base with main;
    an old head already in main needs it); --tree: a worktree at that commit (default the one whose HEAD it is),
    where the quick tests run; --brief: the lane's brief, its `Sweep:` lines (default `.work/<id>/brief.md`).
Exit 0 every check passes (a TODO, a WARN or an OWED AT MERGE does not count); 1 a FAIL; 2 usage.

Each check is the one its gate or merge runs, never a copy:
  diff                 the head's files since the base: 0 is a FAIL (a head in its base passes the rest silently)
  from, row, row-line  `cause.FROM_LINE`/`refs_of`/`known` on line 1, `Row: <n>|none` on line 2, `cause.handover_rows`
                       (integrate.py's NO HANDOVER ROW)
  try, try-lines       `cause.report_try`; a `Try on the board:` label mid-line, which no Try reader reads
  integrate-try        `cause.try_refusal`: integrate.py's RELATIVE TRY
  placeholder          `cause.placeholder`: a `## Suites` body with a `*_PENDING` token, `PLACEHOLDER` or no digit, or a
                       `Gate` line with one: the report is unfinished, so no reviewer is spawned on it
  cause                `cause.spec_at`/`report_cause`: integrate.py's NO CAUSE
  decisions            `merge_text.hand_numbered`: a numbered DECISIONS row the head adds over its fork from main
                       (`git merge-base main <head>`, whatever `--base` says), not a `DNEW-<id>` row
  regate               main's change since the head's whole gate's base (`since` of `.work/ci/<sha8>.json`): PASS "no
                       regate needed" when each file is `docs_only` (`tools/ci/ci.json`, gate.py's) and none is in the
                       branch's own diff (a doc both touch shares its budget); else OWED AT MERGE, a pass: the merge
                       gates once (the reviewer's gate after `git merge main`, or `gate.py run <merge>`), never the
                       lane; TODO with no whole gate; a head holding main counts main's files from its fork
                       (`git merge-base main <head>`) only
  conflicts            `git merge-tree --write-tree` of main and the head: a conflicted file integrate.py does not
                       settle itself (`MERGED`: main's side, or `merge_text.SETTLED`), its CONFLICTS LEFT
  vault                `merge_vault.branch_misses` on that merged tree when `main...<head>` touches `docs/`,
                       `AGENTS.md` or `tools/vault/`: integrate.py's VAULT MISS (TODO on a conflict;
                       a miss main's own docs make already is dropped, as integrate.py drops it)
  gate                 `merge_gate.check` against main: integrate.py's NO GATE ON HEAD (TODO while it runs)
  siblings, removed-checks, tokens, cited, results, red-green
                       `exit_checks.run`, when a report is there: the brief's `Sweep:` hits under `## Siblings`,
                       removed guard lines under `## Removed checks`, decision tokens with their DECISIONS row, cites
                       at the head, quoted results in a run or `runs.log`, new tests red on the base and green on the
                       head
  tree                 the tree's uncommitted changes, an untracked file anywhere included (a profile names no fixed
                       source folders, so none is skipped): the tests ran on them
  tests                `lk.py test <args>` in the tree for each Python entry of `ready_tests` in the head's
                       `tools/ci/ci.json`; for a non-Python project (empty `ready_tests` or non-Python commands) with
                       configured gate `parts`, the head's green gate in `.work/ci/<sha8>.json` satisfies `tests`;
                       neither set is a FAIL naming what to add
  test-skip, gate-lists, test-gone
                       `kept_tests`: integrate.py's TEST SKIP ADDED, GATE LISTS and TEST GONE on the branch's diff
  existing-tests       `kept_tests.unexplained`: an existing test or gate file the branch edits, and no
                       `## Existing test changes` part in the report (its reviewer signs each one at the merge)
  waiver               `--waive "<owner's words>"` (the coordinator's, on the owner's word) turns FAIL rows into
                       WAIVED (exit 0) and logs the words in `.work/telemetry/ready-check.log`; a report never waives,
                       and no waiver turns a `KEPT` row (a test kept through the merge): those FAIL until fixed
Not checked, so a PASS is no merge: VAULT MISS on the report parts and decision numbers the merge adds, integrate.py's
other refusals that read the merged tree, a `--covers` id's row, and git's own merge refusal.
Not ported from the source project, each a copy of a refusal this kit's integrate.py and gate don't make: `rule-9-text`
(a report naming the helper machine: no merge-log RULE 9), `integrate-try`'s NO TRY SPEC (`cause.branch_try_refusal`:
no Try spec file) and `try-verdict` (no `try_smoke.py`), `specs.json` (no `ci_plan` spec table), `version` (no
version file only integrate.py writes).
"""
from __future__ import annotations

import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse
import fnmatch
import json
import re
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))  # `python3 -I` leaves it off
import cause  # noqa: E402
import exit_checks  # noqa: E402
import kept_tests  # noqa: E402
import merge_gate  # noqa: E402
import merge_text  # noqa: E402
import merge_vault  # noqa: E402

# integrate.py's SHARED (main's side taken); a file merge_text.SETTLED names settles only when it does
MERGED = merge_vault.MERGED  # one list: the vault check's merged tree settles the same files
ROW_LINE = re.compile(r"^\s*(?:- )?(?:\*\*)?Row:(?:\*\*)?\s*`?(\d+|none)\b", re.I)
LABEL = re.compile(r"Try (?:spec|on the board)(?::|\*\*:)")
LEAD = re.compile(r"^\s*(?:- )?(?:#{1,4}\s+)?(?:\*\*)?")
DOCS_ONLY = ["docs/*", "*.md"]  # gate.py's default `docs_only`
TAIL = 8   # a red test run's lines shown
NON_PYTHON_CMDS = frozenset(
    "npm npx pnpm yarn bun deno node vitest jest mocha ava playwright tsc cargo go dotnet mvn gradle rspec ctest make ruby java bash sh".split())
WAIVE_LOG = Path("telemetry") / "ready-check.log"
KEPT = ("test-skip", "gate-lists", "test-gone", "existing-tests")  # the merge refuses them whatever a waiver says


def git(*args: str, check: bool = False) -> subprocess.CompletedProcess:
    """`cause.py`'s `git(*args, check=False)`, in this tree (every worktree shares the refs)."""
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=check)


def report_checks(batch: str, report: str, main: Path) -> list[tuple[str, str, str]]:
    """(check, "" or why it fails, the fix) of the report's own shape: line 1 `From:`, line 2 `Row:`, the row line,
    the Try, its labels at line starts and its folder."""
    lines = report.splitlines()
    out = []
    head = cause.FROM_LINE.match(lines[0]) if lines else None
    refs = [r for r in cause.refs_of(head.group(1)) if cause.known(r, batch, main)] if head else []
    out.append(("from", "" if refs else f"line 1 is {'a From: line naming no ref' if head else 'no From: line'}",
                f"line 1 ``From: `{batch}`; Owner 2026-01-02 19:4x: \"<their words>\"`` (cause.REF: a backticked id, "
                "a `docs/...md`, the owner's dated quote)"))
    row = ROW_LINE.match(lines[1]) if len(lines) > 1 else None
    out.append(("row", "" if row else "line 2 is no `Row:` line",
                "line 2 `Row: <n>` (its BACKLOG #) or `Row: none` (a tooling batch)"))
    rows = cause.handover_rows(report, batch)[0]
    none = bool(row) and row.group(1).lower() == "none"
    out.append(("row-line", "" if rows or none else f"no `| `{batch}` |` line",
                f"the HANDOVER row alone on its line, no fence: | `{batch}` | <what it gives the owner> |"))
    out.append(("try", "" if cause.report_try(report) else "no Try", "a `Try on the board: <one line>` line"))
    mid = [k for k, line in enumerate(lines, 1)
           if any(m.start() > 0 for m in LABEL.finditer(re.sub(r"`[^`]*`", "", LEAD.sub("", line))))]
    out.append(("try-lines", "" if not mid else f"a Try label mid-line at line {', '.join(map(str, mid))}",
                "`Try on the board:` starts a line of its own"))
    out.append(("integrate-try", cause.try_refusal(report),
                "a Try command names its absolute folder: from `<the repo's folder>` run `python3 tools/...`"))
    return out


def tree_at(sha: str) -> Path | None:
    """The worktree whose HEAD is `sha`."""
    for block in git("worktree", "list", "--porcelain").stdout.split("\n\n"):
        fields = dict(line.split(" ", 1) for line in block.splitlines() if " " in line)
        if fields.get("HEAD") == sha:
            return Path(fields["worktree"])
    return None


def config_at(head: str) -> dict:
    """The head's `tools/ci/ci.json`, {} when it has none or it is no JSON object."""
    try:
        got = json.loads(git("show", f"{head}:tools/ci/ci.json").stdout or "{}")
    except ValueError:
        return {}
    return got if isinstance(got, dict) else {}


def run_tests(tree: Path, args: list[str]) -> tuple[str, str]:
    """`lk.py test <args>` in `tree` (its own lk and tests): ("" or the red lines, the summary line)."""
    try:
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(tree / "tools/work/lk.py"), "test", *args],
                              cwd=tree, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    except subprocess.TimeoutExpired:
        return "timed out after 300 s", ""
    lines = [line for line in (done.stdout + done.stderr).splitlines() if line.strip()]
    if done.returncode == 0:
        return "", lines[-1] if lines else ""
    return " | ".join(lines[-TAIL:]) or f"exit {done.returncode}", ""


def regate(head: str, main: Path, mine: list[str], quiet: list[str]) -> str:
    """"PASS ..." when main since the head's whole gate's base touched only `quiet` files (`docs_only`), none of them
    in the branch's own diff `mine`: the gated head merges as is; "OWED AT MERGE ..." naming the files the gate tests:
    the merge's one gate covers them, the lane's READY stands on its own; "TODO ..." with no whole gate."""
    path = main / ".work" / "ci" / f"{head[:8]}.json"
    try:
        since = json.loads(path.read_text(encoding="utf-8")).get("since", "")
    except (OSError, ValueError, AttributeError):
        since = ""
    if not since:
        return f"TODO no whole gate of {head[:8]} with a base ({path}): gate it, then rerun"
    fork = git("merge-base", "main", head).stdout.strip()  # main up to here is in the gated head itself
    if fork and git("merge-base", "--is-ancestor", since, fork).returncode == 0:
        since = fork  # a `--base` behind main, the head holding main
    done = git("diff", "--name-only", "-z", f"{since}...main")
    if done.returncode:
        return f"TODO git cannot diff {since[:8]}...main: {done.stderr.strip()[:80]}"
    files = [f for f in done.stdout.split("\0") if f]  # one path per NUL
    loud = [f for f in files if f in mine or not any(g == "*" or fnmatch.fnmatch(f, g) for g in quiet)]
    if loud:  # a lane regating each move of main tripled the source project's UI gates per merge (3.78 to 6.75)
        return (f"OWED AT MERGE: main since the gated base {since[:8]} touches {len(loud)} file(s) the gate tests "
                f"({', '.join(loud[:3])}); the merge gates once")
    return (f"PASS main since the gated base {since[:8]}: {len(files)} file(s), `docs_only` all, none the branch's "
            "diff shares: no regate needed")


def report_rows(batch: str, head: str, main: Path) -> tuple[list[tuple[str, str, str]], str | None]:
    """The report's checks and its cause, or the FAIL of no report; and the report's text, None with none."""
    found = cause.reports(batch, main)
    if not found:
        return [("report", f"FAIL no {main / '.work' / batch}/report*.md", "write the report")], None
    report = cause.read(found[0])
    out = [(name, f"FAIL {why}" if why else "PASS", fix) for name, why, fix in report_checks(batch, report, main)]
    why = cause.placeholder(report)
    out.append(("placeholder", f"FAIL report holds {why}" if why else "PASS",
                "finish the report; the READY line is written last"))
    ok = cause.spec_at(batch, head, git) or cause.report_cause(batch, main)
    out.append(("cause", "PASS" if ok else "FAIL no spec, no From: ref, no brief",
                "integrate.py's NO CAUSE: a From: line naming a ref"))
    return out, report


def conflicts(head: str) -> str:
    """integrate.py's CONFLICTS LEFT before its merge: `git merge-tree` of main and the head, no tree touched."""
    done = git("merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", "main", head)
    if done.returncode not in (0, 1):
        return f"TODO git merge-tree: {(done.stderr.strip() or f'exit {done.returncode}')[:80]}"
    left = [f for f in done.stdout.split("\0")[1:] if f and not f.startswith(MERGED)]
    if set(left) & merge_text.SETTLED.keys():   # DECISIONS' added rows, or a project's own row
        fork = git("merge-base", "main", head).stdout.strip()
        left = [f for f in left if f not in merge_text.SETTLED or not fork
                or merge_text.SETTLED[f](ROOT, "main", fork, head) is None]
    return f"FAIL {len(left)} file(s) conflict with main: {', '.join(left[:3])}" if left else "PASS"


def vault(head: str, main: Path) -> str:
    """integrate.py's VAULT MISS on `main` merged with `head`, run only when `main...<head>` touches a vault input."""
    try:
        missed = merge_vault.branch_misses(ROOT, head, "main")
    except (OSError, subprocess.SubprocessError) as error:  # a slow build or a failed git: a row, no traceback
        return f"TODO the vault check failed: {type(error).__name__}"
    if missed is None:
        return "TODO not yet (a file in conflict, or no tools/vault/vaultify.py)"
    return f"FAIL {merge_vault.format_misses(missed, main / '.work')}" if missed else "PASS"


def dirty(tree: Path) -> list[str]:
    """`git status`'s "XY path" entries in `tree`. `-z`: a path as written, and a rename's or copy's old path its own
    next field, skipped."""
    lines, fields = [], iter(git("-C", str(tree), "status", "--porcelain", "-z").stdout.split("\0"))
    for line in fields:
        if {"R", "C"} & set(line[:2]):
            next(fields, None)
        if line:
            lines.append(line)
    return lines


def is_non_python(entry) -> bool:
    """True when a `ready_tests` entry names a non-Python command (e.g. `["npx", "--no", "vitest", "run"]`)."""
    head = str(entry[0]) if isinstance(entry, list) and entry else (entry if isinstance(entry, str) else "")
    first = (head.split() or [""])[0]
    if not first or first.startswith("-"):
        return False
    norm = first.replace("\\", "/")
    return Path(norm).stem.lower() in NON_PYTHON_CMDS and (
        "/" not in norm or ".bin/" in norm or "/bin/" in norm or Path(first).is_absolute())


def gate_parts(config: dict) -> list[dict]:
    parts = config.get("parts")
    return [p for p in parts if isinstance(p, dict) and str(p.get("cmd") or "").strip()] if isinstance(parts, list) else []


def gate_tests_row(head: str, main: Path | None) -> tuple[str, str, str]:
    """Satisfy `tests` from the head's recorded gate result (`.work/ci/<head[:8]>.json`)."""
    fix = f"python3 -I -X utf8 tools/ci/gate.py run {head[:8]} --base <main's sha> --queue"
    if main is None:
        return ("tests", f"FAIL no green gate on {head[:8]}: no main tree", fix)
    ci = main / ".work" / "ci"
    found = merge_gate.found_of(ci, head, True)
    if found == "running":
        return ("tests", f"TODO gate of {head[:8]} is running: wait for it", fix)
    if isinstance(found, dict):
        why = merge_gate.counts(found) if found.get("sha") == head else f"names {str(found.get('sha'))[:8]}, not {head[:8]}"
        if not why:
            ran = [p["name"] for p in (found.get("parts") or []) if isinstance(p, dict) and p.get("name")]
            return ("tests", f"PASS gate {head[:8]} {found['verdict']}" + (f" ({', '.join(ran)})" if ran else ""), fix)
        return ("tests", f"FAIL no green gate on {head[:8]}: its gate {why}", fix)
    return ("tests", f"FAIL no green gate on {head[:8]}: {found or f'no gate result in {ci}'}", fix)


def waive_text(words: str | None) -> str | None:  # the `--waive` words as logged; a report never waives
    clean = " ".join((words or "").replace('"', "'").split())
    return f'Waive ready-check: "{clean}"' if clean and not re.fullmatch(r"<[^<>]*>", clean) else None


def apply_waiver(rows: list[tuple[str, str, str]], batch: str, head: str, main: Path,
                 waived: str | None) -> list[tuple[str, str, str]]:
    failed = [name for name, said, _ in rows if said.startswith("FAIL") and name not in KEPT]
    if not (failed and waived):
        return rows
    p = main / ".work" / WAIVE_LOG
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8", newline="\n") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M')} {batch} {head[:8]} waive "
                f"{json.dumps({'checks': failed, 'waive': waived}, ensure_ascii=False)}\n")
    return [(n, "WAIVED" + s[4:] if n in failed and s.startswith("FAIL") else s, fx) for n, s, fx in rows] + [
        ("waiver", f"PASS {waived}", "")]


def tree_rows(head: str, tree: Path | None, config: dict, main: Path | None = None) -> list[tuple[str, str, str]]:
    """The tree's dirt and its tests (`ready_tests` for Python, or the head's green gate for non-Python projects)."""
    wanted = config.get("ready_tests")
    entries = wanted if isinstance(wanted, list) and all(isinstance(a, (list, str)) for a in wanted) else []
    py_entries = [a for a in entries if isinstance(a, list) and a and not is_non_python(a)]
    non_py, parts = [a for a in entries if is_non_python(a)], gate_parts(config)
    dirt = dirty(tree) if tree is not None else []
    out = [("tree", f"FAIL {tree} has uncommitted changes ({len(dirt)}): tests ran on them",
            f"commit or delete them, then rerun ({dirt[0][3:]})")] if dirt else []
    if py_entries:
        if tree is None:
            return [("tests", f"FAIL no worktree at {head[:8]}", "rerun with --tree <a worktree at the head>")]
        for args in py_entries:
            red, said = run_tests(tree, [str(a) for a in args])
            out.append(("tests", f"FAIL {red}" if red else f"PASS {said}",
                        f"python3 -I tools/work/lk.py test {' '.join(map(str, args))}"))
        return out + ([gate_tests_row(head, main)] if non_py else [])
    if parts:
        return out + [gate_tests_row(head, main)]
    if tree is None:
        return [("tests", f"FAIL no worktree at {head[:8]}", "rerun with --tree <a worktree at the head>")]
    return out + [("tests", "FAIL no `ready_tests` and no gate `parts` in the head's tools/ci/ci.json",
                   'set `"ready_tests": [["<a test folder or file>", ...]]` for Python tests (`lk.py test`), '
                   'or configure gate `"parts"` with `"cmd"` in tools/ci/ci.json and gate the head')]


def checks(batch: str, head: str, base: str, tree: Path | None, main: Path,
           brief: Path | None = None, waive: str | None = None) -> list[tuple[str, str, str]]:
    """Every check of `head`: (check, "PASS <what>" / "FAIL <why>" / "TODO <why>", the fix)."""
    files = [f for f in git("diff", "--name-only", "-z", f"{base}...{head}").stdout.split("\0") if f]
    out = [("diff", f"PASS {len(files)} files" if files else f"FAIL 0 files: {head[:8]} is in {base[:8]}",
            "--base <the commit the batch starts from>")]
    fork = git("merge-base", "main", head).stdout.strip() or base  # main merged in moves it: its rows are no lane's
    dec = {rev: git("show", f"{rev}:docs/DECISIONS.md").stdout for rev in (fork, head)}
    hand = merge_text.hand_numbered(dec[fork], dec[head])
    last = max(map(int, merge_text.DEC_ROW.findall(dec[fork])), default=0)
    out.append(("decisions", f"FAIL docs/DECISIONS.md adds row{'s' * (len(hand) > 1)} {', '.join(hand)} by hand (its "
                f"fork's last: {last})" if hand else "PASS", f"its number `DNEW-{batch}` (`-2` its second), in the row "
                "and each citation: the merge numbers it"))
    rows, report = report_rows(batch, head, main)
    config = config_at(head)
    said = regate(head, main, files, config.get("docs_only") or DOCS_ONLY)
    out += rows + [("regate", said, "none for the lane: READY on this gate" if said.startswith("OWED") else
                    f"python3 -I -X utf8 tools/ci/gate.py run {head[:8]} --base <its base> --queue"),
                   ("conflicts", conflicts(head), "git merge main, settle each file, regate"),
                   ("vault", vault(head, main), "fix each VAULT MISS on the branch")]
    why = merge_gate.check(git, str(main / ".work" / "ci"), head, main="main")
    out.append(("gate", "PASS" if not why else f"{'TODO' if why.startswith('GATE NOT DONE') else 'FAIL'} {why}",
                f"python3 -I -X utf8 tools/ci/gate.py run {head[:8]} --base <main's sha> --queue, then gate.py wait"))
    show = lambda rev: lambda f: git("show", f"{rev}:{f}").stdout  # noqa: E731  "" where the commit has none
    before, after = kept_tests.texts(files, show(git("merge-base", base, head).stdout.strip() or base), show(head))
    skips, lists = kept_tests.skips_added(before, after), kept_tests.lists_edited(files)
    out.append(("test-skip", f"FAIL TEST SKIP ADDED: {', '.join(skips[:5])}" if skips else "PASS",
                'fix the code or the test; a skip the coordinator accepts merges with `--allow-test-skip "<why>"`'))
    out.append(("gate-lists", f"FAIL GATE LISTS: the branch edits {', '.join(lists)}" if lists else "PASS",
                "drop the edit: a list is edited on main; the coordinator's `--allow-gate-lists \"<why>\"` merges one"))
    gone = kept_tests.tests_gone(before, after, report or "")
    out.append(("test-gone", f"FAIL {gone}" if gone else "PASS", "keep the test, or name it under `## Removed tests`"))
    why = kept_tests.unexplained(kept_tests.existing(before, after, files), report)
    out.append(("existing-tests", f"FAIL {why}" if why else "PASS", "a `## Existing test changes` part in the report: "
                "a line per file and test, why its old expectation was wrong or is superseded (the spec, an issue)"))
    if report is not None:
        out += exit_checks.run(git, batch, head, base, tree, main, report, brief)
    out += tree_rows(head, tree, config, main)
    return apply_waiver(out, batch, head, main, waive_text(waive))


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="flow.py ready-check", description="A batch's report and quick rule checks.")
    for opt in ("id", "--branch", "--head", "--base", "--waive"):
        ap.add_argument(opt)
    for opt in ("--tree", "--brief"):
        ap.add_argument(opt, type=Path)
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return 2
    start = time.monotonic()
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip()
    main_tree = Path(common).parent if common else ROOT
    rev = a.head or a.branch or a.id
    head = git("rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}").stdout.strip()
    if not head:
        print(f"flow ready-check: no commit {rev}", file=sys.stderr)
        return 2
    tree = a.tree.resolve() if a.tree else tree_at(head)
    if a.tree and git("-C", str(tree), "rev-parse", "HEAD").stdout.strip() != head:
        print(f"flow ready-check: {tree} is not at {head[:8]}", file=sys.stderr)
        return 2
    base = git("rev-parse", "--verify", "--quiet", a.base).stdout.strip() if a.base else \
        git("merge-base", "main", head).stdout.strip()
    if not base:
        print(f"flow ready-check: no base {a.base or 'main'}", file=sys.stderr)
        return 2
    print(f"READY-CHECK {a.id} head={head[:8]} base={base[:8]} tree={tree or 'none'}")
    rows = checks(a.id, head, base, tree, main_tree, a.brief, a.waive)
    for name, said, fix in rows:
        print(f"{said.split(' ', 1)[0]:4} {name:14} {said.partition(' ')[2]}"
              + (f"\n     fix: {fix}" if not said.startswith(("PASS", "WAIVED")) else ""))
    fails, waived_n, todo, warn, owed = (sum(said.startswith(k) for _, said, _ in rows)
                                         for k in ("FAIL", "WAIVED", "TODO", "WARN", "OWED"))
    if fails:
        print('waiver: on the owner\'s waiver, the coordinator reruns it with --waive "<their words>"')
    print(f"READY-CHECK {a.id} {'FAIL ' + str(fails) if fails else 'PASS'}"
          f"{f', WAIVED {waived_n}' if waived_n else ''}{f', TODO {todo}' if todo else ''}"
          f"{f', WARN {warn}' if warn else ''}{f', OWED AT MERGE {owed}' if owed else ''} ({time.monotonic() - start:.0f}s)")
    return verdict(rows)


def verdict(rows: list) -> int:
    """1 on a FAIL. A TODO passes (it runs late or after the review), an OWED AT MERGE too: the merge's gate. The
    `--ready` refusal of a regate TODO is gone: lanes regating each move of main raised the source project's UI gates
    per merge from 3.78 to 6.75."""
    return int(any(said.startswith("FAIL") for _, said, _ in rows))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
