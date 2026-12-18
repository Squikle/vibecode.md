"""The digest's busy days, its agent-hours and two sections beside `digest_data` (its helpers; it never imports this
module): the default windows are the last busy days (a local calendar day with `BUSY` or more work merges, the last
`DAYS` of the last `BACK`), and speed is shown per agent-hour, so more agents at once never fake it. `builders` and
`mistakes` live here so `digest_data.py` stays under 400 lines."""
import collections
import datetime
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # `python -I` leaves it off
import digest_data as dd  # noqa: E402

BUSY, DAYS, BACK = 5, 4, 30  # a busy day holds 5 or more work merges; the last 4 of the last 30 days
WAIT_S = 90  # a session's gap over this, from its latest part's end to its next part, is a wait (its turn over, on a
#              child or the owner), and so is a part longer than this (a foreground test run or wait loop, a question)
SENSITIVITY = (30, 90, 300, 600)  # the WAIT_S values the sensitivity row shows
SEVERITY = ("blocker", "major", "minor", "nit")
MISTAKES = re.compile(r"(^|/)docs/workflow/[\w-]+-mistakes\.md$")


def busy_days(stamps, now, least=BUSY, count=DAYS, back=BACK):
    """[(name, from ms, to ms)] of the last `count` local days of the last `back` with `least` or more merges, oldest
    first; a day runs midnight to midnight (`dd.stamp`, never `+ dd.DAY`: a clock change), today too (`(so far)`)."""
    today = datetime.date.fromtimestamp(now / 1000)
    first = today - datetime.timedelta(days=back - 1)
    per = collections.Counter(d for t in stamps if first <= (d := datetime.date.fromtimestamp(t / 1000)) <= today)
    return [(f"{d}{' (so far)' if d == today else ''}", dd.stamp(str(d)), dd.stamp(str(d + datetime.timedelta(days=1))))
            for d in sorted(d for d, n in per.items() if n >= least)[-count:]]


def rule(least, count):
    """The first line's rule: what a busy day is."""
    return f" (the last {count} days with {least} or more merges)"


def agent_hours(parts, ss, wins, wait_s=WAIT_S, call_s=None):
    """[Counter(role: hours)] per window: each session's parts, end to end, and its gaps up to `wait_s` from its latest
    part's end; a longer gap is a wait, a part over `call_s` (default `wait_s`) too, so a parent waiting on a child adds
    nothing. Split at the windows' edges. `parts`: (session, start ms, end ms) by start; `ss`: the sessions counted."""
    hours, end = [collections.Counter() for _ in wins], {}
    for sid, s, b in parts:
        if sid not in ss:
            continue
        a = e if (e := end.get(sid)) is not None and s - e <= wait_s * 1000 else s  # a step's own gap counts, once
        if b - s <= (call_s or wait_s) * 1000:
            for i, (_, lo, hi) in enumerate(wins):
                if (ms := min(b, hi) - max(a, lo)) > 0:
                    hours[i][ss[sid]["role"]] += ms / 3_600_000
        end[sid] = b if e is None else max(e, b)
    return hours


def per_agent_hour(wins, hours, made, machine=None, sens=None):
    """`made`: a number per window for `merges`, `lines` (merged) and `usd`; `machine`: `agent_hours` with calls up to
    `dd.IDLE_MIN` as work; `sens`: {wait_s: `agent_hours`} (the wait rule can decide which way merges / agent-hour
    goes, so each value shows)."""
    total = lambda hs: [sum(h.values()) for h in hs]
    ah = total(hours)

    def per(xs, nd=2, hs=ah):
        return [round(x / a, nd) if a else "-" for x, a in zip(xs, hs)]
    conc = lambda hs: [round(a * dd.DAY / 24 / (w[2] - w[1]), 2) for a, w in zip(hs, wins)]
    rows = [("agent-hours/day", dd.per_day(ah, wins)), ("concurrency (agent-h / wall h)", conc(ah)),
            ("merges / agent-hour", per(made["merges"])),
            ("lines merged / agent-hour (code + tests)", per(made["lines"], 1)), ("$ / agent-hour", per(made["usd"])),
            ("agent-hours by role (top 3)", [", ".join(f"{k} {v:.1f}" for k, v in h.most_common(3)) or "-" for h in hours])]
    if machine is not None:
        mh, tag = total(machine), f", machine waits <= {dd.IDLE_MIN} min as work"
        rows += [(f"agent-hours/day{tag}", dd.per_day(mh, wins)), (f"concurrency{tag}", conc(mh)),
                 (f"merges / agent-hour{tag}", per(made["merges"], hs=mh)),
                 (f"lines merged / agent-hour{tag}", per(made["lines"], 1, mh))]
    if sens:
        cols = list(zip(*(per(made["merges"], hs=total(h)) for h in sens.values())))
        rows.append((f"merges / agent-hour at WAIT_S {' / '.join(map(str, sens))} s", [" / ".join(map(str, c)) for c in cols]))
    return {"rows": rows,
            "caveat": f"agent-hours = each session's active time, every role, subagents too: its parts start to end, and its "
                      f"gaps up to {WAIT_S} s (`WAIT_S`) from its latest part's end; a longer gap is a wait (its turn over, on "
                      f"a child or the owner), a part over {WAIT_S} s too (a foreground test run or wait loop, a question, a "
                      f"long think), so a parent waiting on its child adds nothing; the `machine waits` rows count calls up "
                      f"to {dd.IDLE_MIN} min as work; split at the windows' edges; concurrency = agent-hours / the window's "
                      "wall hours; merges, lines and $ are Output's and Spend's, per agent-hour"}


def built_by(folder):
    """A batch's builder provider: `ext_lane.py` tags its batches in `builder.json`; a batch with none was built by an
    OpenCode lane."""
    try:
        return json.loads((folder / "builder.json").read_text(encoding="utf-8")).get("provider") or "opencode"
    except (OSError, ValueError, AttributeError):
        return "opencode"


def rounds(folder):
    """(review rounds until the first pass or None, findings Counter by severity): `review.md`, `review-2.md`, ..."""
    files = sorted(folder.glob("review*.md"), key=lambda f: int(m[1]) if (m := re.search(r"-(\d+)$", f.stem)) else 1)
    sev, n = collections.Counter(), 0
    for n, f in enumerate(files, 1):
        text = f.read_text(encoding="utf-8", errors="replace")
        sev.update(s.lower() for s in dd.FINDING.findall(text))
        head = text.split("\n", 1)[0]
        if "CHANGES" not in head and re.search(r"GREEN|READY", head):
            return n, sev
    return None, sev


def builders(work, wins):
    """Batches by their builder's provider, side by side: a batch is placed by its first review's mtime."""
    work = pathlib.Path(work)
    folders = sorted(d for d in work.iterdir() if d.is_dir() and d.name != "ci") if work.is_dir() else []
    provs = sorted({built_by(d) for d in folders} | {"opencode"})
    cells = [{p: {"n": 0, "rounds": [], "sev": collections.Counter(), "gates": 0, "reds": 0} for p in provs}
             for _ in wins]
    for folder in folders:
        first = sorted(folder.glob("review*.md"))
        if not first or (i := dd.slot(int(first[0].stat().st_mtime * 1000), wins)) is None:
            continue
        c = cells[i][built_by(folder)]
        n, sev = rounds(folder)
        c["n"] += 1
        c["sev"] += sev
        c["rounds"] += [n] if n else []
        for log in folder.glob("gate-*.log"):
            lines = log.read_text(encoding="utf-8", errors="replace").split()
            c["gates"] += 1
            c["reds"] += "GREEN" not in lines[-1:]

    def row(f):
        return [" / ".join(str(f(w[p])) for p in provs) for w in cells]
    name = " / ".join(provs)
    return {"rows": [(f"batches built ({name})", row(lambda c: c["n"])),
                     (f"review rounds to approval, median ({name})", row(lambda c: dd.med(c["rounds"]))),
                     (f"gate reds per batch ({name})", row(lambda c: round(c["reds"] / c["n"], 1) if c["gates"] else "-"))]
            + [(f"findings {'-'.join(SEVERITY)} ({p})", ["-".join(str(w[p]["sev"][s]) for s in SEVERITY) for w in cells])
               for p in provs],
            "caveat": "builder = `.work/<id>/builder.json`'s provider (`ext_lane.py`), else opencode; a batch is placed by "
                      "its first review's mtime; gate reds = its `gate-<n>.log` files (`ext_lane.py`) whose last word is "
                      "not GREEN, `-` where none was written"}


def mistakes(repo, wins):
    """Lines added to `docs/workflow/*-mistakes.md` on `main`: each a rule a session learned the hard way."""
    added, by_file, at = [0] * len(wins), [collections.Counter() for _ in wins], None
    for line in dd.git(repo, "log", "main", "--numstat", "--format=@%ct", f"--since={wins[0][1] // 1000}",
                       "--", "docs/workflow").splitlines():
        if line.startswith("@"):
            at = int(line[1:]) * 1000
        elif len(cols := line.split("\t")) == 3 and cols[0].isdigit() and MISTAKES.search(cols[2]):
            if (i := dd.slot(at, wins)) is not None:
                added[i] += int(cols[0])
                by_file[i][cols[2].rsplit("/", 1)[-1].removesuffix("-mistakes.md")] += int(cols[0])
    return {"rows": [("mistake lines added/day", dd.per_day(added, wins)),
                     ("by file", [", ".join(f"{k} {v}" for k, v in c.most_common(3)) or "-" for c in by_file])],
            "caveat": "lines added to `docs/workflow/*-mistakes.md` by commits on main (a reworded line counts too)"}
