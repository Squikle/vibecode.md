"""`flow.py ready <id> base=<sha> head=<sha>`: a tool writes a batch's done line, never the model's memory of a brief
(a brief that said `READY <id> kit=<sha>`, while `ready.py` reads `READY FOR REVIEW`, raised a false alarm 3 times in
one evening).

python3 -I -X utf8 tools/work/flow.py ready <id> base=<sha> head=<sha>
    Both shas commits of this repository, base under head, then `flow.py ready-check <id> --head <h> --base <b>` must
    pass (READY only after it). Then the line `READY FOR REVIEW <id> base=<b> head=<h>`, shas at 12, goes last into the
    batch's newest report (`<main tree>/.work/<id>/report*.md`) unless it is its last line already, and is printed:
    the reply's first line. Exit 0 written; 1 a check failed, a sha or the report missing (nothing written); 2 usage.
"""
from __future__ import annotations

import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))  # `python3 -I` leaves it off
import ready  # noqa: E402  (`newest`, `ready_line`)
import ready_check  # noqa: E402
import role_data  # noqa: E402

USAGE = 'usage: flow.py ready <id> base=<sha> head=<sha> [--waive "<owner\'s words>"]'
FIELD = re.compile(r"^(base|head)=([0-9a-fA-F]{4,40})$")
SHORT = 12


def commit(repo: Path, rev: str) -> str:
    """`rev`'s commit at SHORT, or "" (no repository, no such commit)."""
    try:
        got = subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"--short={SHORT}",
                              f"{rev}^{{commit}}"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return ""
    return got.stdout.strip() if got.returncode == 0 else ""


def fail(msg: str) -> int:
    print(f"flow ready: {msg}; nothing written", file=sys.stderr)
    return 1


def main(argv: list[str], work: Path | None = None) -> int:
    waive, rest = None, list(argv)
    if "--waive" in rest:
        i = rest.index("--waive")
        if i + 1 >= len(rest):
            print(USAGE, file=sys.stderr)
            return 2
        waive, rest = rest[i + 1], rest[:i] + rest[i + 2:]
    fields = dict(m.groups() for m in map(FIELD.match, rest[1:]) if m)
    if len(rest) != 3 or set(fields) != {"base", "head"}:
        print(USAGE, file=sys.stderr)
        return 2
    batch = rest[0]
    work = work or role_data.main_work(ROOT)
    report = ready.newest(work / batch, "report")
    if report is None:
        return fail(f"no {work / batch / 'report.md'}")
    base, head = commit(ROOT, fields["base"]), commit(ROOT, fields["head"])
    if not (base and head):
        return fail(f"base={fields['base']} or head={fields['head']} is no commit here")
    if subprocess.run(["git", "-C", str(ROOT), "merge-base", "--is-ancestor", base, head]).returncode:
        return fail(f"base={base} is not under head={head}")
    rc_args = [batch, "--head", head, "--base", base] + (["--waive", waive] if waive is not None else [])
    if ready_check.main(rc_args) != 0:
        return fail("`flow.py ready-check` did not pass")
    line = f"READY FOR REVIEW {batch} base={base} head={head}"
    text = report.read_text(encoding="utf-8")
    if text.rstrip().splitlines()[-1:] != [line]:
        with report.open("a", encoding="utf-8", newline="") as f:
            f.write(("" if text.endswith("\n") or not text else "\n") + line + "\n")
    print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
