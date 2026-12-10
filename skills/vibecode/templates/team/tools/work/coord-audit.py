"""The coordinator's audit digest, tier 1: scripts only, 0 tokens, daily.

Usage: python3 -I -X utf8 tools/work/coord-audit.py [--days N] [--out DIR] [--json] [--alert] [--db FILE] [--lessons FILE]
Runs daily as the `coord-audit` job of `tools/jobs/jobs.json`. `--alert` exits 1 on a newly tripped check (one not
tripped in the newest `<out>/<date>.json`, so a check that trips every day alerts once): the job's `alert_exit`, so
`jobs.py run` prints ALERT. A new trip prints `NEW TRIP: <checks>` first.
Reads the opencode database read-only, the metrics jsonl (`opencode-global/scripts/metrics`), the coordinator's
lessons (the checkpoint's `## Rules`, `.work/coordinator-now.md`, or `## N.` blocks with a `- Guard:` line) and
`git status` of the worktree that has `main` out. Each
finding names the guard it lacks. The last line is the tier-2 hook: `TIER2 TRIP <n>: <checks>` when a check crosses
its threshold (a model pass, when there is one, starts from `<out>/<date>.json`), else `TIER2 quiet`.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse
import collections
import json
import os
import re
import sqlite3
import subprocess
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # `python3 -I` leaves it off
import audit_prompts  # noqa: E402
from audit_prompts import check_briefs, check_owner, check_prompts, finding, words  # noqa: E402,F401

XDG = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
DB = XDG / "opencode" / "opencode.db"
METRICS = Path(os.environ.get("METRICS_DATA") or XDG / "metrics")
READ_TOOLS = ("read", "grep", "glob", "webfetch")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # a scheduled run opens no console window on Windows

# Thresholds (value, seed). seed = the kit's guess, not yet tuned on a week of your own digests: tune each in place.
LIMITS = {
    "general": (0, True),           # any child spawned as `general`: it carries no role's permissions
    **audit_prompts.LIMITS,         # the messages' checks: spawn prompts, a brief's last line, the owner by number
    "helper_share": (0.10, True),   # min share of read calls made by `helper` sessions
    "gate_error": (0.05, True),     # max ERROR share of gate runs
    "rounds": (5, True),            # max full (auto) gates of one run to a pass: rounds to green
    "unguarded": (0, True),         # lessons whose guard is missing, none, debt, a to-do or a candidate
    "kmap_use": (0.5, True),        # min share of spec/row lanes with a kmap query
    "main_dirty": (0, False),       # tracked changes in the worktree that has `main` out
}
SPEC = re.compile(r"docs/specs/|\brows? \d+|\bspecs?\b", re.I)  # a spawn prompt that starts a lane from a spec or row
# a kmap.py call at a command's start: a call quoted inside a test's string list is not one
KMAP_CALL = re.compile(r'(?:^|[;&|\n{(])\s*&?\s*["\']?(?:[^\s;"\'\[]*[\\/])?(?:python[\w.]*|py(?:\.exe)?)["\']?'
                       r'(?:\s+-\w+(?:\s+utf8)?)*\s+["\']?(?:[^\s;"\']*[\\/])?kmap\.py["\']?([^;|\n}]*)', re.I)
KMAP_OPT = {"--level", "--depth", "--budget", "--role", "--types", "--session", "--cache", "--root"}  # take a value
KMAP_NOT = {"miss", "check", "build", "stats", "export", "recall", "candidates"}  # kmap.py calls not "what relates"
UNGUARDED = re.compile(r"\s*(none|debt|to-?do|candidate)", re.I)  # the guard itself is only a promise


def check_general(children):
    """children: [{'id', 'agent', 'tag'}]."""
    gen = [c for c in children if c.get("agent") == "general"]
    lim = LIMITS["general"]
    return finding("children as general", f"{len(gen)}/{len(children)}", lim, len(gen) > lim[0],
                   ", ".join(c.get("tag") or c["id"] for c in gen[:5]),
                   "spawn under the agent `roles.py may <role>` names (its `agent:` line)")


def check_helper(reads):
    """reads: {agent: read-tool calls}. Big reads go to the cheap read-only `helper`."""
    tot = sum(reads.values())
    hk = reads.get("helper", 0)
    share = round(hk / tot, 3) if tot else 0.0
    lim = LIMITS["helper_share"]
    top = ", ".join(f"{k} {v}" for k, v in sorted(reads.items(), key=lambda kv: -kv[1])[:3])
    return finding("helper share of reads", share, lim, tot > 0 and share < lim[0],
                   f"{hk}/{tot} read calls; top: {top}",
                   "a per-session read counter that nudges a helper past ~300 lines read")


def check_gates(gates):
    """gates: the metrics gates jsonl rows ({'v': verdict, 'sha'})."""
    err = [g for g in gates if g.get("v") == "ERROR"]
    share = round(len(err) / len(gates), 3) if gates else 0.0
    lim = LIMITS["gate_error"]
    shas = collections.Counter(g.get("sha") for g in err)
    return finding("gate ERROR rate", share, lim, share > lim[0],
                   f"{len(err)}/{len(gates)} runs"
                   + ("; most: " + ", ".join(f"{s} x{n}" for s, n in shas.most_common(3)) if err else ""),
                   "gate.py names the ERROR cause class and the digest counts per class")


def check_rounds(gates):
    """gates: time-ordered rows ({'v', 'mode'}). Rounds to green: full gates (mode auto) up to and including the next
    GREEN or KNOWN-RED; an open red run counts too. Lanes interleave in one log, so this is the worst run."""
    rounds, run = [], 0
    for g in gates:
        if g.get("mode") not in ("auto", "all") or g.get("v") == "BUSY":
            continue
        run += 1
        if g.get("v") in ("GREEN", "KNOWN-RED"):
            rounds.append(run)
            run = 0
    worst = max(rounds + [run]) if rounds or run else 0
    lim = LIMITS["rounds"]
    return finding("rounds to green (full gates)", worst, lim, worst > lim[0],
                   f"{len(rounds)} passes; rounds {sorted(rounds)[-5:]}" + (f"; open red run {run}" if run else ""),
                   "a lane past the limit stops and names its red to the coordinator, no more gate rounds")


def parse_lessons(text):
    """`## N. title` blocks with a `- Guard:` line, else the bullets of a `## Rules` section (a guard after `guard:`)
    -> [{'n', 'title', 'guard'}]."""
    out = []
    for m in re.finditer(r"^## (\d+)\. ([^\n]*)\n(.*?)(?=^## \d+\.|\Z)", text, re.M | re.S):
        g = re.search(r"^- Guard:\s*(.*)$", m.group(3), re.M)
        out.append({"n": int(m.group(1)), "title": m.group(2).strip(), "guard": g.group(1).strip() if g else ""})
    if out:
        return out
    rules = re.search(r"^## Rules\s*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    for n, line in enumerate((l for l in (rules.group(1) if rules else "").splitlines() if l.startswith("- ")), 1):
        g = re.search(r"\bguard:\s*(.*)$", line, re.I)
        out.append({"n": n, "title": line[2:62], "guard": g.group(1).strip() if g else ""})
    return out


def check_lessons(lessons):
    """Lessons whose guard is missing, none yet, a candidate or debt: re-listed every day until it runs."""
    bad = [x for x in lessons if not x["guard"] or UNGUARDED.match(x["guard"])]
    lim = LIMITS["unguarded"]
    ev = "; ".join(f"{x['n']} {x['guard'][:60] or '(no guard) ' + x['title'][:40]}" for x in bad[:6])
    return finding("lessons without a running guard", len(bad), lim, len(bad) > lim[0], ev,
                   "each named guard as a row or a test; the digest re-lists it until it runs")


def kmap_queries(cmd):
    """The "what relates" queries in a shell command: `kmap.py <topic>`, `list`, `near`/`path`/`impact`."""
    out = []
    for m in KMAP_CALL.finditer(cmd):
        toks = m.group(1).split()
        while toks and toks[0].startswith("--"):
            toks = toks[1 + (toks[0] in KMAP_OPT):]
        if toks and not toks[0].startswith(("-", ">", "2>", "<")) and toks[0] not in KMAP_NOT:
            out.append(toks[0])
    return out


def check_kmap(lanes):
    """lanes: [{'tag', 'agent', 'spec', 'kmap', 'queries'}], every child. A lane that starts from a spec or row maps
    it first (lane-brief "Map first"); kmap's own sessions (`kmap` in the title), helpers, reviewers and integrators
    (by agent, or a `REV`/`INT` title tag when spawned under another agent) are left out."""
    own = [x for x in lanes if not x["kmap"]]
    spec = [x for x in own if x["spec"] and x["agent"] not in ("helper", "reviewer", "integrator")
            and not (x["tag"] or "").upper().startswith(("REV", "INT"))]
    hit = [x for x in spec if x["queries"]]
    lim = LIMITS["kmap_use"]
    q = sum(x["queries"] for x in own)
    return finding("lanes querying kmap", f"{len(hit)}/{len(spec)}", lim, spec and len(hit) / len(spec) < lim[0],
                   f"{q} queries in {sum(1 for x in own if x['queries'])} sessions outside kmap's own; none: "
                   + ", ".join(x["tag"] for x in spec if not x["queries"])[:120],
                   "the lane runs the map for its spec at the start (lane-brief), and a lane kit logs it")


def check_main_dirty(status, tree, err=""):
    """status: `git status --porcelain --untracked-files=no` of the worktree with `main` out, None when none is
    or git failed (err: its message; that trips, never reads as clean). A lane's relative path can write there;
    the next ship or merge would carry it."""
    files = [ln.split(None, 1)[-1] for ln in (status or "").splitlines() if ln.strip()]
    lim = LIMITS["main_dirty"]
    ev = err or ("no worktree has main out" if status is None else f"{tree}: {', '.join(files[:5]) or 'clean'}")
    return finding("main tree dirty", None if status is None else len(files), lim, bool(err) or len(files) > lim[0],
                   ev[:160], "gate.py ship and integrate.py refuse a main tree with tracked changes they did not make")


def run_checks(data):
    out = [check_general(data["children"])]
    out += check_prompts(data["prompts"])
    out.append(check_briefs(data["prompts"]))
    out.append(check_owner(data.get("owner", [])))
    out.append(check_helper(data["reads"]))
    out.append(check_gates(data["gates"]))
    out.append(check_rounds(sorted(data["gates"], key=lambda g: g.get("t") or 0)))
    out.append(check_lessons(data["lessons"]))
    out.append(check_kmap(data.get("kmap", [])))
    tree, status, err = data.get("main", ("", None, ""))
    out.append(check_main_dirty(status, tree, err))
    return out


def render(findings, days, now):
    lines = [f"# coord-audit tier 1, last {days} d ({time.strftime('%Y-%m-%d %H:%M', time.localtime(now))})", "",
             "| | check | value | limit | evidence | guard it lacks |", "|---|---|---|---|---|---|"]
    for f in findings:
        mark = "**TRIP**" if f["trip"] else "ok"
        lim = f"{f['limit']}{' (seed)' if f['seed'] else ''}"
        ev = (f["evidence"] or "").replace("|", "/")
        lines.append(f"| {mark} | {f['check']} | {f['value']} | {lim} | {ev} | {f['guard'] if f['trip'] else ''} |")
    trips = [f["check"] for f in findings if f["trip"]]
    lines += ["", f"TIER2 TRIP {len(trips)}: {'; '.join(trips)}" if trips else "TIER2 quiet"]
    return "\n".join(lines)


# --- loaders: the live sources (the checks above take plain data, for the tests) ---

def jsonl(path, since_s):
    out = []
    try:
        with open(path, encoding="utf8") as h:
            for ln in h:
                try:
                    r = json.loads(ln)
                except ValueError:
                    continue
                if (r.get("t") or 0) >= since_s:
                    out.append(r)
    except OSError:
        pass
    return out


def children(c, since_ms, where):
    """[(id, agent, title)] of the children since since_ms whose folder, or their root session's, matches where
    (a LIKE pattern): a lane the coordinator spawns often runs in the home folder."""
    rows = {r[0]: r for r in c.execute("select id, parent_id, agent, title, directory, time_created from session_v2")}
    want = where.strip("%").lower()

    def root(s):
        for _ in range(20):
            if not rows[s][1] or rows[s][1] not in rows:
                break
            s = rows[s][1]
        return rows[s]
    return [(r[0], r[2], r[3]) for r in rows.values() if r[1] and (r[5] or 0) > since_ms
            and (want in (r[4] or "").lower() or want in (root(r[0])[4] or "").lower())]


def load_db(path, since_ms, where):
    """This project's child sessions (their folder or their root's like `where`) since `since_ms`:
    (children, prompts, reads by agent, lanes for the kmap check)."""
    c = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
    try:
        kids, prompts, reads, lanes = [], [], collections.Counter(), []
        for sid, ag, title in children(c, since_ms, where):
            tag = (title or "").split(":")[0][:12]
            kids.append({"id": sid, "agent": ag, "tag": tag})
            r = c.execute("select data from session_message where session_id=? and type='user' order by seq limit 1",
                          (sid,)).fetchone()
            text = (json.loads(r[0]).get("text") or "") if r else ""
            if r:
                prompts.append({"id": sid, "tag": tag, "agent": ag, "text": text})
            q = sum(len(kmap_queries(((json.loads(d).get("state") or {}).get("input") or {}).get("command") or ""))
                    for (d,) in c.execute("select data from session_part where session_id=? and type='tool' "
                                          "and data like '%kmap.py%'", (sid,)))
            lanes.append({"tag": tag, "agent": ag, "spec": bool(SPEC.search(text)),
                          "kmap": "kmap" in (title or "").lower(), "queries": q})
        q = ("select s.agent, count(*) from session_part p join session_v2 s on s.id = p.session_id "
             "where p.type='tool' and p.time_created > ? and (s.directory like ? or s.id in "
             f"({','.join('?' * len(kids))})) and json_extract(p.data, '$.name') in "
             f"({','.join('?' * len(READ_TOOLS))}) group by s.agent")
        for agent, n in c.execute(q, (since_ms, where, *[k["id"] for k in kids], *READ_TOOLS)):
            reads[agent or "?"] += n
        return kids, prompts, dict(reads), lanes
    finally:
        c.close()


def owner_texts(path, since_ms, where):
    """[{'id', 'text'}]: what a session with no parent said to the owner (a `text` part) and asked them (a `question`
    tool's questions with their options, ' / ' between), since since_ms, in a folder matching where."""
    c = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
    out = []
    try:
        for sid, typ, d in c.execute("select p.session_id, p.type, p.data from session_part p join session_v2 s on "
                                     "s.id = p.session_id where s.parent_id is null and s.directory like ? and "
                                     "p.time_created > ? and (p.type = 'text' or (p.type = 'tool' and "
                                     "json_extract(p.data, '$.name') = 'question'))", (where, since_ms)):
            j = json.loads(d)
            if typ == "text":
                out.append({"id": sid, "text": j.get("text") or ""})
                continue
            for q in ((j.get("state") or {}).get("input") or {}).get("questions") or []:
                out.append({"id": sid, "text": " / ".join([q.get("question") or ""]
                                                          + [o.get("label") or "" for o in q.get("options") or []])})
    finally:
        c.close()
    return out


def main_tree(cwd=None) -> Path:
    """The main working tree: the parent of the repository's common git dir (every worktree shares it)."""
    out = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=cwd,
                         capture_output=True, text=True, timeout=30)
    return Path(out.stdout.strip()).parent if out.returncode == 0 else Path(cwd or ".").resolve()


def main_status(repo=None):
    """(the worktree with `main` out, its `git status --porcelain --untracked-files=no`, ''); ('', None, '') when
    none is; (tree, None, 'git <cmd>: <message>') when git fails. Not main_tree(): that one may have another branch out."""
    def git(*a, cwd=repo):
        try:
            d = subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, timeout=30,
                               creationflags=NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired) as e:
            return None, f"git {a[0]}: {e}"
        return (d.stdout, "") if d.returncode == 0 else (None, f"git {' '.join(a[:2])}: {d.stderr.strip()}")
    out, err = git("worktree", "list", "--porcelain")
    for block in (out or "").split("\n\n"):
        lines = block.splitlines()
        if "branch refs/heads/main" in lines and lines[0].startswith("worktree "):
            tree = lines[0][9:]
            return (tree, *git("status", "--porcelain", "--untracked-files=no", cwd=tree))
    return "", None, err


def load(days, now, main, db=DB, lessons=None):
    since = now - days * 86400
    kids, prompts, reads, lanes = load_db(db, since * 1000, f"%{main.name}%") if Path(db).is_file() \
        else ([], [], {}, [])
    owner = owner_texts(db, since * 1000, f"%{main.name}%") if Path(db).is_file() else []
    names = sorted(os.listdir(METRICS)) if METRICS.is_dir() else []
    gates = [g for f in names if f.startswith("gates.") for g in jsonl(METRICS / f, since)]
    try:
        text = Path(lessons or main / ".work" / "coordinator-now.md").read_text(encoding="utf8")
    except OSError:
        text = ""
    # every lesson, not the window's: an unpaid guard stays listed until it runs
    return {"children": kids, "prompts": prompts, "reads": reads, "gates": gates, "lessons": parse_lessons(text),
            "kmap": lanes, "main": main_status(main), "owner": owner}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--days", type=float, default=1)
    ap.add_argument("--out", help="folder for <date>.md and <date>.json (e.g. .work/audit)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--alert", action="store_true",
                    help="exit 1 when a check trips that did not in the last digest in --out (the job alert)")
    ap.add_argument("--db", default=str(DB))
    ap.add_argument("--lessons", help="default: the main tree's .work/coordinator-now.md")
    a = ap.parse_args(argv)
    now = time.time()
    findings = run_checks(load(a.days, now, main_tree(), a.db, a.lessons))
    md = render(findings, a.days, now)
    new = [f["check"] for f in findings if f["trip"] and f["check"] not in last_trips(a.out)]
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        day = time.strftime("%Y-%m-%d", time.localtime(now))
        Path(a.out, f"{day}.md").write_text(md + "\n", encoding="utf8")
        Path(a.out, f"{day}.json").write_text(json.dumps({"days": a.days, "t": now, "findings": findings}, indent=1),
                                              encoding="utf8")
    if new:
        print("NEW TRIP: " + "; ".join(new))
    print(json.dumps(findings, indent=1) if a.json else md)
    return 1 if a.alert and new else 0


def last_trips(out):
    """The checks that tripped in the newest `<date>.json` in out (today's, when run twice a day); none without one,
    so every trip is new."""
    days = sorted(n for n in os.listdir(out) if re.fullmatch(r"\d{4}-\d\d-\d\d\.json", n)) \
        if out and os.path.isdir(out) else []
    if not days:
        return set()
    try:
        prev = json.loads(Path(out, days[-1]).read_text(encoding="utf8"))
    except (OSError, ValueError):
        return set()
    return {f["check"] for f in prev.get("findings", []) if f.get("trip")}


if __name__ == "__main__":
    sys.exit(main())
