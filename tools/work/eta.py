"""An estimate from measured times, in hours, never a guess ("2-3 days" for 13 rows where 3 merges an hour were
measured). Read-only.

    python3 -I -X utf8 tools/work/eta.py <id> [<id> ...] [--sessions <n>] [--last <n>] [--repo <dir>] [--work <dir>]

The sample is the newest `--last` (36) merges of `git log --first-parent --merges main`, pulls left out (a subject
that starts `Merge remote-tracking branch` or `Merge origin/main`). A lane is its branch's oldest commit
(`<merge>^1..<merge>^2`) to its merge. The estimate is the first lane (a lane's median: no merge comes before it)
plus the largest of three bounds over the rows after it, each a line with its inputs:
- **chain:** the longest `Waits on` chain among the rows given (`docs/BACKLOG.md`), a lane's median per row;
- **width:** rows x the lane's median / sessions (`--sessions`, else the busy children of `$OPENCODE_SESSION_ID`);
- **rate:** rows / the sample's merges an hour, its steps over its hours; a step over `GAP_H` is a gap, left out of
  both and named. It holds what runs one at a time (the browser locks, the integrator, the reviews, the ship).
A gate's median (`seconds` of the newest `--last` GREEN `<work>/ci/<sha8>/result.json`, newest file first) and the
pacer's line (`coord-beat.py`'s) are lines of their own, in no bound. Fewer than `MIN_MERGES`: `no estimate`, exit 1.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import importlib.util
import json
import os
import pathlib
import re
import sqlite3
import statistics
import subprocess
import time

HERE = pathlib.Path(__file__).resolve().parent
LAST = 36  # merges in the sample (the newest 12 read 7.0 an hour where 36 and 100 read 3.0)
GAP_H = 6  # a step over it is a gap, as coord-beat.py's LIVE_H: daytime stalls ran 1.5-3.7 h, absences 7.4 h and more
MIN_MERGES = 5
PULLS = ("Merge remote-tracking branch", "Merge origin/main")
WAITS = ("waits on", "waits for")  # the kit's column, the source project's
USAGE = "usage: eta.py <id> [<id> ...] [--sessions <n>] [--last <n>] [--repo <dir>] [--work <dir>]"


def tool(name, file=None):
    """A sibling tool as a module: `order.py`, `role_data.py` (the always group) or `coord-beat.py`."""
    spec = importlib.util.spec_from_file_location(name, HERE / (file or f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def git(repo, *args):
    out = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                         errors="replace", stdin=subprocess.DEVNULL)
    return out.stdout if out.returncode == 0 else ""


def merges(repo, last):
    """[(merge time, lane start)] of the newest `last` merges into `main`, newest first."""
    out = []
    fmt = "--format=" + "%x09".join(("%H", "%P", "%ct", "%s"))  # tab-separated
    for line in git(repo, "log", "--first-parent", "--merges", "main", fmt).splitlines():
        _sha, parents, at, subject = (line.split("\t", 3) + [""] * 4)[:4]
        parents = parents.split()
        if len(parents) < 2 or subject.startswith(PULLS):
            continue
        starts = [int(t) for t in git(repo, "log", "--format=%ct", f"{parents[0]}..{parents[1]}").split()]
        out.append((int(at), min(starts, default=int(at))))
        if len(out) == last:
            break
    return out


def gate_line(ci, last):
    rs = []
    for f in ci.glob("*/result.json"):
        if re.fullmatch(r"[0-9a-f]{8}", f.parent.name):  # a `<sha8>.only` folder is a part's run, not a gate
            try:
                rs.append((f.stat().st_mtime, json.loads(f.read_text(encoding="utf-8"))))
            except (OSError, ValueError):
                continue
    green = [r for _, r in sorted(rs, key=lambda x: -x[0])
             if isinstance(r, dict) and r.get("verdict") == "GREEN" and "seconds" in r][:last]
    if not green:
        return f"gate: no GREEN result in {ci}"
    m = statistics.median(r["seconds"] for r in green) / 60
    return f"gate: median {m:.0f} min over {len(green)} GREEN gates (in no bound: a lane's time holds its gates)"


def limits_line():
    """The pacer's line, as `coord-beat.py` reads it (`$PACER_PY`, else the opt-in kit's install)."""
    return "limits: " + (tool("coord_beat", "coord-beat.py").pacer() or ["no pacer.py"])[0]


def busy_children(db, parent):
    """How many of `parent`'s children are busy now (`coord-beat.py`'s `children` query); None when none can say."""
    if not parent or not tool("role_data").have_db(db):
        return None
    try:
        con = tool("role_data").connect(db)
        try:
            rows = con.execute("select time_busy, time_idle from session_v2 where parent_id = ?", (parent,)).fetchall()
        finally:
            con.close()
    except (sqlite3.Error, SystemExit):
        return None
    return sum(1 for b, idle in rows if b and (not idle or b > idle))


def chain(backlog, ids):
    """The longest `Waits on` chain among `ids`, first waited-on first; and the ids the backlog does not hold."""
    waits, names = {}, {}
    try:
        t = tool("order").Backlog(backlog) if backlog.is_file() else None
    except SystemExit:  # no Batch and Status table
        t = None
    col = next((t.col[w] for w in WAITS if w in t.col), None) if t else None
    for row in t.rows if t else []:
        c = t.cells(row) or []
        if name := t.row_id(row):
            names[name] = name
            if "#" in t.col and len(c) > t.col["#"]:
                names[c[t.col["#"]]] = name  # a row given by its number is its name
            waits[name] = tool("order").TICK.findall(c[col]) if col is not None and len(c) > col else []
    unknown = [i for i in ids if i not in names]
    ids = [names.get(i, i) for i in ids]
    best = {}

    def longest(i, seen):
        if i not in best:
            subs = [longest(w, seen | {i}) for w in waits.get(i, []) if w in ids and w not in seen]
            best[i] = max(subs, key=len, default=[]) + [i]
        return best[i]
    return max((longest(i, frozenset()) for i in ids), key=len), unknown


def estimate(ids, sessions, last, repo, work):
    sample = merges(repo, last)
    if len(sample) < MIN_MERGES:
        return [f"no estimate: {len(sample)} merges measured, {MIN_MERGES} needed"], 1
    times = sorted(at for at, _ in sample)
    when = lambda t: time.strftime("%Y-%m-%d %H:%M", time.localtime(t))  # noqa: E731
    lane = statistics.median((at - start) / 3600 for at, start in sample)
    out = [f"sample: {len(sample)} merges in {(times[-1] - times[0]) / 3600:.1f} h, {when(times[0])} to "
           f"{when(times[-1])}", f"lane: median {lane:.1f} h over {len(sample)} lanes (first commit to merge)",
           gate_line(work / "ci", last), limits_line()]
    path, unknown = chain(repo / "docs" / "BACKLOG.md", ids)
    if unknown:
        out.append(f"not in docs/BACKLOG.md (no waits read): {', '.join(unknown)}")
    rest = len(ids) - 1  # the first lane is its own line: the bounds hold what comes after it
    out.append(f"first lane: {lane:.1f} h (the lane's median: no merge comes before it; "
               "the bounds count the rows after it)")
    bounds = {"chain": (len(path) - 1) * lane}
    out.append(f"chain: {bounds['chain']:.1f} h = {path[0]} (first lane)"
               + "".join(f" -> {i} {lane:.1f} h" for i in path[1:]))
    if sessions:
        bounds["width"] = rest * lane / sessions
        out.append(f"width: {bounds['width']:.1f} h = {rest} rows x {lane:.1f} h / {sessions} sessions")
    else:
        out.append("width: not counted (no busy child of $OPENCODE_SESSION_ID): give --sessions <n>")
    steps = [b - a for a, b in zip(times, times[1:])]
    gaps, kept = [s for s in steps if s > GAP_H * 3600], [s for s in steps if s <= GAP_H * 3600]
    hours = sum(kept) / 3600
    gap = f"; {len(gaps)} gap{'s' if len(gaps) > 1 else ''} of {', '.join(f'{g / 3600:.1f}' for g in gaps)} h left out" \
        if gaps else ""
    if hours:
        rate = len(kept) / hours
        bounds["rate"] = rest / rate
        out.append(f"rate: {bounds['rate']:.1f} h = {rest} rows / {rate:.1f} merges an hour "
                   f"({len(kept)} steps in {hours:.2f} h{gap})")
    else:
        out.append(f"rate: not measured (no step under {GAP_H} h{gap})")
    decides = max(bounds, key=bounds.get)
    return out + [f"ETA {lane + bounds[decides]:.1f} h for {len(ids)} rows = {lane:.1f} h first lane + "
                  f"{bounds[decides]:.1f} h: the {decides} decides"], 0


def parse(argv):
    """(ids, {flag: value}) or None on a bad argument."""
    ids, opts, it = [], {}, iter(argv)
    for a in it:
        if a in ("--sessions", "--last", "--repo", "--work") and a not in opts:
            v = next(it, None)
            if v is None or (a in ("--sessions", "--last") and not (v.isdigit() and int(v) > 0)):
                return None
            opts[a] = v
        elif a.startswith("-"):
            return None
        else:
            ids.append(a)
    return (ids, opts) if ids else None


def main(argv):
    got = parse(argv)
    if got is None:
        print(USAGE, file=sys.stderr)
        return 2
    ids, opts = got
    repo = pathlib.Path(opts.get("--repo") or HERE.parents[1])
    rd = tool("role_data")
    work = pathlib.Path(opts["--work"]) if "--work" in opts else rd.main_work(repo)
    sessions = int(opts["--sessions"]) if "--sessions" in opts else \
        busy_children(rd.default_db(), os.environ.get("OPENCODE_SESSION_ID"))
    lines, code = estimate(ids, sessions, int(opts.get("--last", LAST)), repo, work)
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
