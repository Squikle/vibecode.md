"""A child's reply, checked by script, not by eye (Hermes Agent delegation's `output_schema`: a
reply that breaks its shape gets ONE correction turn with the errors verbatim).

python3 -I -X utf8 tools/work/reply.py check <role> [--id <id>] [--repo <tree>] <text | - | @file>
    role: builder or reviewer; `-` reads stdin. `--id`: the id as the child's brief names it. Exit 0: one JSON line
    (`kind`, `id` and the shape's fields, shas in full; `warn` for what is off but no reason to answer again).
    Exit 1: one line `REPLY REFUSED: <reasons>. Answer again: <shape>`, which the coordinator pastes back to the child
    as its one correction turn. Exit 2: usage.

Shapes (`docs/workflow/lane-brief.md`, `reviewer-brief.md`, `coordinator-more.md`'s pause): `READY FOR REVIEW <id>
base=<sha> head=<sha>`, `DONE <id> head=<sha>`, `READY TO MERGE <id> head=<sha>`, `PAUSED <id> <sha> <where>`,
`ALREADY BUILT <id> by <commit>`, and a reviewer's `CHANGES NEEDED` verdict line. Text after the fields is kept out
of the check; `*`, backticks and a leading bullet or emoji are dropped. Refused: a broken shape, a sha that is no commit
in `--repo` (default: this tree; worktrees share one object store), `base` not under `head`, another row's id (a
number and a name `docs/BACKLOG.md` pairs are one row), a builder's `READY FOR REVIEW` whose report quotes a GATE
line no run log or gate record of its batch holds, or no count unless it says `no suite run` (a docs-only batch).
Only warned (`warn`): more lines than the brief allows, a builder's reply with no `Brief: ok` / `Brief: limited by
"..."` line after its shape (found, it goes to `brief`; `Next:` and other lines may follow it, text after the quote
too), `--repo` no repository or git unusable, a `READY FOR REVIEW` with no `.work/<id>/report*.md` in the main tree,
a READY's plain count (`N passed`) no run log holds (`counts_check`).
`--repo` an outside code repository (its main tree has no `tools/ci/gate.py`: its checks run on its PR or MR): the shas
are checked there, the report is this project's (`.work/<id>/` of this tree's main tree, then the repository's), a
quoted GATE line is still checked, and no report or no count only warns.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import json
import pathlib
import re
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[2]
SHA = r"(?P<{}>[0-9a-fA-F]{{4,40}})"
SHAPES = {  # kind: (the words it starts with, its full form, the shape to answer with)
    "review": ("READY FOR REVIEW", rf"READY FOR REVIEW (?P<id>\S+) base={SHA.format('base')} head={SHA.format('head')}\b",
               "READY FOR REVIEW <id> base=<commit you cut from> head=<commit>"),
    "merge": ("READY TO MERGE", rf"READY TO MERGE (?P<id>\S+) head={SHA.format('head')}\b", "READY TO MERGE <id> head=<sha>"),
    "paused": ("PAUSED", rf"PAUSED (?P<id>\S+) {SHA.format('sha')}\b ?(?P<where>.*)", "PAUSED <id> <sha> <where>"),
    "built": ("ALREADY BUILT", rf"ALREADY BUILT (?P<id>\S+) by {SHA.format('by')}\b", "ALREADY BUILT <id> by <commit>"),
    "done": ("DONE", rf"DONE (?P<id>\S+) head={SHA.format('head')}\b", "DONE <id> head=<sha>"),
}
ROLES = {  # role: kinds it may answer, whether the shape is the first line, kinds that need a `Brief:` line, max lines
    "builder": {"kinds": ("review", "done", "built", "paused"), "first": True, "brief": ("review", "done", "built"),
                "lines": 8},
    "reviewer": {"kinds": ("merge", "paused"), "first": False, "brief": (), "lines": 8},
}
BRIEF = re.compile(r'Brief: (ok\b|limited by ".+")')
CHANGES = re.compile(r"(Verdict:\s*)?CHANGES NEEDED")
ROW = re.compile(r"^\| (\d+) \| `([^`]+)`", re.M)  # a `docs/BACKLOG.md` row: its number, its name
# a gate's verdict line as `gate.py wait` prints it (`gate_reds.status_line`), up to a backtick or a sentence's end
GATE = re.compile(r"\bGATE [0-9a-f]{8} [A-Z][A-Z-]*[^`\n]*?(?=`|\.\s|\.?$)", re.M)
NO_RUN = re.compile(r"\bno suite run\b", re.I)  # a docs-only batch's report: no count asked
PAIR = re.compile(r"(\S+) (\d+)/(\d+)")  # a part's count in a GATE line: `unit 6433/0`
HERE = pathlib.Path(__file__).resolve().parent


def plain(line):
    """The line without markdown or a leading bullet or emoji (`✅ READY FOR REVIEW`)."""
    return re.sub(r"^[^\w(\"]+", "", line.replace("*", "").replace("`", "")).strip()


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8", timeout=30)


def commits(repo, found, errors):
    """Each sha field resolved to its full commit in `repo`; `base` under `head`. Returns warnings: git unusable or
    `repo` no repository, which is the coordinator's slip, never the child's."""
    try:
        if git(repo, "rev-parse", "--git-dir").returncode:
            return [f"{repo} is no git repository: shas not checked"]
        for key in ("base", "head", "sha", "by"):
            if key not in found:
                continue
            done = git(repo, "rev-parse", "--verify", "--quiet", f"{found[key]}^{{commit}}")
            if done.returncode:
                errors.append(f"{key}={found[key]} is not a commit in {repo} (a lane in an outside repository: "
                              "`--repo <its tree>`)")
            else:
                found[key] = done.stdout.strip()
        if "base" in found and "head" in found and not errors:
            if git(repo, "merge-base", "--is-ancestor", found["base"], found["head"]).returncode:
                errors.append(f"base={found['base'][:9]} is not an ancestor of head={found['head'][:9]}")
    except (OSError, subprocess.TimeoutExpired) as e:
        return [f"git unusable in {repo}: {e}"]
    return []


def main_tree(repo):
    """`repo`'s main tree: its `--git-common-dir`'s parent (a worktree's main checkout); `repo` itself when git fails."""
    done = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return pathlib.Path(done.stdout.strip()).parent if not done.returncode and done.stdout.strip() else pathlib.Path(repo)


def outside(main):
    """An outside code repository: its main tree has no kit gate (`tools/ci/gate.py`); its checks run on its PR or MR."""
    return not (pathlib.Path(main) / "tools" / "ci" / "gate.py").is_file()


def report_of(repo, rid):
    """(the main tree the report is in, its newest `.work/<id>/report*.md` or None) by the reply's id or the name
    BACKLOG pairs with it: `repo`'s main tree, and first this project's for an outside repository."""
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))  # an isolated run drops this script's folder from the path
    import cause
    main = main_tree(repo)
    name = next((n for num, n in ROW.findall(read_backlog()) if num == rid), rid)
    for tree in dict.fromkeys([main_tree(ROOT), main] if outside(main) else [main]):
        found = cause.reports(rid, tree) or cause.reports(name, tree)
        if found:
            return tree, found[0]
    return main, None


def held(quote, truths):
    """A quoted GATE line's facts are one of `truths`': its verdict, and each part count it quotes (`unit 6433/0`).
    Prose after it, a cut, an escaped table bar or another gate version's wording never matters."""
    verdict, pairs = quote.split()[2], set(PAIR.findall(quote))
    return any(truth.split()[2:3] == [verdict] and pairs <= set(PAIR.findall(truth)) for truth in truths)


def gate_records(main, sha8):
    """The GATE lines rebuilt from `.work/ci/<sha8>.json` and `<sha8>.<mode>.json` (`gate_reds.status_line`):
    `gate.py wait` prints the line to the console, and a lane's log may not keep it."""
    out = []
    records = sorted((pathlib.Path(main) / ".work" / "ci").glob(f"{sha8}*.json"))
    if records and str(HERE.parent / "ci") not in sys.path:
        sys.path.insert(0, str(HERE.parent / "ci"))
    for record in records:
        try:
            result = json.loads(record.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        try:
            import gate_reds
            out.append(gate_reds.status_line(result))
        except Exception:  # noqa: BLE001  (a copy with no tools/ci, an older record's shape): its verdict
            out.append(f"GATE {sha8} {result.get('verdict', '?') if isinstance(result, dict) else '?'}")
    return out


def count_faults(text, runs, main):
    """(the quoted counts no run log holds, the quoted GATE lines no run log or gate record holds, True when the
    report quotes no count at all and does not say `no suite run`)."""
    import exit_checks
    gates = list(dict.fromkeys(m.group(0).strip() for m in GATE.finditer(text)))
    bad = []
    for g in gates:
        sha8 = g.split()[1]
        truths = [line[line.index(f"GATE {sha8} "):] for line in runs.splitlines() if f"GATE {sha8} " in line]
        if not held(g, truths + gate_records(main, sha8)):
            bad.append(g if len(g) <= 100 else g[:97] + "...")
    none = not exit_checks.clauses(text) and not gates and not NO_RUN.search(text)
    return exit_checks.unseen(text, runs), bad, none


def counts_check(repo, found, errors):
    """Each GATE line the builder's report quotes is in a run log of its batch (`exit_checks.logs`: `runs.log`,
    `gate-*.log`, `.work/ci/<sha8>/`) or its gate record (`gate_records`), and some count is quoted unless the report
    says `no suite run`: else refused (a report said `42 OK` while a test was red). A plain count (`exit_checks.clauses`:
    `N passed`, `Ran N tests`) no log holds is a warning: honest READYs quote one from a summed, a `-k` or a console
    run often (40 % where measured), too often to refuse. Returns warnings."""
    try:
        main, report = report_of(repo, found["id"])
        import cause
        import exit_checks
    except ImportError as e:  # a copy of this tool with no tools beside it
        return [f"{e}: the counts not checked"]
    except (OSError, subprocess.TimeoutExpired) as e:
        return [f"git unusable in {repo}: {e}"]
    away = outside(main_tree(repo))
    if report is None:
        return [f"no .work/{found['id']}/report.md in {main}" + (f" nor {main_tree(ROOT)} (an outside repository: read "
                "its PR or MR checks)" if away else "") + ": the counts not checked"]
    counts, gates, none = count_faults(cause.read(report), exit_checks.logs(report.parent, main, found["head"]), main)
    warn = [f"{report.name} quotes no test count: the outside repository's are its PR or MR checks, read them"] \
        if none and away else []
    if gates:
        quoted = " and ".join(f"`{b}`" for b in gates)
        errors.append(f"{report.name} quotes {quoted}, which no run log of {report.parent} and no gate record "
                      "(.work/ci/<sha8>*.json) holds: paste the GATE line `gate.py wait` printed")
    elif none and not away:
        errors.append(f"{report.name} quotes no test count: paste a run's summary (`N passed`, `Ran N tests`) or its "
                      "GATE line, or write `no suite run` for a docs-only batch")
    quoted = ", ".join(f"`{b}`" for b in counts)
    return warn + ([f"{report.name} quotes {quoted}, which no run log of the batch holds"] if counts else [])


def read_backlog(root=ROOT):
    try:
        return (root / "docs" / "BACKLOG.md").read_text(encoding="utf-8")
    except OSError:
        return ""


def same_row(got, want, root=ROOT):
    """`got` names row `want`: equal, or `docs/BACKLOG.md` pairs the number with the name."""
    if got == want:
        return True
    return any({got, want} == {n, name} for n, name in ROW.findall(read_backlog(root)))


def parse(role, text, want_id=None, repo=ROOT):
    """(0, the JSON dict) or (1, the refusal line)."""
    rule = ROLES[role]
    lines = [plain(l) for l in text.strip().splitlines() if l.strip()]
    errors, warn, found, kind, at = [], [], None, None, 0
    for at, line in enumerate(lines[:1] if rule["first"] else lines):
        k = next((k for k in rule["kinds"] if line.startswith(SHAPES[k][0])), None)
        if k:
            kind, m = k, re.match(SHAPES[k][1], line)
            if m is None:
                errors.append(f"`{line}` does not match `{SHAPES[k][2]}`")
            found = {key: v.strip() for key, v in m.groupdict().items()} if m else None
            break
    shapes = " or ".join(SHAPES[k][2] for k in rule["kinds"])
    if kind is None and role == "reviewer" and any(CHANGES.match(l) for l in lines):
        return 0, {"kind": "changes", "role": role}
    if kind is None:
        where = "the first line" if rule["first"] else "a line"
        errors.append(f"{where} must be {shapes}" + (" (or a CHANGES NEEDED verdict line)" if role == "reviewer" else ""))
    if len(lines) > rule["lines"]:
        warn.append(f"{len(lines)} lines, the brief allows {rule['lines']}")
    brief = next((m.group(1) for l in lines[at + 1:] if (m := BRIEF.match(l))), None) if kind in rule["brief"] else None
    if kind in rule["brief"] and brief is None:
        warn.append('no `Brief: ok` or `Brief: limited by "<the brief\'s line>"` line')
    if found and want_id and not same_row(found["id"], want_id):
        errors.append(f"id {found['id']}, not {want_id}")
    if found and not errors:
        said = commits(repo, found, errors)
        warn += said or (counts_check(repo, found, errors) if kind == "review" and not errors else [])
    if errors:
        return 1, f"REPLY REFUSED: {'; '.join(errors)}. Answer again: {SHAPES[kind][2] if kind else shapes}"
    return 0, {"kind": kind, "role": role, **found, **({"brief": brief} if brief else {}),
               **({"warn": warn} if warn else {})}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    opts = {}
    for flag in ("--id", "--repo"):
        if flag in argv:
            i = argv.index(flag)
            opts[flag] = argv[i + 1]
            del argv[i:i + 2]
    if len(argv) != 3 or argv[0] != "check" or argv[1] not in ROLES:
        print(__doc__)
        return 2
    src = argv[2]
    text = sys.stdin.read() if src == "-" else pathlib.Path(src[1:]).read_text(encoding="utf-8") if src.startswith("@") else src
    code, out = parse(argv[1], text, opts.get("--id"), pathlib.Path(opts.get("--repo", ROOT)))
    print(json.dumps(out) if code == 0 else out)
    return code


if __name__ == "__main__":
    sys.exit(main())
