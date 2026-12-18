"""The numbers of `digest.py`, one function per section over the same windows [(name, from ms, to ms)]: each returns
{"rows": [(label, [a cell per window])], "caveat": str}. Read-only: the opencode database (`role_data.connect`,
`mode=ro`), `git log` of `main`, and the main tree's `.work/` (gate results, reviews). Sessions and requests are
`role_data`'s; the failed-call kinds are `mine.py`'s `err_class` (team), its table is here."""
import collections
import json
import pathlib
import re
import statistics
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # `python -I` leaves it off
import role_data  # noqa: E402

DAY = 86_400_000
CODE = (".", ":(exclude)docs")  # code lines: what a merge adds outside `docs/`
SKIP = ("Merge remote-tracking branch", "Merge origin/main", "Merge branch 'main'")  # a pull is no merge of work
BRANCH = re.compile(r"Merge (?:branch ')?([\w./-]+?)'?(?:[: ]|$)")
RAW = re.compile(r"\bgit grep\b|Select-String|Get-Content|\brg\b|\bgrep\b|findstr|\bcat\b|Get-ChildItem|\bls\b")
PROJ = re.compile(r"lk\.py|map\.py|find\.py|flow\.py|gate\.py|order\.py|integrate\.py|merge-log|roles\.py|cost\.py|"
                  r"reads\.py|digest\.py|lane\.py|reply\.py|coord-beat\.py")
NAV_MISS = re.compile(r"unable to resolve revision|unterminated-quote")  # `lk grep`'s guard, with:
TEST_RUN = re.compile(r"lk\.py test|pytest")  # exit 4: a test path pytest did not find
SEARCH = re.compile(r"\bgit grep\b|Select-String|\brg\b|\bgrep\b|findstr|lk\.py grep")  # exit 1: no hit, no failure
FAIL_KINDS = [  # mine.py `err_class`, in its order: the first that matches names a failed call
    ("scanner refused", r"scanner cannot analyze|unterminated"),
    ("permission denied", r"permission denied|permission\.rejected|denied by"),
    ("path not found", r"cannot find path|does not exist|no such file|not found|pathspec"),
    ("shell parse", r"parsererror|unexpected token|missing (closing|expression)|not recognized|syntax error near"),
    ("python traceback", r"traceback|error:.*\.py|modulenotfound|syntaxerror"),
    ("test or type red", r"failed|failing|error ts\d+|assert"),
    ("git refused", r"fatal:|not a git|conflict|cannot (merge|rebase)|rejected"),
    ("timeout", r"timed? ?out"),
]
IDLE_MIN, GAP_H, COLD_MIN = 10, 6, 60  # a lane's quiet gap counts from 10 min, up to 6 h; a cold resume from 60 min
FINDING = re.compile(r"^\d+\.\s+[*\[(]*(blocker|major|minor|nit)\b", re.M | re.I)
TAG = re.compile(r"^\d+\.\s+[*\[(]*(?:blocker|major)\b\W*\[([\w-]+)\]", re.M | re.I)  # `**major [no-test]**`, `**major `[smell]`**`
GATE_CALL = re.compile(r"\bgate\.py\b")


def git(repo, *args):
    out = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                         errors="replace", stdin=subprocess.DEVNULL)
    return out.stdout if out.returncode == 0 else ""


def stamp(text):
    """Local `YYYY-MM-DD[ HH:MM]` as epoch ms."""
    return int(time.mktime(time.strptime(text.strip(), "%Y-%m-%d %H:%M" if " " in text.strip() else "%Y-%m-%d")) * 1000)


def slot(t, wins):
    return next((i for i, (_, a, b) in enumerate(wins) if t is not None and a <= t < b), None)


def days(w):
    return max((w[2] - w[1]) / DAY, 1e-9)


def per_day(counts, wins, nd=1):
    return [round(c / days(w), nd or None) for c, w in zip(counts, wins)]


def share(part, whole):
    return f"{round(100 * part / whole)}%" if whole else "-"


def med(xs, nd=0):
    return round(statistics.median(xs), nd or None) if xs else "-"


def spend(db, ss, wins, prices):
    n = len(wins)
    usd, steps, ctx, comp, top = [0.0] * n, [0] * n, [0] * n, [0] * n, [None] * n
    by_sess = [collections.Counter() for _ in wins]
    for sid, t, req, compaction in role_data.assistant_requests(db, wins[0][1], set(ss), prices):
        if (i := slot(t, wins)) is None or not req:
            continue
        tok, u = req[0], req[1]
        usd[i] += u
        by_sess[i][sid] += u
        if compaction:
            comp[i] += 1
            continue
        steps[i] += 1
        ctx[i] += (c := tok[0] + tok[3] + tok[4])
        if top[i] is None or c > top[i][0]:
            top[i] = (c, ss[sid]["role"])
    costliest = [f"${m[0][1]:.0f} {ss[m[0][0]]['role']}" if (m := c.most_common(1)) else "-" for c in by_sess]
    roles = [collections.Counter() for _ in wins]
    for r, c in zip(roles, by_sess):
        for sid, u in c.items():
            r[ss[sid]["role"]] += u
    return {"usd": usd, "rows": [("$/day", per_day(usd, wins, 0)), ("$/step", [round(u / max(s, 1), 3) for u, s in zip(usd, steps)]),
                     ("context/step (k)", [round(c / max(s, 1) / 1000) for c, s in zip(ctx, steps)]),
                     ("compactions/day", per_day(comp, wins)),
                     ("costliest step (context)", [f"{x[0] // 1000}k {x[1]}" if x else "-" for x in top]),
                     ("costliest session", costliest),
                     ("$ by role (top 3)", [", ".join(f"{k} {share(v, sum(r.values()))}" for k, v in r.most_common(3)) or "-"
                                            for r in roles])],
            "caveat": "$ at the database's cost, else list prices (role_data.request_of); context = input + cache read + write"}


def merges(repo, since_ms):
    """[(sha, at ms, branch)] of the work merged into `main` since `since_ms`: first-parent merges, pulls and
    `Merge branch 'main'` left out."""
    out = []
    for line in git(repo, "log", "--first-parent", "--merges", f"--since={since_ms // 1000}", "main",
                    "--format=%H%x09%ct%x09%s").splitlines():
        sha, at, subject = (line.split("\t", 2) + ["", ""])[:3]
        if sha and not subject.startswith(SKIP):
            out.append((sha, int(at) * 1000, (m[1] if (m := BRANCH.match(subject)) else "")))
    return out


def output(repo, wins, mlist, usd):
    """The rows, and `made` (merges and lines merged per window) for the per agent-hour section."""
    added, lines, sha = collections.Counter(), collections.Counter(), None
    for line in git(repo, "log", "--first-parent", "--merges", "--diff-merges=first-parent", "--numstat", "--format=@%H",
                    f"--since={wins[0][1] // 1000}", "main", "--", *CODE).splitlines():
        if line.startswith("@"):
            sha = line[1:]
        elif (cols := line.split("\t"))[0].isdigit() and len(cols) == 3:
            added[sha] += int(cols[0])
            lines[sha] += int(cols[0]) + int(cols[1])
    remote = git(repo, "rev-list", "--first-parent", f"--since={wins[0][1] // 1000}", "origin/main")
    pushed = set(remote.split())
    per = [[m for m in mlist if slot(m[1], wins) == i] for i in range(len(wins))]
    merged = [sum(lines[m[0]] for m in p) for p in per]
    return {"rows": [("merges/day (n)", [f"{len(p) / days(w):.1f} ({len(p)})" for p, w in zip(per, wins)]),
                     ("$/merge", [round(u / len(p)) if p else "-" for u, p in zip(usd, per)]),
                     ("median code lines/merge", [med([added[m[0]] for m in p]) for p in per]),
                     ("lines merged/day (code + tests)", per_day(merged, wins)),
                     ("$ / 100 lines", [round(100 * u / n, 2) if n else "-" for u, n in zip(usd, merged)]),
                     ("merges pushed", [f"{sum(m[0] in pushed for m in p)}/{len(p)}" if remote else "no origin/main"
                                        for p in per])],
            "made": {"merges": [len(p) for p in per], "lines": merged},
            "caveat": "branch merges on main's first parent; code lines added outside `docs/`; lines merged = added + "
                      "deleted outside `docs/`; pushed = on the local `origin/main` (as of the last fetch); a busy day's "
                      "column runs local midnight to midnight: work after midnight is the next day's"}


def out_text(state):
    out = state.get("output")
    if isinstance(out, str):
        return out
    return "".join(x.get("text", "") for x in (state.get("content") or []) if isinstance(x, dict))


def fail_kind(state, out):
    """mine.py `err_line` + `err_class`: the error, else the output's first error-looking line, classed."""
    err = state.get("error")
    msg = (err.get("message") if isinstance(err, dict) else err) or next(
        (ln for ln in out.splitlines() if re.search(r"(?i)error|not recognized|cannot find|not found|fatal:|denied|"
                                                     r"exception|traceback|unexpected|failed", ln)), out[:110])
    return next((k for k, pat in FAIL_KINDS if re.search(pat, (msg or "").lower())), "other")


def scan(db, ss, wins):
    """One pass over the tool calls of `ss` in the windows: a Counter per window (calls, errors, shell and its project
    or raw share, reads whole, failed kinds `fail:<kind>`, spawns `spawn:<agent>`), and [(window, child, at)] resumes."""
    tally, resumes = [collections.Counter() for _ in wins], []
    for sid, t, data in db.execute("select session_id, time_created, data from session_part where type = 'tool' and "
                                   "time_created >= ?", (wins[0][1],)):
        if sid not in ss or (i := slot(t, wins)) is None:
            continue
        d = json.loads(data)
        st, name, c = d.get("state") or {}, d.get("tool") or d.get("name") or "?", tally[i]
        inp, exit_ = st.get("input") or {}, (st.get("metadata") or {}).get("exit")
        c["calls"] += 1
        c["errors"] += st.get("status") == "error"
        if name in ("shell", "bash"):
            cmd = inp.get("command") or ""
            c["shell"], c["proj"], c["raw"] = c["shell"] + 1, c["proj"] + bool(PROJ.search(cmd)), c["raw"] + bool(RAW.search(cmd))
            if exit_ not in (None, 0) and not (exit_ == 1 and SEARCH.search(cmd)) or st.get("status") == "error":
                c["fail:" + fail_kind(st, out_text(st))] += 1
                c["nav miss"] += bool(NAV_MISS.search(out_text(st) + str(st.get("error") or ""))
                                      or exit_ == 4 and TEST_RUN.search(cmd))
        elif st.get("status") == "error":
            c["fail:" + fail_kind(st, out_text(st))] += 1
        if name == "read":
            c["read"], c["whole"] = c["read"] + 1, c["whole"] + (not inp.get("offset") and not inp.get("limit"))
        if name in ("subagent", "task"):
            c["spawn"] += 1
            c["spawn:" + str(inp.get("agent") or inp.get("subagent_type"))] += 1
            c["spawn error"] += st.get("status") == "error"
            if inp.get("sessionID"):
                c["resume"] += 1
                resumes.append((i, inp["sessionID"], t))
    return tally, resumes


def tools(tally, wins):
    kinds = collections.Counter()
    for c in tally:
        kinds.update({k: v for k, v in c.items() if k.startswith("fail:") and k != "fail:other"})
    failed = [sum(v for k, v in c.items() if k.startswith("fail:")) for c in tally]
    return {"rows": [("failed calls/day", per_day(failed, wins)), ("project-tool % of shell", [share(c["proj"], c["shell"]) for c in tally]),
                     ("raw read/search % of shell", [share(c["raw"], c["shell"]) for c in tally]),
                     ("whole-file reads % of reads", [share(c["whole"], c["read"]) for c in tally]),
                     ("tool error %", [f"{100 * c['errors'] / c['calls']:.1f}%" if c["calls"] else "-" for c in tally]),
                     ("nav misses/day (grep fatal, scanner quote, test exit 4)", per_day([c["nav miss"] for c in tally], wins))]
            + [(f"failed: {k[5:]}/day", per_day([c[k] for c in tally], wins)) for k, _ in kinds.most_common(3)],
            "caveat": "failed = an error, or a shell exit not 0 (a search's 1 is no hit); kinds by mine.py's err_class; nav "
                       "misses = a failed call saying `unable to resolve revision` or `unterminated-quote`, or a test exit 4"}


def spawns(db, tally, resumes, wins):
    cold = collections.Counter()
    for i, child, t in resumes:
        last = db.execute("select max(time_created) from session_part where session_id = ? and time_created < ?",
                          (child, t)).fetchone()[0]
        cold[i] += bool(last) and t - last > COLD_MIN * 60_000
    general = [c["spawn:general"] for c in tally]
    return {"rows": [("spawns/day", per_day([c["spawn"] for c in tally], wins)),
                     ("role agent vs `general`", [f"{c['spawn'] - g} / {g}" for c, g in zip(tally, general)]),
                     ("resumes", [share(c["resume"], c["spawn"]) for c in tally]),
                     ("spawn errors/day", per_day([c["spawn error"] for c in tally], wins)),
                     (f"cold resumes/day (> {COLD_MIN} min)", per_day([cold[i] for i in range(len(tally))], wins))],
            "caveat": f"a resume is a spawn with a sessionID; cold: the child's last part before it is over {COLD_MIN} min old"}


def results(work, wins):
    """[(window, result)] of each gate run, placed by its `at`, else its file's mtime: a flat `<work>/ci/<run>.json`
    (one with no `sha` is no run; it outlives a swept run folder), then a run folder's `result.json`; the same `sha`
    and `at` count once."""
    ci, out, seen = pathlib.Path(work) / "ci", [], set()
    for f in sorted(ci.glob("*.json")) + sorted(ci.glob("*/result.json")):
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(r, dict) or f.parent == ci and not r.get("sha") or (key := (r.get("sha") or f.parent.name,
                                                                                    r.get("at"))) in seen:
            continue
        seen.add(key)
        if (i := slot(int((r.get("at") or f.stat().st_mtime) * 1000), wins)) is not None:
            out.append((i, r))
    return out


def flake_list(repo, until_ms):
    """The `flake` entries of `tools/ci/known-reds.json` on `main` at `until_ms`."""
    rev = git(repo, "rev-list", "-1", f"--before={until_ms // 1000}", "main").strip()
    try:
        return sum(e.get("kind") == "flake" for e in json.loads(git(repo, "show", f"{rev}:tools/ci/known-reds.json"))["reds"])
    except (ValueError, KeyError, TypeError):
        return "-"


def gates(repo, work, wins, mlist):
    n = len(wins)
    runs, secs = [collections.Counter() for _ in wins], [[] for _ in wins]
    part_s, flaky = [collections.defaultdict(list) for _ in wins], [collections.Counter() for _ in wins]
    for i, r in results(work, wins):
        runs[i][str(r.get("verdict"))] += 1
        runs[i]["all"] += 1
        if isinstance(r.get("seconds"), (int, float)):
            secs[i].append(r["seconds"] / 60)
        for p in r.get("parts") or []:
            if isinstance(p.get("seconds"), (int, float)):
                part_s[i][p.get("name")].append(p["seconds"] / 60)
            flaky[i].update(str(x).rsplit("/", 1)[-1][:40] for x in p.get("new_flaky") or [])
    merged = [sum(slot(m[1], wins) == i for m in mlist) for i in range(n)]
    slow = [", ".join(f"{k} {med(v)}" for k, v in sorted(ps.items(), key=lambda x: -statistics.median(x[1]))[:5]) or "-"
            for ps in part_s]
    return {"rows": [("runs/merge", [round(r["all"] / m, 1) if m else f"{r['all']} / 0" for r, m in zip(runs, merged)]),
                     ("GREEN / NEW-RED / KNOWN-RED", [" / ".join(share(r[v], r["all"]) for v in ("GREEN", "NEW-RED", "KNOWN-RED"))
                                                      for r in runs]),
                     ("median gate min", [med(s) for s in secs]),
                     ("flake list (known-reds `flake`)", [flake_list(repo, w[2]) for w in wins]),
                     ("slowest parts (median min)", slow),
                     ("flakiest tests (new flaky)", [", ".join(f"{k} x{v}" for k, v in f.most_common(5)) or "-" for f in flaky])],
            "caveat": "a run is placed by its result's `at`, else its file's mtime; per-test times are not recorded, so slowest names parts"}


def reviews(work, wins):
    verdict, found, batches = [collections.Counter() for _ in wins], [0] * len(wins), [set() for _ in wins]
    tags = [collections.Counter() for _ in wins]
    for f in sorted(pathlib.Path(work).glob("*/review*.md")):
        if (i := slot(int(f.stat().st_mtime * 1000), wins)) is None:
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        head = text[:300]
        verdict[i]["CHANGES" if "CHANGES" in head else "pass" if re.search(r"GREEN|READY", head) else "other"] += 1
        found[i] += len(FINDING.findall(text))
        tags[i].update(TAG.findall(text))
        batches[i].add(f.parent.name)
    return {"rows": [("reviews/day", per_day([sum(v.values()) for v in verdict], wins)),
                     ("CHANGES share (of reviews with a verdict)", [share(v["CHANGES"], v["CHANGES"] + v["pass"]) for v in verdict]),
                     ("findings per batch", [round(n / len(b), 1) if b else "-" for n, b in zip(found, batches)]),
                     ("top tags (blocker + major)", [", ".join(f"{t} {n}" for t, n in c.most_common(3)) or "-" for c in tags])],
            "caveat": "a review (`.work/<id>/review*.md`) is placed by its mtime; pass = GREEN or READY; findings = numbered "
                      "lines that open with a severity (blocker, major, minor, nit); tags = a blocker's or major's cause "
                      "tag (`reviewer-brief.md`)"}


def gate_call(kind, data):
    """A tool part whose command holds `gate.py`."""
    return kind == "tool" and bool(GATE_CALL.search(((json.loads(data).get("state") or {}).get("input") or {})
                                                    .get("command") or ""))


def throughput(db, ss, wins, mlist, repo):
    idle, gated, lanes = [0.0] * len(wins), [0.0] * len(wins), [set() for _ in wins]
    for sid in (sid for sid, s in ss.items() if s["role"] == "builder"):
        parts = db.execute("select time_created, type, data from session_part where session_id = ? and time_created >= ?"
                           " order by time_created", (sid, wins[0][1])).fetchall()
        for t, _, _ in parts:
            if (i := slot(t, wins)) is not None:
                lanes[i].add(sid)
        for (a, kind, data), (b, _, _) in zip(parts, parts[1:]):
            if IDLE_MIN * 60_000 <= b - a <= GAP_H * 3_600_000 and (i := slot(a, wins)) is not None:
                idle[i] += (b - a) / 60_000
                gated[i] += (b - a) / 60_000 * gate_call(kind, data)  # parsed only before a gap
    batches = [len({m[2] or m[0] for m in mlist if slot(m[1], wins) == i}) for i in range(len(wins))]
    hours = [[] for _ in wins]
    for sha, at, _ in mlist:
        first = git(repo, "log", "--format=%ct", f"{sha}^1..{sha}^2").split()
        if first and (i := slot(at, wins)) is not None:
            hours[i].append((at - int(first[-1]) * 1000) / 3_600_000)
    return {"rows": [("idle min: all / after a gate call (lanes, batches)",
                      [f"{round(m)} / {round(g)} ({len(s)}, {n})" for m, g, s, n in zip(idle, gated, lanes, batches)]),
                     ("first commit -> merge, median h (n)", [f"{med(h, 1)} ({len(h)})" for h in hours])],
            "caveat": f"idle = the builder sessions' gaps of {IDLE_MIN} min to {GAP_H} h between parts, summed; after a gate "
                      "call: the part before the gap is a tool call whose command holds `gate.py`; lanes = builder sessions "
                      "active in the window, batches = its merged branches; first commit = the oldest commit the merge "
                      "brought in"}
