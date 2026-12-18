"""The text a merge rewrites or keeps, for `integrate.py` (which stays under 400 lines). Pure: text in, text out.

- **Decision tokens:** a batch writes `DNEW-<branch>` (`DNEW-<branch>-2` its second) as its decision's number and in
  each citation; the merge gives each, in DECISIONS' order, main's next number in every file the branch changes and in
  its report (`token_numbers`, `numbered`). Why: two batches built side by side both took "the next number" by hand,
  and the second clashed at its merge. `unrowed`: a token cited with no row of its own; `hand_numbered`: the numbers
  a branch wrote by hand.
- **DECISIONS rows at the table's end:** two batches that both add rows there conflict at every merge; `union_rows`
  keeps both sides, main's first.
- **A conflict the merge settles itself:** `SETTLED` maps each such file to its settle, `(root, main, base,
  branch)` in, the text or None out (`DECISIONS.md`: `dec_union`). One table for `integrate.py`'s merge,
  `merge_vault.merged_tree` and `ready_check.py`'s `conflicts`: a check before the merge settles what it does;
  a project with another self-settling file adds its row here.
- **BACKLOG and HANDOVER rows:** a merged batch's rows leave and the `#` column is 1..n again, the build position
  `order.py check` wants (`renumber`); the branch's new rows survive a BACKLOG conflict (`backlog_after`); each
  dropped row is kept word for word in an archive (`archived`); HANDOVER's oldest "Built so far" rows move out under
  its size budget (`shelved`).
- **A spec still built stays open:** a spec a BACKLOG row or an inbox note still names is not moved to `done/`
  (`still_built`). Why: a spec went to `done/` with two of its parts still to build.
- **The report:** a batch's report as one `##` part of the merged reports (`report_part`); its HANDOVER row
  (`take_row`, `with_built`).
"""
import glob
import os
import re
import subprocess
import tempfile
from collections import Counter

DEC = "docs/DECISIONS.md"

DNEW = re.compile(r"\bDNEW-\w(?:[\w.-]*\w)?")
DNEW_ROW = re.compile(r"^\| (DNEW-\w(?:[\w.-]*\w)?) \|", re.M)
DEC_ROW = re.compile(r"^\| (\d+) \|", re.M)  # a numbered decision's row
HUNK = re.compile(r"^<{7} [^\n]*\n(.*?)^\|{7} [^\n]*\n(.*?)^={7}\r?\n(.*?)^>{7} [^\n]*\n", re.M | re.S)  # --diff3's
BACKLOG_ROW = re.compile(r"^\| (\d+) \| `([^`]+)`")
BUILT_ROW = re.compile(r"^\| `[^`]+` \| [^|]+ \|\r?$")  # a "Built so far" row of HANDOVER section 1


def token_numbers(dec: str) -> dict:
    """{token: number} of DECISIONS text `dec`: each token's row, in the file's order, after its highest number."""
    top, out = max((int(x) for x in DEC_ROW.findall(dec)), default=0), {}
    for t in DNEW_ROW.findall(dec):
        out.setdefault(t, top + len(out) + 1)
    return out


def hand_numbered(fork: str, head: str) -> list[str]:
    """The numbers of the DECISIONS rows `head`'s text adds over its fork from main's, `fork`: a number new to it, or
    one more row on a number it has (a clash). A batch writes `| DNEW-<branch> |`; its merge numbers it."""
    return sorted((Counter(DEC_ROW.findall(head)) - Counter(DEC_ROW.findall(fork))).elements(), key=int)


def union_rows(merged: str) -> str | None:
    """`git merge-file -p --diff3` text `merged` with each conflict as both its sides, ours (main's) first, when its
    base part is empty and every line of both is a table row (two batches' rows at one place: the table's end). None
    when it holds no conflict, or one of another kind: the integrator resolves that."""
    hunks = list(HUNK.finditer(merged))
    if not hunks or any(m[2] or not all(l.startswith("|") for l in (m[1] + m[3]).splitlines()) for m in hunks):
        return None
    out = HUNK.sub(lambda m: m[1] + m[3], merged)
    return None if re.search(r"^<{7} ", out, re.M) else out


def merge3(root, path: str, *revs: str) -> tuple[str | None, list[str]]:
    """`git merge-file -p --diff3` of `path` at (main, base, branch) in `root` (None: no conflict, or it failed), and
    the three texts."""
    texts = []
    with tempfile.TemporaryDirectory() as tmp:
        for k, rev in enumerate(revs):
            got = subprocess.run(["git", "-C", str(root), "show", f"{rev}:{path}"], capture_output=True, timeout=60)
            texts.append(got.stdout.decode("utf-8", "replace"))
            with open(os.path.join(tmp, str(k)), "wb") as f:
                f.write(got.stdout)
        got = subprocess.run(["git", "merge-file", "-p", "--diff3", "0", "1", "2"], cwd=tmp, capture_output=True, timeout=60)
    return (got.stdout.decode("utf-8", "replace") if 0 < got.returncode < 128 else None), texts


def dec_union(root, *revs: str) -> str | None:
    """DECISIONS of (main, base, branch) in `root` with both sides' rows when both only add rows at one place
    (`union_rows`); None otherwise. One function for integrate.py's merge and a check that runs before it."""
    merged, _ = merge3(root, DEC, *revs)
    return None if merged is None else union_rows(merged)


SETTLED = {DEC: dec_union}  # a conflict the merge settles itself: `(root, main, base, branch)` -> its text or None


def numbered(s: str, numbers: dict) -> str:
    """`s` with each whole token of `numbers` as its number: one token never matches inside a longer one."""
    return DNEW.sub(lambda m: str(numbers.get(m.group(0), m.group(0))), s)


def unrowed(dec: str, texts: dict) -> tuple[str, str] | None:
    """The first `(token, where)` of `texts` ({where: text}) with no row in DECISIONS text `dec`; None when none."""
    rows = set(DNEW_ROW.findall(dec))
    return next(((t, w) for w, s in texts.items() for t in sorted(set(DNEW.findall(s)) - rows)), None)


def number_folder(folder: str, numbers: dict) -> None:
    """Each `.md` under `folder` with its tokens numbered, in place, its line endings kept."""
    for d, _, names in os.walk(folder) if numbers else ():
        for p in (os.path.join(d, n) for n in names if n.endswith(".md")):
            with open(p, encoding="utf-8", newline="") as f:
                text = f.read()
            if DNEW.search(text):
                with open(p, "w", encoding="utf-8", newline="") as f:
                    f.write(numbered(text, numbers))


def still_built(spec: str, rows: list, inbox: str) -> str | None:
    """Where a row still builds `spec` (`docs/specs/<id>.md`): a BACKLOG row left after the merge (`rows`: `(#, id,
    line)`), else a line of `<inbox>/*.md` (`.work/inbox`); None when none does."""
    for n, i, line in rows:
        if spec in line:
            return f"BACKLOG #{n} `{i}`"
    for p in sorted(glob.glob(os.path.join(inbox, "*.md"))):
        with open(p, encoding="utf-8", errors="replace") as f:
            for k, line in enumerate(f.read().split("\n"), 1):
                if spec in line:
                    return f".work/inbox/{os.path.basename(p)}:{k}"
    return None


def renumber(s: str, drop) -> str:
    """`s` with each table row `| <n> | `<id>` ..` of `drop` out and each table's `#` column 1..n again."""
    out, n, prev = [], 0, False
    for line in s.split("\n"):
        m = BACKLOG_ROW.match(line)
        if m:
            if m.group(2) in drop:
                continue
            n = n + 1 if prev else 1
            line = f"| {n} |" + line[line.index("|", 2) + 1:]
            prev = True
        else:
            prev = False
        out.append(line)
    return "\n".join(out)


def backlog_after(merged: str, drop, theirs: str | None = None, base: str = "") -> str:
    """The merged BACKLOG with each row of `drop` out, renumbered. `theirs`: the branch's BACKLOG when the file was in
    conflict and main's side was kept: its rows that neither main (`base`) nor the merge holds go back in after the
    last row, in the branch's order."""
    lines = merged.split("\n")
    if theirs is not None:
        have = {m.group(2) for m in map(BACKLOG_ROW.match, lines + base.split("\n")) if m} | set(drop)
        back = [l for l in theirs.split("\n") if (m := BACKLOG_ROW.match(l)) and m.group(2) not in have]
        last = max((k for k, l in enumerate(lines) if BACKLOG_ROW.match(l)), default=len(lines) - 1)
        lines[last + 1:last + 1] = back
    return renumber("\n".join(lines), drop)


def archived(text: str, rows: list[str], day: str, head: list[str]) -> str:
    """The archive `text` with each of `rows` it lacks under `## <day>`, after that section's last table line; a new
    day's section (`head`: the BACKLOG's table head) goes on top. A resumed merge appends nothing twice."""
    lines = text.split("\n")
    new = [r for r in rows if r not in lines]
    if not new:
        return text
    if f"## {day}" in lines:
        at = lines.index(f"## {day}")
        end = next((k for k in range(at + 1, len(lines)) if lines[k].startswith("## ")), len(lines))
        last = max((k for k in range(at, end) if lines[k].startswith("|")), default=None)
        if last is None:
            lines[at + 1:at + 1] = ["", *head, *new]
        else:
            lines[last + 1:last + 1] = new
    else:
        top = next((k for k, l in enumerate(lines) if l.startswith("## ")), len(lines))
        lines[top:top] = [f"## {day}", "", *head, *new, ""]
    return "\n".join(lines)


def report_part(rep: str, i: str) -> str:
    """The report as one `## ` part of the merged reports: a first `#`/`##` heading naming `i` is its title, else
    `## <i>` goes on top; the inner headings go down so the highest is `###`, so a batch's `## Tests` never repeats
    another part's heading (the vault refuses a `##` heading twice in one doc). A heading in a fence is text."""
    ls, fenced, heads = rep.split("\n"), False, []
    for k, l in enumerate(ls):
        fenced ^= l.lstrip().startswith("```")
        if not fenced and (m := re.match(r"(#{1,6}) \S", l)):
            heads.append((k, len(m.group(1))))
    title = heads.pop(0) if heads and heads[0][1] <= 2 and i in ls[heads[0][0]] else None
    top = f"## {ls[title[0]].lstrip('#').strip()}" if title else f"## {i}"
    down = max(0, 3 - min((n for _, n in heads), default=3))
    for k, n in heads:
        ls[k] = "#" * min(6, n + down) + ls[k][n:]
    body = [l for k, l in enumerate(ls) if not title or k != title[0]]
    return "\n".join([top, ""] + body).replace("\n\n\n", "\n\n").strip()


def take_row(i: str, rows: list[str], lines: list[str]) -> list[str]:
    """The one HANDOVER row of `i` (`cause.handover_rows`' rows and the lines holding them): a labelled or wrapped
    row wins over a bare line naming the id first; its id goes into backticks."""
    take = ([r for r, l in zip(rows, lines) if r != l] or rows)[:1]
    return [re.sub(r"^\| `?" + re.escape(i) + r"`? \|", lambda m: f"| `{i}` |", r) for r in take]


def with_built(s: str, rows: list[str]) -> str:
    """HANDOVER text `s` with each of `rows` it lacks after the last table line of section 1 (`## 1.`)."""
    lines = s.split("\n")
    h = next((k for k, l in enumerate(lines) if l.startswith("## 1.")), None)
    new = [r for r in rows if r not in lines]
    if h is None or not new:
        return s
    end = next((k for k in range(h + 1, len(lines)) if lines[k].startswith("## ")), len(lines))
    last = max((k for k in range(h, end) if lines[k].startswith("|")), default=end - 1)
    lines[last + 1:last + 1] = new
    return "\n".join(lines)


def shelved(s: str, keep: list[str], limit: int) -> tuple[str, list[str]]:
    """HANDOVER `s` with its oldest "Built so far" rows out, the first first, while it is over `limit` bytes (UTF-8);
    a row of `keep` (this merge's own) stays. Answers the text and the rows moved, in the handover's order."""
    lines = s.split("\n")
    end = next((k for k, l in enumerate(lines) if l.startswith("## 2.")), len(lines))
    start = next((k for k, l in enumerate(lines[:end]) if l.startswith("| Batch |")), 0)
    size, moved = len(s.encode("utf-8")), []
    for k in range(start, end):
        if size <= limit:
            break
        if BUILT_ROW.match(lines[k]) and lines[k] not in keep:
            moved.append(lines[k])
            size -= len(lines[k].encode("utf-8")) + 1
            lines[k] = None
    return "\n".join(l for l in lines if l is not None), moved
