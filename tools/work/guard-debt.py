"""Guard debt: the coordinator's lessons whose guard is not code yet.

Usage: python3 -I -X utf8 tools/work/guard-debt.py [--lessons <path>] [--log-file <path>]
                                                   [--check | --log --took <lesson>:<row id>,...]
Reads the lessons of `<main tree>/.work/coordinator-now.md` (`--lessons`; the register `docs/LESSONS.md` too):
`## N. title` blocks (the register's `## L<n>.`) with a `- Guard:` line, else the bullets of its `## Rules` section, a guard after `guard:` (a bullet's number is its place, so a sweep's
numbers hold while rules are edited in place or added at the end). Each lesson's guard is `code` (a tracked
non-markdown file, a test name `git grep` finds in code, or a `fixed-by <name>` that resolves: a done spec, a tracked
file's name or stem, a `Merge <name>:` on `main`), `to-do` (to-do, owed, debt, candidate), `prose` or `none`.
Prints `GUARD-DEBT ...`, `NEW lessons ...` (after the last sweep's `upto`), the debt ranked (10), `UNRESOLVED
fixed-by` and `RENAME` lines (the coordinator applies them to its file).
`--check`: exit 1 when the debt of the lessons up to `docs/log/guard-debt.md`'s last `upto` rose, naming each.
`--log --took`: appends the sweep's line to that log (the only writer of its form).
Exit 2: a missing lessons file, a file with no lessons in either shape, a bad `--took`, a failed git call.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse
import os
import re
import subprocess
import tempfile
from collections import Counter
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LOG = Path("docs") / "log" / "guard-debt.md"
LOG_HEAD = ("# Guard debt\n\nOne line per sweep, written by `tools/work/guard-debt.py --log`; never edited by hand. "
            "`--check` holds each line's `debt` over its `debt-of` set.\n\n")
CLASSES = ("code", "prose", "to-do", "none")
SHOWN, CUT = 10, 120

BLOCK = re.compile(r"^## L?(\d+)\. ?(.*)$")  # the register's `## L<n>.` (tools/work/lessons.py) too
RULES = re.compile(r"^## Rules\s*$")
DATE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
MARK = re.compile(r"(?i)\bguard:\s*(.*)$")
NONE = re.compile(r"(?i)^\s*(none|-)?\s*\.?\s*$|^\s*none\b")
TODO = re.compile(r"(?i)\bto-?do\b|\bowed\b|\bdebt\b|\bcandidate\b")
FIXED_BY = re.compile(r"\bfixed-by\s+`?([\w./\\-]*\w)")
FILE = re.compile(r"(?<![\w/\\.-])((?:[\w.-]+[/\\])*[\w.-]+\.(?:py|ps1|ts|tsx|mjs|cjs|js|json|sh|ya?ml|toml))\b")
TEST = re.compile(r"\btest_\w+\b(?!\.)")
NAMED = re.compile(r"(?i)\b(?:lessons?|rules?|repeats?(?:\s+of)?|refines|corrects|extends)\b[\s:]*"
                   r"((?:\*\*)?\d+\b(?:\*\*)?(?:\s*(?:/|,|and|\+|&)\s*(?:\*\*)?\d+\b(?:\*\*)?)*)")
SWEEP = re.compile(r"^- .* SWEEP upto=(\d+) .*?\bdebt=(\d+) .*?\bdebt-of=(\S*)\s*$")


def lesson(n, line, lines, guards):
    date = DATE.search(lines[0])
    return {"n": str(n), "order": n, "line": line, "date": date.group(1) if date else "-", "text": "\n".join(lines),
            "guard": " | ".join(g for g in guards if g) or None}


def parse(text: str) -> list[dict] | None:
    """The lessons, in file order: `{n, order, line, date, text, guard}`; a guard joins every mark's text, else None.
    `## N.` blocks when the file has any, else the `## Rules` bullets (a line under a bullet joins it); None: neither."""
    rows = text.splitlines()
    blocks = [(i, m) for i, r in enumerate(rows) if (m := BLOCK.match(r.rstrip("\r")))]
    out = []
    if blocks:
        for k, (i, m) in enumerate(blocks):
            end = next((j for j in range(i + 1, len(rows)) if rows[j].startswith("## ")), len(rows))
            body = [r.rstrip("\r") for r in rows[i:end]]
            out.append(lesson(int(m.group(1)), i + 1, body, [g.group(1).strip() for r in body[1:]
                                                            if (g := re.match(r"(?i)^- Guard:\s*(.*)$", r))]))
        return out
    start = next((i for i, r in enumerate(rows) if RULES.match(r.rstrip("\r"))), None)
    if start is None:
        return None
    cur = None
    for i in range(start + 1, len(rows)):
        r = rows[i].rstrip("\r")
        if r.startswith("## "):
            break
        if r.startswith("- "):
            cur = [i + 1, [r]]
            out.append(cur)
        elif cur and r.strip():
            cur[1].append(r)
    return [lesson(k, line, body, [m.group(1).strip() for b in body if (m := MARK.search(b))])
            for k, (line, body) in enumerate(out, 1)]


def names(guard: str | None) -> list[tuple[str, str]]:
    """What a resolver must answer for a guard: `fixed-by` names, tracked-file paths, test names."""
    if not guard:
        return []
    fixed = [m.group(1).rstrip(".") for m in FIXED_BY.finditer(guard)]
    files = [m.group(1).replace("\\", "/") for m in FILE.finditer(guard)]
    out = [("fixed-by", n) for n in fixed]
    out += [("file", f) for f in files if f not in fixed and not f.endswith(".md") and not f.startswith(".work/")]
    out += [("test", t) for t in TEST.findall(guard)]
    return list(dict.fromkeys(out))


def classify(guard: str | None, exists) -> tuple[str, list, list]:
    """(class, renames, unresolved) of one lesson's guard text, pure: `exists(kind, name)` -> a target or None.
    A promise (to-do, owed, debt, candidate) wins: the debt is what is still owed; else a name that resolves is
    `code`, prose beside it too. A rename is to a file; a merge on `main` is code with no file to name."""
    if guard is None or NONE.match(guard):
        return "none", [], []
    found, unresolved = [], []
    for kind, name in names(guard):
        target = exists(kind, name)
        if target:
            found.append((kind, name, target))
        elif kind == "fixed-by":
            unresolved.append(name)
    cls = "to-do" if TODO.search(guard) else "code" if found else "prose"
    renames = [(n, t) for k, n, t in found
               if k == "fixed-by" and t != n and not t.startswith("merge ")] if cls == "code" else []
    return cls, renames, unresolved


def classify_all(lessons: list[dict], exists) -> list[dict]:
    out = []
    for x in lessons:
        cls, renames, unresolved = classify(x["guard"], exists)
        out.append({**x, "cls": cls, "renames": renames, "unresolved": unresolved})
    return out


def rank(rows: list[dict]) -> list[dict]:
    """The debt: by how many later lessons name its number (a repeat), then the newest number first."""
    named = Counter()
    for r in rows:
        nums = {int(n) for m in NAMED.finditer(r["text"]) for n in re.findall(r"\d+", m.group(1))}
        named.update(n for n in nums if n < r["order"])
    debt = [{**r, "repeats": named[r["order"]]} for r in rows if r["cls"] != "code"]
    return sorted(debt, key=lambda r: (-r["repeats"], -r["order"], -r["line"]))


def counts(rows: list[dict]) -> str:
    c = Counter(r["cls"] for r in rows)
    return " ".join(f"{k}={c[k]}" for k in CLASSES) + f" debt={len(rows) - c['code']}"


def last_sweep(log_text: str) -> dict | None:
    hits = [m for line in log_text.splitlines() if (m := SWEEP.match(line.rstrip("\r")))]
    if not hits:
        return None
    m = hits[-1]
    return {"upto": int(m.group(1)), "debt": int(m.group(2)), "debt_of": unfold(m.group(3))}


def fold(ids: list[str]) -> str:
    """`6,9,12-14`: runs of numbers folded."""
    out, run = [], []
    for n in sorted({int(i) for i in ids}):
        if run and n == run[-1] + 1:
            run.append(n)
            continue
        if run:
            out.append(str(run[0]) if len(run) == 1 else f"{run[0]}-{run[-1]}")
        run = [n]
    if run:
        out.append(str(run[0]) if len(run) == 1 else f"{run[0]}-{run[-1]}")
    return ",".join(out) or "-"


def unfold(text: str) -> set[str]:
    out = set()
    for part in filter(None, text.split(",")):
        a, _, b = part.partition("-")
        out |= {str(k) for k in range(int(a), int(b) + 1)} if b and a.isdigit() and b.isdigit() else {part}
    return out - {"", "-"}


def cut(s: str | None) -> str:
    s = " ".join((s or "(no guard)").split())
    return s if len(s) <= CUT else s[:CUT - 1] + "…"


def report(rows: list[dict], log_text: str) -> list[str]:
    sweep = last_sweep(log_text)
    upto = sweep["upto"] if sweep else 0
    new = [r for r in rows if r["order"] > upto]
    span = f"{min(r['order'] for r in new)}..{max(r['order'] for r in new)}" if new else "none"
    out = [f"GUARD-DEBT {counts(rows)}",
           f"NEW lessons {span}: {len(new)}, debt={sum(r['cls'] != 'code' for r in new)}"]
    debt = rank(rows)
    out.append(f"DEBT ranked ({min(SHOWN, len(debt))} of {len(debt)}; repeats = later lessons naming it):")
    out += [f"  {r['n']} {r['date']} {r['cls']} repeats={r['repeats']} line {r['line']}: {cut(r['guard'])}"
            for r in debt[:SHOWN]]
    out += [f"UNRESOLVED fixed-by {n} (lesson {r['n']})" for r in rows for n in r["unresolved"]]
    out += [f"RENAME lesson {r['n']} line {r['line']}: fixed-by {n} -> fixed-by {t}"
            for r in rows for n, t in r["renames"]]
    return out


def check(rows: list[dict], log_text: str) -> tuple[int, list[str]]:
    """Exit 1 when the debt of the lessons up to the last sweep's `upto` is above its `debt`; names each that rose."""
    sweep = last_sweep(log_text)
    if sweep is None:
        return 0, ["CHECK ok: no sweep logged yet"]
    debt = [r for r in rows if r["order"] <= sweep["upto"] and r["cls"] != "code"]
    rose = [r for r in debt if r["n"] not in sweep["debt_of"]]
    code = 1 if len(debt) > sweep["debt"] else 0
    out = [f"CHECK {'ROSE' if code else 'ok'}: upto={sweep['upto']} debt {sweep['debt']} -> {len(debt)}"]
    out += [f"ROSE {r['n']} line {r['line']} {r['cls']}: {cut(r['guard'])}" for r in rose]
    return code, out


def log_line(rows: list[dict], log_text: str, took: list[str], stamp: str) -> str:
    """The sweep's line: `upto`, the counts, how far the last line's set fell, the taken rows, the debt set."""
    debt_ns = {r["n"] for r in rows if r["cls"] != "code"}
    for t in took:
        n, _, row = t.partition(":")
        if n not in debt_ns or not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", row):
            raise ValueError(f"--took {t!r}: want <debt lesson>:<row id>; lesson {n} is no debt or the row id is bad")
    sweep = last_sweep(log_text)
    old = "- -> -"
    if sweep:
        old = f"{sweep['debt']} -> {sum(r['cls'] != 'code' for r in rows if r['order'] <= sweep['upto'])}"
    upto = max((r["order"] for r in rows), default=0)
    return (f"- {stamp} SWEEP upto={upto} {counts(rows)} old {old} took={','.join(took) or '-'} "
            f"debt-of={fold(list(debt_ns))}")


def git(root: Path, *args: str, ok=(0,)) -> str:
    p = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if p.returncode not in ok:
        raise OSError(f"git {' '.join(args[:3])} failed ({p.returncode}): {p.stderr.strip()[:200]}")
    return p.stdout


def git_exists(root: Path, queries: set[tuple[str, str]]):
    """One `ls-files`, one `grep -ohwF -f` over the tracked code (not markdown, not this tool's test, whose fixtures
    name fake tests) for every test name, one `log` of `main` (a `Merge <name>:` subject)."""
    files = [f for f in git(root, "ls-files", "-z").split("\0") if f]  # a space or an em dash: one path
    tests = sorted(n for k, n in queries if k == "test")
    seen = set()
    if tests:
        fd, path = tempfile.mkstemp(suffix=".txt")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write("\n".join(tests) + "\n")
            seen = set(git(root, "grep", "-ohwF", "-f", path, "--", ".", ":!*.md", ":!**/test_guard_debt.py",
                           ok=(0, 1)).split())
        finally:
            os.unlink(path)
    merges = {}
    for line in git(root, "log", "--format=%h %s", "main", ok=(0, 128)).splitlines():  # 128: no `main` yet
        sha, _, subject = line.partition(" ")
        if m := re.match(r"Merge (\S+?):", subject):
            merges.setdefault(m.group(1), sha)

    def tracked(name: str) -> str | None:
        return next((f for f in files if f == name or f.endswith("/" + name)), None)

    def exists(kind: str, name: str) -> str | None:
        if kind == "test":
            return name if name in seen else None
        if kind == "file":
            return tracked(name)
        if f"docs/specs/done/{name}.md" in files:
            return f"docs/specs/done/{name}.md"
        stem = next((f for f in files if Path(f).stem == name), None)
        return tracked(name) or stem or (f"merge {merges[name]}" if name in merges else None)
    return exists


def default_lessons(root: Path) -> Path:
    sys.path.insert(0, str(HERE))  # `python3 -I` leaves it off; role_data sits beside this file once deployed
    import role_data
    return role_data.main_work(root) / "coordinator-now.md"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], allow_abbrev=False)
    ap.add_argument("--lessons", help="default: <main tree>/.work/coordinator-now.md")
    ap.add_argument("--log-file", help=f"default: <root>/{LOG.as_posix()}")
    ap.add_argument("--root", default=str(ROOT))
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--log", action="store_true")
    ap.add_argument("--took", default="", help="<lesson>:<row id>,... (with --log)")
    a = ap.parse_args(argv)
    root = Path(a.root)
    path = Path(a.lessons) if a.lessons else default_lessons(root)
    if not path.is_file():
        print(f"guard-debt: no lessons file at {path}", file=sys.stderr)
        return 2
    log_path = Path(a.log_file) if a.log_file else root / LOG
    log_text = log_path.read_text(encoding="utf-8") if log_path.is_file() else ""
    lessons = parse(path.read_text(encoding="utf-8"))
    if lessons is None:
        print(f"guard-debt: {path}: no `## N.` lesson blocks and no `## Rules` section", file=sys.stderr)
        return 2
    try:
        queries = {q for x in lessons for q in names(x["guard"])}
        rows = classify_all(lessons, git_exists(root, queries))
        if a.check:
            code, out = check(rows, log_text)
            print("\n".join(out))
            return code
        if a.log:
            line = log_line(rows, log_text, [t for t in a.took.split(",") if t],
                            datetime.now().strftime("%Y-%m-%d %H:%M"))
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with open(log_path, "a", encoding="utf-8", newline="\n") as f:
                f.write(("" if log_text else LOG_HEAD) + line + "\n")
            print(line)
            return 0
    except (ValueError, OSError) as e:
        print(f"guard-debt: {e}", file=sys.stderr)
        return 2
    print("\n".join(report(rows, log_text)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
