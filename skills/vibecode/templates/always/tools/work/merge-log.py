"""Add one entry to docs/MERGES.md, newest on top, without reading the file into anyone's context.

    python3 -I tools/work/merge-log.py --batch <id> --sha <sha8> --what "<what merged>" --up "<redeployed?>" \
        --try "<what to try>" --from '`docs/specs/done/<id>.md`'

The entry goes right after the marker line in the file's header. The file stays UTF-8 with LF. Nothing is committed.
`tools/ci/gate.py ship` calls it; by hand only when a merge is finished without the gate's ship.
`--from` names why the batch was made (`merge-cause`): a backticked batch id, a backticked `docs/...md` path, or
`Owner YYYY-MM-DD: "<quote>"` (tools/work/cause.py); with none of them the entry is refused in one line. Put it in
single quotes: in double quotes a backtick is PowerShell's escape and bash's command substitution. Left out, it is the
batch's spec, else a `From:` line of its reports or brief in the main tree's `.work/<id>/` (cause.py `cause_in`).
`--try` left out: the one-line `**Try:** ..` of `docs/specs/<id>.md` (or `done/`), else the newest report's Try it;
none: refused (`NO TRY:`). A `DNEW-<branch>` token in --what, --try or --from is refused (`TOKEN IN ENTRY:`): pass
the number integrate.py printed (`DECISION: <token> -> <n>`).
In a git checkout a MERGES file already changed there is refused first, nothing written (`MERGES CHANGED:`): the
ship commits it by its path and would take another session's edit.
The entry gets a `- **Recall:** ..` bullet: `tools/kmap/kmap.py recall <sha> --batch <id> --log`, the map at the
merge's first parent against the files it changed, also logged in `.work/kmap/recall.jsonl` with its miss
candidates. Only when the MERGES file sits in a git checkout and the tool is there; `--no-recall` leaves it out.
A failed measure is a `not measured (..)` bullet, never a refused entry.
A merge commit carrying `UNGATED: <why>` (`integrate.py --ungated`) gets a `- **UNGATED:** <why>` bullet.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse
import datetime
import re
import subprocess
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # `python3 -I` leaves it off
from cause import cause_in, refs_of, try_in  # noqa: E402
from merge_text import DNEW  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kmap"))
from kmap_parse import spec_try as try_of  # noqa: E402  (the one reading of a spec's Try line)


def spec_try(specs: Path, batch: str) -> str:
    """The batch's spec Try, open (`specs/<id>.md`) or built (`specs/done/<id>.md`); "" when there is none."""
    for p in (specs / f"{batch}.md", specs / "done" / f"{batch}.md"):
        if p.is_file():
            return try_of(p.read_bytes().decode("utf-8"))
    return ""


DEFAULT_FILE = Path(__file__).resolve().parents[2] / "docs" / "MERGES.md"
MARKER = "<!-- merge-log.py adds each new entry below this line, newest first -->"
KMAP = Path(__file__).resolve().parents[1] / "kmap" / "kmap.py"
RECALL_TIMEOUT = 30   # `kmap recall --log` took 2.0 s cold, the slowest cold map build seen 7 s


def recall_of(merges: Path, batch: str, sha: str) -> str:
    """The `Recall:` bullet's text; "" when the MERGES file is in no git checkout or the tool is missing."""
    repo = merges.resolve().parents[1]
    if not KMAP.is_file() or not (repo / ".git").exists():
        return ""
    try:
        got = subprocess.run([sys.executable, "-I", "-X", "utf8", str(KMAP), "--root", str(repo), "recall", sha,
                              "--batch", batch, "--log"], capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=RECALL_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as e:
        return f"not measured ({type(e).__name__})"
    lines = got.stdout.splitlines()
    sys.stdout.write("".join(ln + "\n" for ln in lines if ln.startswith("RECALL ")))
    return next((ln[len("MERGES: "):] for ln in lines if ln.startswith("MERGES: ")), "") or \
        f"not measured (kmap exit {got.returncode})"


def ungated_of(merges: Path, sha: str) -> str:
    """The `<why>` of the merge commit's `UNGATED: <why>` line (`integrate.py --ungated` writes it); "" when none, or
    outside a git checkout."""
    repo = merges.resolve().parents[1]
    if not (repo / ".git").exists():
        return ""
    try:
        got = subprocess.run(["git", "-C", str(repo), "log", "-1", "--format=%B", sha],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    except (OSError, subprocess.SubprocessError):
        return ""
    return next(iter(re.findall(r"(?m)^UNGATED: (.+)$", got.stdout)), "") if got.returncode == 0 else ""


def changed_already(merges: Path) -> str:
    """The file's repo path when it is already changed in its git checkout, so the ship's commit by that path would
    take another session's edit; "" when clean or in no checkout."""
    repo = merges.resolve().parents[1]
    if not (repo / ".git").exists():
        return ""

    def git(*a: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=30)
    top = git("rev-parse", "--show-toplevel")
    if top.returncode or Path(top.stdout.strip()).resolve() != repo:  # a bare `.git` folder: git answers for the outer repo
        return ""
    rel = merges.resolve().relative_to(repo).as_posix()
    return rel if git("status", "--porcelain", "--", rel).stdout.strip() else ""


def main_tree(merges: Path) -> Path:
    """The tree whose `.work/<batch>/` holds the batch's reports and brief: the main tree of the MERGES file's git
    checkout (its worktrees share that `.work`), else the folder the MERGES file's `docs/` is in."""
    repo = merges.resolve().parents[1]
    if (repo / ".git").exists():
        got = subprocess.run(["git", "-C", str(repo), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        if got.returncode == 0 and got.stdout.strip():
            return Path(got.stdout.strip()).parent
    return repo


def one_line(text: str) -> str:
    return " ".join(text.split())


def entry(when: str, batch: str, sha: str, what: str, up: str, try_: str, from_: str = "", recall: str = "",
          ungated: str = "") -> str:
    return (f"### {one_line(when)} · {one_line(batch)} · {one_line(sha)}\n"
            f"- **What:** {one_line(what)}\n- **Up:** {one_line(up)}\n- **Try:** {one_line(try_)}\n"
            f"- **From:** {one_line(from_)}\n" + (f"- **UNGATED:** {one_line(ungated)}\n" if ungated else "")
            + (f"- **Recall:** {one_line(recall)}\n" if recall else "") + "\n")


def add(path: Path, text: str) -> None:
    old = path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    at = old.find(MARKER)
    if at < 0:
        raise SystemExit(f"{path}: the marker line is missing: {MARKER}")
    at = old.index("\n", at) + 1
    rest = old[at:].lstrip("\n")
    path.write_bytes((old[:at] + "\n" + text + rest).encode("utf-8"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Insert one entry at the top of docs/MERGES.md (never commits).")
    ap.add_argument("--batch", required=True, help="the batch id")
    ap.add_argument("--sha", required=True, help="the merge commit, short or full")
    ap.add_argument("--what", required=True, help="what was merged, one clause")
    ap.add_argument("--up", required=True, help='"yes, redeployed and healthy", "no, docs only" or "no: why"')
    ap.add_argument("--try", dest="try_", help="what to try, one clause; default: the `**Try:**` line of the batch's "
                    "spec, else its newest report's Try it")
    ap.add_argument("--from", dest="from_", default="", help='why it was made: `<batch id>`, `docs/...md` or Owner '
                    'YYYY-MM-DD: "<quote>"; default: the spec, else a From: line of its reports or brief')
    ap.add_argument("--when", help="YYYY-MM-DD HH:MM; default: the local clock now")
    ap.add_argument("--file", type=Path, default=DEFAULT_FILE, help=f"default: {DEFAULT_FILE}")
    ap.add_argument("--no-recall", action="store_true", help="no `Recall:` bullet (tools/kmap/kmap.py recall)")
    a = ap.parse_args(argv)
    if rel := changed_already(a.file):
        sys.stderr.write(f"MERGES CHANGED: {rel} is already changed in the tree, and the ship commits it by its path: "
                         f"commit it or restore it first; nothing added\n")
        return 2
    work = main_tree(a.file)
    from_ = a.from_ or cause_in(a.batch, a.file.resolve().parents[1], work)
    if not refs_of(from_):
        sys.stderr.write(f"NO CAUSE: --from names no `batch id`, `docs/...md` path, `red test` (`x.spec.ts:N`, "
                         f"`tests/x.py::name`) or Owner YYYY-MM-DD: \"quote\" "
                         f"({one_line(from_)[:60] or 'not given, and no spec, From: line or brief'}); nothing added\n")
        return 2
    try_ = a.try_ or spec_try(a.file.parent / "specs", a.batch) or try_in(a.batch, work)
    if not try_:
        sys.stderr.write(f"NO TRY: no --try, docs/specs/{a.batch}.md (or done/) has no one-line `**Try:** ..`, and no "
                         f"report in .work/{a.batch}/ has a Try line; nothing added\n")
        return 2
    # A `.work` report is never numbered by the merge: a token it gives From: or Try: would stay unnumbered on main.
    if hit := next(((n, m[0]) for n, v in (("what", a.what), ("try", try_), ("from", from_)) if (m := DNEW.search(v))), None):
        sys.stderr.write(f"TOKEN IN ENTRY: {hit[1]} in --{hit[0]}: pass --{hit[0]} with the number integrate.py printed "
                         f"(`DECISION: {hit[1]} -> <n>`); nothing added\n")
        return 2
    when = a.when or datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    recall = "" if a.no_recall else recall_of(a.file, a.batch, a.sha)
    add(a.file, entry(when, a.batch, a.sha, a.what, a.up, try_, from_, recall, ungated_of(a.file, a.sha)))
    sys.stdout.write(f"added {a.batch} {a.sha} to {a.file} (not committed)\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
