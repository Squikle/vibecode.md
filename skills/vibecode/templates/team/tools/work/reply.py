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
number and a name `docs/BACKLOG.md` pairs are one row). Only warned (`warn`): more lines than the brief allows, a
builder's reply with no `Brief: ok` / `Brief: limited by "..."` line after its shape (found, it goes to `brief`;
`Next:` and other lines may follow it, text after the quote too), `--repo` no repository or git unusable.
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
                errors.append(f"{key}={found[key]} is not a commit in {repo}")
            else:
                found[key] = done.stdout.strip()
        if "base" in found and "head" in found and not errors:
            if git(repo, "merge-base", "--is-ancestor", found["base"], found["head"]).returncode:
                errors.append(f"base={found['base'][:9]} is not an ancestor of head={found['head'][:9]}")
    except (OSError, subprocess.TimeoutExpired) as e:
        return [f"git unusable in {repo}: {e}"]
    return []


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
        warn += commits(repo, found, errors)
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
