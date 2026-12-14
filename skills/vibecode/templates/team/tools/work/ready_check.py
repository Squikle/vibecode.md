"""`flow.py ready-check`: the checks that trip a merge only after a whole gate or at `integrate.py`, in one call under
a minute, each PASS or FAIL with its fix. A lane runs it before `gate.py run`; the coordinator before a reviewer spawns.

python3 -I -X utf8 tools/work/flow.py ready-check <id> [--branch <b>] [--head <rev>] [--base <rev>] [--tree <folder>]
    <id>: the batch (`<main tree>/.work/<id>/report*.md`, the newest); --branch: its branch (default <id>); --head:
    the commit to check (default the branch's tip); --base: where its diff starts (default its merge base with main;
    an old head already in main needs it); --tree: a worktree at that commit (default the one whose HEAD it is),
    where the quick tests run.
Exit 0 every check passes (a TODO does not count); 1 a FAIL; 2 usage.

Each check is the one its gate or merge runs, never a copy:
  diff                 the head's files since the base: 0 is a FAIL (a head in its base passes the rest silently)
  from, row, row-line  `cause.FROM_LINE`/`refs_of`/`known` on line 1, `Row: <n>|none` on line 2, `cause.handover_rows`
                       (integrate.py's NO HANDOVER ROW)
  try, try-lines       `cause.report_try`; a `Try on the board:` label mid-line, which no Try reader reads
  integrate-try        `cause.try_refusal`: integrate.py's RELATIVE TRY
  cause                `cause.spec_at`/`report_cause`: integrate.py's NO CAUSE
  decisions            `merge_text.hand_numbered`: a numbered DECISIONS row the head adds over its fork from main
                       (`git merge-base main <head>`, whatever `--base` says), not a `DNEW-<id>` row
  regate               main's change since the head's whole gate's base (`since` of `.work/ci/<sha8>.json`): PASS "no
                       regate needed" when each file is `docs_only` (`tools/ci/ci.json`, gate.py's) and none is in the
                       branch's own diff (a doc both touch shares its budget); TODO else, or with no whole gate
  tree                 the tree's uncommitted changes, an untracked file anywhere included (a profile names no fixed
                       source folders, so none is skipped): the tests ran on them
  tests                `lk.py test <args>` in the tree, once per entry of `ready_tests` in the head's
                       `tools/ci/ci.json` (a list of arg lists, e.g. `[["tests"]]`); none set is a FAIL with that fix
Not checked, so a PASS is no merge: integrate.py's other refusals and the gate itself.
Not ported from the source project, each a copy of a refusal this kit's integrate.py and gate don't make: `rule-9-text`
(a report naming the helper machine: no merge-log RULE 9), `integrate-try`'s NO TRY SPEC (`cause.branch_try_refusal`:
no Try spec file) and `try-verdict` (no `try_smoke.py`), `specs.json` (no `ci_plan` spec table).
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
import merge_text  # noqa: E402

ROW_LINE = re.compile(r"^\s*(?:- )?(?:\*\*)?Row:(?:\*\*)?\s*`?(\d+|none)\b", re.I)
LABEL = re.compile(r"Try (?:spec|on the board)(?::|\*\*:)")
LEAD = re.compile(r"^\s*(?:- )?(?:#{1,4}\s+)?(?:\*\*)?")
DOCS_ONLY = ["docs/*", "*.md"]  # gate.py's default `docs_only`
TAIL = 8   # a red test run's lines shown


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
    in the branch's own diff `mine`: the gated head merges as is; "TODO ..." naming the files the gate tests, or no
    whole gate."""
    path = main / ".work" / "ci" / f"{head[:8]}.json"
    try:
        since = json.loads(path.read_text(encoding="utf-8")).get("since", "")
    except (OSError, ValueError, AttributeError):
        since = ""
    if not since:
        return f"TODO no whole gate of {head[:8]} with a base ({path}): gate it, then rerun"
    done = git("diff", "--name-only", "-z", f"{since}...main")
    if done.returncode:
        return f"TODO git cannot diff {since[:8]}...main: {done.stderr.strip()[:80]}"
    files = [f for f in done.stdout.split("\0") if f]  # one path per NUL
    loud = [f for f in files if f in mine or not any(g == "*" or fnmatch.fnmatch(f, g) for g in quiet)]
    if loud:
        return (f"TODO main since the gated base {since[:8]} touches {len(loud)} file(s) the gate tests "
                f"({', '.join(loud[:3])}): merge main and regate")
    return (f"PASS main since the gated base {since[:8]}: {len(files)} file(s), `docs_only` all, none the branch's "
            "diff shares: no regate needed")


def report_rows(batch: str, head: str, main: Path) -> list[tuple[str, str, str]]:
    """The report's checks and its cause, or the FAIL of no report."""
    found = cause.reports(batch, main)
    if not found:
        return [("report", f"FAIL no {main / '.work' / batch}/report*.md", "write the report")]
    out = [(name, f"FAIL {why}" if why else "PASS", fix)
           for name, why, fix in report_checks(batch, cause.read(found[0]), main)]
    ok = cause.spec_at(batch, head, git) or cause.report_cause(batch, main)
    out.append(("cause", "PASS" if ok else "FAIL no spec, no From: ref, no brief",
                "integrate.py's NO CAUSE: a From: line naming a ref"))
    return out


def tree_rows(head: str, tree: Path | None, config: dict) -> list[tuple[str, str, str]]:
    """The tree's dirt and its quick tests (`ready_tests`)."""
    if tree is None:
        return [("tests", f"FAIL no worktree at {head[:8]}", "rerun with --tree <a worktree at the head>")]
    out = []
    dirt = git("-C", str(tree), "status", "--porcelain").stdout.splitlines()
    if dirt:
        out.append(("tree", f"FAIL {tree} has uncommitted changes ({len(dirt)}): tests ran on them",
                    f"commit or delete them, then rerun ({dirt[0][3:]})"))
    wanted = config.get("ready_tests")
    if not wanted or not all(isinstance(a, list) for a in wanted):
        return out + [("tests", "FAIL no `ready_tests` in the head's tools/ci/ci.json",
                       'set `"ready_tests": [["<a test folder or file>", ...]]` there: each list one '
                       "`python3 -I tools/work/lk.py test` run")]
    for args in wanted:
        red, said = run_tests(tree, [str(a) for a in args])
        out.append(("tests", f"FAIL {red}" if red else f"PASS {said}",
                    f"python3 -I tools/work/lk.py test {' '.join(map(str, args))}"))
    return out


def checks(batch: str, head: str, base: str, tree: Path | None, main: Path) -> list[tuple[str, str, str]]:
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
    out += report_rows(batch, head, main)
    config = config_at(head)
    out.append(("regate", regate(head, main, files, config.get("docs_only") or DOCS_ONLY),
                "git merge main, then gate.py run <new head> --base <main's sha> --queue"))
    return out + tree_rows(head, tree, config)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="flow.py ready-check", description="A batch's report and quick rule checks.")
    ap.add_argument("id")
    ap.add_argument("--branch")
    ap.add_argument("--head")
    ap.add_argument("--base")
    ap.add_argument("--tree", type=Path)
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
    rows = checks(a.id, head, base, tree, main_tree)
    for name, said, fix in rows:
        print(f"{said.split(' ', 1)[0]:4} {name:13} {said.partition(' ')[2]}"
              + (f"\n     fix: {fix}" if not said.startswith("PASS") else ""))
    fails = sum(said.startswith("FAIL") for _, said, _ in rows)
    todo = sum(said.startswith("TODO") for _, said, _ in rows)
    print(f"READY-CHECK {a.id} {'FAIL ' + str(fails) if fails else 'PASS'}"
          f"{f', TODO {todo}' if todo else ''} ({time.monotonic() - start:.0f}s)")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
