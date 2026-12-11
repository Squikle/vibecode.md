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
SEVERITY = ("blocker", "major", "minor", "nit")
FINDING = re.compile(r"^\d+\.\s+[*\[(]*(blocker|major|minor|nit)\b", re.M | re.I)
MISTAKES = re.compile(r"(^|/)docs/workflow/[\w-]+-mistakes\.md$")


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
    return {"usd": usd, "rows": [("$/day", per_day(usd, wins, 0)), ("$/step", [round(u / max(s, 1), 3) for u, s in zip(usd, steps)]),
                     ("context/step (k)", [round(c / max(s, 1) / 1000) for c, s in zip(ctx, steps)]),
                     ("compactions/day", per_day(comp, wins)),
                     ("costliest step (context)", [f"{x[0] // 1000}k {x[1]}" if x else "-" for x in top]),
                     ("costliest session", costliest)],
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
    added, sha = collections.Counter(), None
    for line in git(repo, "log", "--first-parent", "--merges", "--diff-merges=first-parent", "--numstat", "--format=@%H",
                    f"--since={wins[0][1] // 1000}", "main", "--", *CODE).splitlines():
        if line.startswith("@"):
            sha = line[1:]
        elif (cols := line.split("\t"))[0].isdigit():
            added[sha] += int(cols[0])
    remote = git(repo, "rev-list", "--first-parent", f"--since={wins[0][1] // 1000}", "origin/main")
    pushed = set(remote.split())
    per = [[m for m in mlist if slot(m[1], wins) == i] for i in range(len(wins))]
    return {"rows": [("merges/day (n)", [f"{len(p) / days(w):.1f} ({len(p)})" for p, w in zip(per, wins)]),
                     ("$/merge", [round(u / len(p)) if p else "-" for u, p in zip(usd, per)]),
                     ("median code lines/merge", [med([added[m[0]] for m in p]) for p in per]),
                     ("merges pushed", [f"{sum(m[0] in pushed for m in p)}/{len(p)}" if remote else "no origin/main"
                                        for p in per])],
            "caveat": "branch merges on main's first parent; code lines added outside `docs/`; pushed = on the local "
                      "`origin/main` (as of the last fetch)"}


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
    """[(window, result)] of each gate run (`<work>/ci/<run>/result.json`), placed by its file's mtime."""
    out = []
    for f in sorted((pathlib.Path(work) / "ci").glob("*/result.json")):
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(r, dict) and (i := slot(int(f.stat().st_mtime * 1000), wins)) is not None:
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
            "caveat": "a run is placed by its result.json's mtime; per-test times are not recorded, so slowest names parts"}


def reviews(work, wins):
    verdict, found, batches = [collections.Counter() for _ in wins], [0] * len(wins), [set() for _ in wins]
    for f in sorted(pathlib.Path(work).glob("*/review*.md")):
        if (i := slot(int(f.stat().st_mtime * 1000), wins)) is None:
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        head = text[:300]
        verdict[i]["CHANGES" if "CHANGES" in head else "pass" if re.search(r"GREEN|READY", head) else "other"] += 1
        found[i] += len(FINDING.findall(text))
        batches[i].add(f.parent.name)
    return {"rows": [("reviews/day", per_day([sum(v.values()) for v in verdict], wins)),
                     ("CHANGES share (of reviews with a verdict)", [share(v["CHANGES"], v["CHANGES"] + v["pass"]) for v in verdict]),
                     ("findings per batch", [round(n / len(b), 1) if b else "-" for n, b in zip(found, batches)])],
            "caveat": "a review (`.work/<id>/review*.md`) is placed by its mtime; pass = GREEN or READY; findings = numbered "
                      "lines that open with a severity (blocker, major, minor, nit)"}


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
        sev.update(s.lower() for s in FINDING.findall(text))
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
        if not first or (i := slot(int(first[0].stat().st_mtime * 1000), wins)) is None:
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
                     (f"review rounds to approval, median ({name})", row(lambda c: med(c["rounds"]))),
                     (f"gate reds per batch ({name})", row(lambda c: round(c["reds"] / c["n"], 1) if c["gates"] else "-"))]
            + [(f"findings {'-'.join(SEVERITY)} ({p})", ["-".join(str(w[p]["sev"][s]) for s in SEVERITY) for w in cells])
               for p in provs],
            "caveat": "builder = `.work/<id>/builder.json`'s provider (`ext_lane.py`), else opencode; a batch is placed by "
                      "its first review's mtime; gate reds = its `gate-<n>.log` files (`ext_lane.py`) whose last word is "
                      "not GREEN, `-` where none was written"}


def mistakes(repo, wins):
    """Lines added to `docs/workflow/*-mistakes.md` on `main`: each a rule a session learned the hard way."""
    added, by_file, at = [0] * len(wins), [collections.Counter() for _ in wins], None
    for line in git(repo, "log", "main", "--numstat", "--format=@%ct", f"--since={wins[0][1] // 1000}",
                    "--", "docs/workflow").splitlines():
        if line.startswith("@"):
            at = int(line[1:]) * 1000
        elif len(cols := line.split("\t")) == 3 and cols[0].isdigit() and MISTAKES.search(cols[2]):
            if (i := slot(at, wins)) is not None:
                added[i] += int(cols[0])
                by_file[i][cols[2].rsplit("/", 1)[-1].removesuffix("-mistakes.md")] += int(cols[0])
    return {"rows": [("mistake lines added/day", per_day(added, wins)),
                     ("by file", [", ".join(f"{k} {v}" for k, v in c.most_common(3)) or "-" for c in by_file])],
            "caveat": "lines added to `docs/workflow/*-mistakes.md` by commits on main (a reworded line counts too)"}


def throughput(db, ss, wins, mlist, repo):
    idle, lanes = [0.0] * len(wins), [set() for _ in wins]
    for sid in (sid for sid, s in ss.items() if s["role"] == "builder"):
        ts = [r[0] for r in db.execute("select time_created from session_part where session_id = ? and time_created >= ?"
                                       " order by time_created", (sid, wins[0][1]))]
        for t in ts:
            if (i := slot(t, wins)) is not None:
                lanes[i].add(sid)
        for a, b in zip(ts, ts[1:]):
            if IDLE_MIN * 60_000 <= b - a <= GAP_H * 3_600_000 and (i := slot(a, wins)) is not None:
                idle[i] += (b - a) / 60_000
    hours = [[] for _ in wins]
    for sha, at, _ in mlist:
        first = git(repo, "log", "--format=%ct", f"{sha}^1..{sha}^2").split()
        if first and (i := slot(at, wins)) is not None:
            hours[i].append((at - int(first[-1]) * 1000) / 3_600_000)
    return {"rows": [("idle min per lane (lanes)", [f"{round(m / len(s)) if s else '-'} ({len(s)})" for m, s in zip(idle, lanes)]),
                     ("first commit -> merge, median h (n)", [f"{med(h, 1)} ({len(h)})" for h in hours])],
            "caveat": f"idle = a builder session's gaps of {IDLE_MIN} min to {GAP_H} h between parts (a gate wait too), "
                      "per builder session active in the window; first commit = the oldest commit the merge brought in"}
