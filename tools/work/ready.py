"""A batch READY FOR REVIEW that no reviewer took, read from the main tree's `.work/<batch>/` and the coordinator's
children, for `coord-watch.py` (`WATCH[ready-<batch>]`).

A batch is READY when its newest report (`report.md` < `report-2.md` < ...) has a line of its own starting `READY FOR
REVIEW` (the lane's reply line; the last final one, `ready_line`: a `head=SHA` draft is none), is READY_MIN to
READY_H old, no review is of its head (any round's verdict `head=` or `Reviewed:` line holds the line's, `reviewed`,
`covers`; with no head on either, no `review*.md` is as new), the batch is not done (`done`: its `head=` or branch in
main, or a `CLOSED <batch>` line in its report), and no reviewer of the batch is live (a child titled `Review
<batch>`, `Delta review <batch>` or `Re-review <batch>`, busy, parked on a live gate, or idle on its own background
shell, `shelled`). A newest report with no such line is named,
`ready-shape-<batch>`, for SHAPE_MIN from READY_MIN old, unless the batch is in main (`in_main`), a reviewer of it is
live, or a live child wrote or read its report (a draft its lane still writes). Asked on every run: once such a quiet
is first seen gone, the SHAPE_MIN start then (`<work>/watch/ready-quiet.json`). `unrouted`: a review's verdict no
ledger line routed (`WATCH[unrouted-<batch>]`); `causeless`: a READY report whose merge `integrate.py` would refuse
`NO CAUSE` (`WATCH[cause-<batch>]`); `refused`: one it would refuse for its Try or HANDOVER row, or whose `base=` is
not its merge-base with main (`WATCH[ready-try-<batch>]`, `WATCH[ready-base-<batch>]`).
"""
from __future__ import annotations

import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import importlib.util
import json
import re
import sqlite3
import subprocess
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # `-I` leaves it off
import role_data  # noqa: E402  (pi's sessions beside opencode's: `connect`)

HERE = Path(__file__).resolve().parent
READY_MIN = 15    # a READY lane with no reviewer after this is raised
READY_H = 24      # an older report is no live batch's (most batch folders of `.work` are merged ones)
SHAPE_MIN = 15    # an unknown report shape shows for one span of the watchdog's lines (3 runs of 5 min)
QUIET = Path("watch") / "ready-quiet.json"  # {batch: 0 seen quiet, else the time its quiet was first seen gone}
LEDGER_FILE = "coordinator-log.md"  # the coordinator's log in `.work`: `YYYY-MM-DD hh:mm TYPE text`
REPORT = re.compile(r"\.work[\\/]+([\w.-]+)[\\/]+report(?:-\d+)?\.md")  # a batch's report, in a tool call's JSON
SAID = re.compile(r"^[\s>*`_-]*READY FOR REVIEW\b.*$", re.M)
UNROUTED_MIN = 10  # a review's verdict no ledger line names after this is raised
# `Verdict: **CHANGES NEEDED`: stars after the word too; a bare `CHANGES <id> <n>`, the reviewer brief's line
VERDICT = re.compile(r"^[\s>*`_#-]*(?:Verdict:\s*[*_]*)?"
                     r"(CHANGES NEEDED|CHANGES|READY TO MERGE|GREEN WITH NOTES|GATE PENDING)\b.*$", re.M)
DRAFT = re.compile(r"\bhead=(?!`?[0-9a-f]{7,40}\b)|\b(?:line|verdict) (?:follows|to follow)\b|\bpending the gates?\b",
                   re.I)  # not final yet
SHA = re.compile(r"\bhead=([0-9a-f]{7,40})\b")  # a READY or verdict line's sha
LINE1 = re.compile(VERDICT.pattern.replace("|GATE PENDING)", "|GATE PENDING|GREEN)"))  # a review's line 1 (`first`)
REVIEWED = re.compile(r"^[\s>*_-]*Reviewed:.*?\bhead[ =]`?([0-9a-f]{7,40})\b", re.M)  # `Reviewed: base `b`, head `h``
LEDGER = re.compile(r"^(?:- )?(\d{4}-\d\d-\d\d \d\d:\d\d) (.*)$", re.M)
REVIEWER = re.compile(r"^\s*(?:delta\s+|re-)?review\b", re.I)  # `Review [<n>] <b>`, `Delta review <b>`, `Re-review <b>`
JOB_MIN = 240  # a running shell `job` row older than this is a lost one (one seen 1584 min old)


def _news_pins():
    """`news_pins.py`, beside this file: `ROUND_EXT`, the round-suffix rule `in_main` shares with its `merged_ids`."""
    spec = importlib.util.spec_from_file_location("news_pins", HERE / "news_pins.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _cause():
    """`cause.py`, beside this file in a deployed tree: the `From:` line, its refs, and (when it has them) the
    newest report's cause and the spec at a head, as `integrate.py` reads them."""
    spec = importlib.util.spec_from_file_location("cause", HERE / "cause.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _vault():
    """`merge_vault.py`, beside this file (it imports `merge_text` from there): integrate.py's VAULT MISS for a watch."""
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import merge_vault  # noqa: PLC0415
    return merge_vault


def report_cause(batch: str, main: Path) -> list[str]:
    """`cause.report_cause` when `cause.py` has it; else the refs of the `From:` line of the newest report
    (`report*.md`, the last written first) that has any, else of `.work/<batch>/brief.md`."""
    c = _cause()
    if hasattr(c, "report_cause"):
        return c.report_cause(batch, main)
    d = Path(main) / ".work" / batch
    for f in sorted(d.glob("report*.md"), key=lambda f: f.stat().st_mtime, reverse=True) + [d / "brief.md"]:
        line = c.FROM_LINE.search(f.read_bytes().decode("utf-8", "replace")) if f.is_file() else None
        if line and (refs := c.refs_of(line.group(1))):
            return refs
    return []


def spec_at(batch: str, rev: str, git) -> bool:
    """`docs/specs/[done/]<batch>.md` is in `rev`'s tree (`git(*args, check=False)`), as `integrate.py` checks."""
    c = _cause()
    if hasattr(c, "spec_at"):
        return c.spec_at(batch, rev, git)
    return any(git("cat-file", "-e", f"{rev}:docs/specs/{d}{batch}.md", check=False).returncode == 0
               for d in ("done/", ""))


def newest(folder: Path, stem: str) -> Path | None:
    """`<stem>.md` or its highest `<stem>-<n>.md`."""
    got = [(int(m[1] or 1), p) for p in folder.glob(f"{stem}*.md")
           if (m := re.fullmatch(rf"{stem}(?:-(\d+))?\.md", p.name))]
    return max(got)[1] if got else None


def ready_line(text: str):
    """The READY line: the last final one (a round appends its own; the first may be round 1's head), a draft
    (`DRAFT`: `head=SHA`) none."""
    return next((m for m in reversed(list(SAID.finditer(text))) if not DRAFT.search(m[0])), None)


def reviewing(batch: str, live: list[str]) -> bool:
    """A live child's title is a reviewer's of `batch`: `Review <batch>`, the batch a whole token (not `feat-ab`)."""
    return named(batch, [t for t in live if REVIEWER.match(t)])


def live(kids: list[tuple], parked: set[str]) -> list[str]:
    """The titles of the children (`coord-beat.children` rows) that run: busy, or parked on a live gate."""
    return [title for sid, title, _, busy, _ in kids if busy or sid in parked]


def live_ids(kids: list[tuple], parked: set[str]) -> list[str]:
    return [sid for sid, _, _, busy, _ in kids if busy or sid in parked]


def named(batch: str, texts) -> bool:
    """`batch` a whole token (not `feat-ab`) of one of `texts`."""
    return any(re.search(rf"(?<![\w-]){re.escape(batch)}(?![\w-])", t, re.I) for t in texts)


def unrouted(work: Path, now: float, merged, ledger: str = LEDGER_FILE) -> list[str]:
    """The `WATCH[unrouted-...]` lines: a batch's newest review holds a verdict line, is UNROUTED_MIN to READY_H old,
    the lane did not answer it (no report is as new, or the newest one's READY line is of a head the verdict covers,
    `covers`: a rewrite), its `head=` (else its branch) is not in main, and no line of the coordinator's log
    (`<work>/<ledger>`) stamped in the review's minute or later names the batch. The review's mtime is the verdict's
    time: a review re-saved after it was routed alarms again. A verdict line not final yet (`DRAFT`: a `head=` no sha;
    `... line follows ...`; `pending the gate`) is skipped, and the line `judged` picks counts (a review appends
    rounds)."""
    try:
        ledger = [(time.mktime(time.strptime(m[1], "%Y-%m-%d %H:%M")), m[2])
                  for m in LEDGER.finditer((work / ledger).read_text(encoding="utf-8", errors="replace"))]
    except OSError:
        ledger = []
    out = []
    for folder in sorted({p.parent for p in work.glob("*/review*.md")}):
        review, batch = newest(folder, "review"), folder.name
        try:
            t = review.stat().st_mtime if review else 0
            if not UNROUTED_MIN <= (now - t) / 60 <= READY_H * 60:
                continue
            said = judged(review.read_text(encoding="utf-8", errors="replace"))  # a draft on top hides no final line
            report = newest(folder, "report")
            if report and any(p.stat().st_mtime >= t for p in folder.glob("report*.md")):
                ready = ready_line(report.read_text(encoding="utf-8", errors="replace"))
                if not said or not covers(work.parent, ready[0] if ready else "", said[0]):
                    continue
        except OSError:
            continue
        if not said or done(batch, said[0], merged):
            continue
        if any(at >= t - t % 60 and named(batch, [text]) for at, text in ledger):
            continue
        out.append(f"WATCH[unrouted-{batch}]: {review} says {said[1]} {int((now - t) / 60)} min ago and no log line "
                   f"names {batch} since: route it (the fix brief to its lane, or the merge), then log it")
    return out


def reports(db: Path, sids: list[str]) -> dict[str, str]:
    """{id: the batches whose `.work/<batch>/report*.md` that child wrote or read in a tool call, one per line}: its
    lane or a reviewer. {} when the opencode db can't say."""
    if not sids or not role_data.have_db(db):
        return {}
    try:
        con = role_data.connect(db, timeout=2)
        ask = ("select json_extract(data, '$.state.input') from session_part where session_id = ? and type = 'tool' "
               "and data like '%report%'")  # the call's input: an output that prints a report's path touches none
        try:
            got = {sid: {m[1] for (d,) in con.execute(ask, (sid,)) for m in REPORT.finditer(d or "")} for sid in sids}
        finally:
            con.close()
    except sqlite3.Error:
        return {}
    return {sid: "\n".join(sorted(names)) for sid, names in got.items()}


def shelled(db: Path, sids: list[str], now_ms: float | None = None) -> set[str]:
    """The children of `sids` idle on a background shell of their own (a reviewer waiting on its suites read as
    ended): a `running` shell row in the OpenCode db's `job` table, which holds live jobs only (a session part's
    `running` stays after its shell ends), or a pi session's (`version = 'pi'`) running shell tool part, younger
    than JOB_MIN."""
    if not sids or not role_data.have_db(db):
        return set()
    since = (time.time() * 1000 if now_ms is None else now_ms) - JOB_MIN * 60_000
    marks, out = ",".join("?" * len(sids)), set()
    try:
        con = role_data.connect(db, timeout=2)
    except (sqlite3.Error, SystemExit):
        return set()
    try:
        try:
            out |= {sid for (sid,) in con.execute(
                f"select session_id from job where kind = 'shell' and status = 'running' and time_created >= ? and "
                f"session_id in ({marks})", (since, *sids))}
        except sqlite3.Error:
            pass
        try:
            out |= {sid for (sid,) in con.execute(
                f"select distinct p.session_id from session_part p join session_v2 s on s.id = p.session_id "
                f"where s.version = 'pi' and p.type = 'tool' and p.time_created >= ? "
                f"and json_extract(p.data, '$.name') in ('bash', 'shell') "
                f"and json_extract(p.data, '$.state.status') = 'running' "
                f"and (s.time_idle is null or p.time_created >= s.time_idle) "
                f"and p.session_id in ({marks})", (since, *sids))}
        except sqlite3.Error:
            pass
    finally:
        con.close()
    return out


def in_main(repo: Path, rev: str) -> bool:
    """`rev` (a sha, or a batch's `refs/heads/<batch>`) is in main. A deleted branch is, when main's log names its
    batch merged: `integrate.py`'s `Merge <branch>: <ids>.` (a round's `<batch>-r<n>` or review's `-rev<n>` branch
    too) or `Log the <batch> merge.`
    (git's own `Merge branch '<batch>'` is a half merge: no). Its limit: a batch re-opened under the same id on a branch of another name reads as merged."""
    git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, timeout=30)
    try:
        if git("merge-base", "--is-ancestor", rev, "main").returncode == 0:
            return True
        batch = rev.removeprefix("refs/heads/")
        if batch == rev or git("rev-parse", "--verify", "-q", rev).returncode == 0:
            return False  # a sha not in main, or a live branch with a commit of its own
        b = batch.replace(".", r"\.")
        return bool(git("log", "main", "-E", f"--grep=^(Log the {b} merge\\.|Merge ([^:]*, )?{b}({_news_pins().ROUND_EXT})*[:,])",
                        "-n", "1", "--format=%h").stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return False


def covers(repo: Path, said: str, verdict: str) -> bool | None:
    """The verdict line `verdict` is a review of the READY line `said`: its `head=` is the line's or holds it (a merge
    of main after the READY line); None when either names no head or git cannot say."""
    ready, seen = (SHA.search(s) for s in (said, verdict))
    if not (ready and seen):
        return None
    if seen[1].startswith(ready[1]) or ready[1].startswith(seen[1]):
        return True
    try:
        rc = subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", ready[1], seen[1]],
                            capture_output=True, timeout=30).returncode
    except (OSError, subprocess.SubprocessError):
        return None
    return {0: True, 1: False}.get(rc)


def judged(text: str):
    """The verdict line a review is judged by (`unrouted`, `lines`): of its final lines
    (`VERDICT`, not `DRAFT`), a last `CHANGES` one; else the last carrying a sha; else the last; None without one. The
    reviewer brief puts `READY TO MERGE <id> head=<sha>` on line 1 over a sha-less `Verdict: GREEN WITH NOTES`: the
    last line alone loses the sha; a review appends rounds, so a bare `CHANGES <id> <n>` after a READY TO MERGE
    answers it."""
    said = [m for m in VERDICT.finditer(text) if not DRAFT.search(m[0])]
    if not said or said[-1][1].startswith("CHANGES"):
        return said[-1] if said else None
    return next((m for m in reversed(said) if SHA.search(m[0])), said[-1])


def first(text: str):
    """The review's verdict by its first line (the reviewer brief puts the verdict line there) when that is a final one
    (`LINE1`: a bare `GREEN <id>` too), else `judged`: a review that puts round 2's verdict on top of round 1's
    CHANGES NEEDED is judged by round 2. A sha-less line 1 over a judged line with a sha is round 1 of a review that
    appends rounds: `judged`."""
    m, j = LINE1.match(next((ln for ln in text.splitlines() if ln.strip()), "")), judged(text)
    return m if m and not DRAFT.search(m[0]) and (SHA.search(m[0]) or not j or not SHA.search(j[0])) else j


def reviewed(repo: Path, said: str, text: str) -> bool:
    """Any final verdict or `Reviewed:` line of the review `text` covers the READY line `said` (`covers`), or the text
    names its head's sha (a prefix either way: `Head reviewed `e0518586``, a review with no verdict sha raised
    `ready-` while it stood): a review of that head happened, whichever round says it."""
    found = ([m[0] for m in VERDICT.finditer(text) if not DRAFT.search(m[0])]
             + [f"head={m[1]}" for m in REVIEWED.finditer(text)])
    head = SHA.search(said)
    return any(covers(repo, said, line) for line in found if SHA.search(line)) or bool(head) and any(
        head[1].startswith(h) or h.startswith(head[1]) for h in re.findall(r"\b[0-9a-f]{7,40}\b", text))


def done(batch: str, said: str, merged, text: str = "") -> bool:
    """The batch is merged: the `head=` of its verdict or READY line `said` is in main, or its branch is (`in_main`);
    or closed: its report `text` has a line `CLOSED <batch>` (the coordinator's, for a batch dropped unmerged)."""
    if re.search(rf"(?m)^[\s>*`_-]*CLOSED {re.escape(batch)}(?![\w-])", text):
        return True
    head = SHA.search(said)
    return bool(head and merged(head[1])) or merged(f"refs/heads/{batch}")


def causeless(work: Path, now: float, merged) -> list[str]:
    """The `WATCH[cause-...]` lines: from its READY line on (no READY_MIN), a batch's newest report up to READY_H old
    whose merge `integrate.py` would refuse `NO CAUSE`: no `docs/specs/[done/]<batch>.md` at the line's `head=` (else
    its branch) and no `report_cause`; quiet once merged (`merged`, as `lines`)."""
    c, out = _cause(), []  # outside the try: a missing cause.py fails the run, never reads as no alarm
    for folder in sorted({p.parent for p in work.glob("*/report*.md")}):
        report, batch = newest(folder, "report"), folder.name
        if not report:  # only another name under the glob (`report-draft.md`): no batch report there
            continue
        try:
            if not 0 <= now - report.stat().st_mtime <= READY_H * 3600:
                continue
            text = c.read(report)
        except OSError:
            continue
        said = ready_line(text)
        if not said or report_cause(batch, work.parent):
            continue
        head = re.search(r"\bhead=([0-9a-f]{7,40})\b", said[0])
        rev = head[1] if head else f"refs/heads/{batch}"
        try:  # integrate.py's own check, on the READY line's head
            if spec_at(batch, rev, lambda *a, check: subprocess.run(["git", "-C", str(work.parent), *a],
                                                                    capture_output=True, timeout=30)):
                continue
        except (OSError, subprocess.SubprocessError):
            pass
        if done(batch, said[0], merged, text):
            continue
        line = c.FROM_LINE.search(text)
        out.append(f"WATCH[cause-{batch}]: {report} is READY and its merge would say NO CAUSE: no docs/specs/{batch}.md at "
                   f"{rev[:12]}, and {'its From: line names' if line else 'no From: line names'} no ref integrate.py "
                   "takes (a `batch-id`, a `docs/...md` path, a red test, the owner's dated quote; `cause.REF`, not an "
                   "absolute path): have its lane fix the line")
    return out


def refused(work: Path, now: float, merged) -> list[str]:
    """From its READY line on, as `causeless`: a batch's newest report up to READY_H old that integrate.py would refuse,
    `WATCH[ready-try-<batch>]`: its Try (`cause.try_refusal`) or no HANDOVER row, no `Row: none` and a BACKLOG row
    (integrate.py's `NO HANDOVER ROW`), or a `VAULT MISS` of main merged with its head (`merge_vault.watch_refusal`,
    one build a run); `WATCH[ready-base-<batch>]`: its `base=` is not `git merge-base <head> main`, so the review's
    diff from it holds main's merged commits. A batch in main says nothing (`done`)."""
    c, merged, out = _cause(), merged or (lambda rev: False), []
    vault, state = _vault(), {"built": 0, "dirty": False, "cache": None, "docs": None}
    git = lambda *a: subprocess.run(["git", "-C", str(work.parent), *a], capture_output=True, text=True,
                                    encoding="utf-8", errors="replace", timeout=30)
    for folder in sorted({p.parent for p in work.glob("*/report*.md")}):
        report, batch = newest(folder, "report"), folder.name
        if not report:  # only another name under the glob (`report-draft.md`): no batch report there
            continue
        try:
            if not 0 <= now - report.stat().st_mtime <= READY_H * 3600:
                continue
            text = c.read(report)
        except OSError:
            continue
        said = ready_line(text)
        if not said or done(batch, said[0], merged, text):
            continue
        head, base = (re.search(rf"\b{k}=([0-9a-f]{{7,40}})\b", said[0]) for k in ("head", "base"))
        rev = head[1] if head else f"refs/heads/{batch}"
        try:
            why = c.try_refusal(text)
            if not why and not c.handover_rows(text, batch)[0] and not c.row_none(batch, work.parent) and any(
                    re.search(r"(?m)^\| \d+ \| `" + re.escape(batch) + "`", git("show", f"{r}:docs/BACKLOG.md").stdout)
                    for r in ("main", rev)):
                why = "NO HANDOVER ROW: no `| `<batch>` |` line, no `Row: none` on top, and BACKLOG has its row"
            if not why:
                why = vault.watch_refusal(work, rev, git, state)
            fork = git("merge-base", rev, "main").stdout.strip() if base else ""
            real = fork and not fork.startswith(base[1]) and git("rev-parse", "-q", "--verify", f"{base[1]}^{{commit}}")
            fork = fork if real and real.stdout.strip() else ""  # a base= that is no commit here is a typo, not stale
        except (OSError, subprocess.SubprocessError):
            continue
        if why:
            out.append(f"WATCH[ready-try-{batch}]: {report} is READY and integrate.py would refuse it: {why[:200]}; "
                       f"have its lane fix the report (`flow.py ready-check {batch}`)")
        if fork:
            out.append(f"WATCH[ready-base-{batch}]: {report}'s READY line says base={base[1]}, but `git merge-base "
                       f"{rev} main` is {fork[:9]}: the review's diff from base= holds main's merged commits; have its "
                       "lane put the merge-base in the line")
    vault.save_watch(work, state)
    return out


def lines(work: Path, now: float, titles: list[str], merged, touched=lambda: [], sure=True) -> list[str]:
    """The `WATCH[ready-...]` lines. `titles`: the live children's (`live`); `merged(rev)`: the sha or branch
    (`refs/heads/<batch>`) is in main (`in_main`); `touched()`: the batches whose report a live child wrote or read
    (`reports`), asked once, only for a report with no READY line. `sure`: the children were read (a run with none, no
    `--parent` or a db error, would see every quiet as gone); a run that is not keeps a seen quiet."""
    c, out, texts, state = _cause(), [], None, {}  # outside the try: a missing cause.py fails, never mutes every alarm
    try:
        was = json.loads((work / QUIET).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        was = {}
    was = was if isinstance(was, dict) else {}  # a torn or foreign file never crashes the watch run before its beat
    for folder in sorted({p.parent for p in work.glob("*/report*.md")}):
        report = newest(folder, "report")
        try:
            t = report.stat().st_mtime if report else 0
            age = (now - t) / 60
            if not READY_MIN <= age <= READY_H * 60:
                continue
            said = None if (hole := c.placeholder(text := c.read(report))) else ready_line(text)  # unfinished: no line
            review = newest(folder, "review")
            review_text = c.read(review) if review else ""
            # any round's line of this head (`reviewed`), else the judged line (`judged`): its sha, else the last
            # `Reviewed:` line's
            verdict = judged(review_text)
            r = max(REVIEWED.finditer(review_text), key=lambda m: m.start(), default=None)
            seen = reviewed(work.parent, said[0] if said else "", review_text) or covers(
                work.parent, said[0] if said else "", verdict[0] + (f" head={r[1]}" if r else "") if verdict else "")
            if seen or (seen is None and any(p.stat().st_mtime >= t for p in folder.glob("review*.md"))):
                continue
        except OSError:
            continue
        batch = folder.name
        if not said:  # merged: done; in review, or its lane still writes it (a draft): not stuck; asked every run
            if done(batch, "", merged, text):
                continue
            texts = list(touched()) if texts is None else texts
            if reviewing(batch, titles) or named(batch, texts) or (not sure and was.get(batch) == 0):
                state[batch] = 0
                continue
            gone = state[batch] = now if was.get(batch) == 0 else was.get(batch, 0)
            if now - max(t + READY_MIN * 60, gone) < SHAPE_MIN * 60:
                why = (f"holds `{hole}`" if hole and ready_line(text)
                       else "has no line of its own starting `READY FOR REVIEW`")
                out.append(f"WATCH[ready-shape-{batch}]: unknown report shape: {report} {why}, its lane ended; read "
                           "it, spawn its reviewer if it is ready")
            continue
        if done(batch, said[0], merged, text) or reviewing(batch, titles):
            continue
        out.append(f"WATCH[ready-{batch}]: {batch} READY FOR REVIEW {int(age)} min ago ({report}), no review since "
                   f"and no reviewer running: `tools/work/flow.py prompt review {batch}`")
    if state != was:
        try:
            (work / QUIET).parent.mkdir(parents=True, exist_ok=True)
            (work / QUIET).write_text(json.dumps(state), encoding="utf-8")
        except OSError:
            pass  # unsaved: a session's end reads as no quiet seen, the report's own window
    return out
