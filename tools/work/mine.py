#!/usr/bin/env python3
"""The routine miner: which routines agents redo by hand, from opencode's own database (read-only), ranked
by what they cost, so each one done by hand 3 times becomes a `flow` verb, a `tools/` command, a prompt or a digest.

python3 -I -X utf8 tools/work/mine.py [--days 7] [--roles coordinator,builder] [--project <name>] [--db <opencode.db>]
                                      [--work <main tree>/.work] [--top 30] [--dry]

`--project`: the word a session's directory holds (default: the main tree's folder name).

- A routine is a call's normalized shape (`shape`): shas, numbers, session ids, worktree and batch names and long strings
  become placeholders; a shell call keys by its scripts, verbs and commands, a read by its path, a spawn by its agent and
  its prompt's opening (the template).
- Cost = chars written (the call's input) + chars read back (its output); rank = cost x sessions (a spawn's: the
  children it started). A candidate is done `MIN_TIMES`+ times (one coordinator session may do it 60 times), of a kind:
    a  a shell routine done by hand          -> a `flow` verb or a `tools/` command
    b  the same file read by many sessions   -> into the role's prompt, or a smaller digest
    c  a spawn prompt typed again            -> a `flow prompt` template
    d  a `tools/` command's long output      -> a quieter mode
- `.work/flow/known.json` ({"<id or routine>": "scripted: <command>" | "rejected: <reason>" | "watch"}) settles one: it
  surfaces again only when `watch` or `scripted` grows to `GROW`x its rank when settled (`baseline.json`; a scripted
  routine still done by hand means the script is not used); `rejected` never. The first run (no known.json) seeds it:
  all below the top `--top` are `watch` (`seed`).
- Writes `.work/flow/candidates.json` and `candidates.md`; sets today's row of `.work/flow/metrics.csv` (`METRICS`:
  the hand-typed share must fall); flags a `flow.py` verb unused `STALE_DAYS` days (curator).
- Prints one summary line and the top `SHOWN` new candidates as `SCRIPT? <id> <routine> <calls>/<sessions> <k chars>`
  (`<id>`: `rid`), shown by the alive-alarm plugin (`.opencode/plugins/alive-alarm.js`) till settled, on a change of
  their set, once a day. Exit 0 (2: usage).
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)
import collections
import csv
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # `-I` leaves it off
import role_data  # noqa: E402  (pi's sessions beside opencode's: `connect`)

HERE = Path(__file__).resolve().parent
MIN_TIMES = 3          # a routine done by hand 3 times becomes a verb
GROW = 2.0             # a settled `watch`/`scripted` routine surfaces again at this many times its settled rank
LONG_OUT = 3000        # chars read back per call above which a `tools/` command wants a quieter mode (kind d)
STALE_DAYS = 14        # a `flow` verb unused this long is stale
SHOWN = 3              # SCRIPT? lines
ROLES = ("coordinator", "builder", "reviewer", "integrator", "architect", "librarian", "designer", "pregroomer",
         "product", "planner", "helper", "explore")
TITLE_ROLE = (("review", "reviewer"), ("integrat", "integrator"), ("architect", "architect"), ("librarian", "librarian"),
              ("designer", "designer"), ("pregroom", "pregroomer"), ("product", "product"), ("plan", "planner"),
              ("helper", "helper"), ("explore", "explore"))
FIXED_WORK = {"ci", "watch", "jobs", "flow", "lts", "research", "plan", "design", "groom", "telemetry", "audit", "kmap",
              "vault"}  # `.work/<dir>` that is no batch's
METRICS = ["date", "days", "sessions", "calls", "shell_calls", "tools_share", "flow_share", "prompt_chars_per_spawn",
           "readback_per_session"] + [f"oneoff_{r}" for r in ROLES]
SH_TOKENS = re.compile(
    r"tools[/\\][\w/\\.-]+\.(?:py|mjs|js|ps1|sh)(?:\s+[a-z][\w-]*)?"   # a repo script and its verb
    r"|\.work[/\\][\w.-]+(?:[/\\][\w.-]+)?"                                # a .work file
    r"|\bgit\s+(?:-C\s+\S+\s+)?[a-z][\w-]*|\bssh\s+\w+|\bnpm\s+run\s+\w+|\bnpx\s+[\w@/.-]+|\bdocker\s+\w+"
    r"|\b(?:cat|tail|head|grep|rg|sed|awk|find|wc|jq|curl)\b(?:\s+-[\w-]+)?"   # a shell tool and its first flag
    r"|\bpytest\b|\bplaywright\b|\bnvidia-smi\b|\bopencode\s+[a-z]+"
    r"|\b(?:Get|Set|Add|Select|Remove|New|Start|Stop|Test|ConvertFrom|ConvertTo|Measure|Sort|Where|Invoke|Copy|Move|"
    r"Out|Write)-[A-Z]\w+")
FILE_TOKEN = re.compile(r"[\w.:/\\-]*[\w-]\.(?:md|jsonl?|csv|log|txt|py|tsx?|m?js|ya?ml|toml|ps1|sh)\b")
TOOL_CMD = re.compile(r"tools[/\\][\w/\\.-]+\.(?:py|mjs|js|ps1|sh)")
FLOW_VERB = re.compile(r"\bflow\.py\s+([a-z][\w-]*)")


def opencode_db() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME") or "")  # relative: invalid (XDG spec); `/x`: absolute to Node
    return (base if base.root else Path.home() / ".local" / "share") / "opencode" / "opencode.db"


def main_work() -> Path:
    """`<main tree>/.work`: the parent of this checkout's git common dir."""
    try:
        common = subprocess.run(["git", "-C", str(HERE), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        common = ""
    return (Path(common).parent if common else HERE.parents[1]) / ".work"


def role_of(title: str | None, parent: str | None) -> str:
    t = (title or "").lower()
    return next((r for word, r in TITLE_ROLE if word in t), "coordinator" if parent is None else "builder")


def norm(text: str, project: str = "") -> str:
    """Placeholders for what differs between two runs of one routine; `project`: the checkout's folder name, whose
    paths (and its `<project>-wt/<tree>` worktrees') are cut to the repo-relative part."""
    t = text.replace("\\", "/")
    if not project:
        return generic(t)
    t = re.sub(rf"(?i)[a-z]:/[\w./ -]*?/{re.escape(project)}(?:-wt/[\w.-]+)?/", "", t)   # C:/src/demo-wt/x/
    t = re.sub(rf"(?:~|/(?:Users|home)/[\w.-]+)(?:/[\w. -]+)*?/{re.escape(project)}(?:-wt/[\w.-]+)?/", "", t)
    t = re.sub(rf"{re.escape(project)}-wt/[\w.-]+", f"{project}-wt/<wt>", t)
    return generic(t)


def generic(t: str) -> str:
    t = re.sub(r"\.work/([\w.-]+)/", lambda m: m[0] if m[1] in FIXED_WORK else ".work/<batch>/", t)
    t = re.sub(r"\bses_[A-Za-z0-9]{6,}", "<ses>", t)
    t = re.sub(r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b", "<sha>", t)
    t = re.sub(r"(['\"])[^'\"\n]{40,}\1", r"\1<str>\1", t)
    return re.sub(r"\b\d+\b", "<n>", t)  # a number alone; `e2e.lock` stays


def shape(tool: str, inp: dict, project: str = "") -> tuple[str, str]:
    """(routine key, the example to show) of one call."""
    if tool == "shell":
        cmd = str(inp.get("command") or "")
        seen = list(dict.fromkeys(norm(re.sub(r"^git -C \S+ ", "git ", re.sub(r"\s+", " ", t)), project)
                                  for t in SH_TOKENS.findall(cmd)))  # `git -C <tree> log` is `git log`
        files = [f for f in dict.fromkeys(norm(f, project).lstrip("/") for f in FILE_TOKEN.findall(cmd))
                 if not any(s.split()[0].endswith(f) or f.endswith(s.split()[0]) for s in seen)]
        seen = seen[:4] + files[:5 - min(4, len(seen))]  # what it runs, then what it reads
        head = " ".join(norm(cmd, project).split()[:2]) or "?"
        return "sh: " + (" + ".join(seen[:5]) if seen else head[:40]), cmd
    if tool == "read":
        path = str(inp.get("path") or inp.get("filePath") or "")
        return "read: " + norm(path, project), path
    if tool == "subagent":
        if inp.get("sessionID"):
            return f"spawn: {inp.get('agent') or '?'} (follow-up)", str(inp.get("prompt") or "")
        prompt = str(inp.get("prompt") or "")
        brief = re.search(r"[\w-]+-brief\.md|(?:[A-Za-z]:/)?[\w-]+/[\w./-]+\.md", prompt.replace("\\", "/"))  # the brief it names
        opening = norm(brief[0], project) if brief else " ".join(norm(prompt, project).split())[:70]
        return f"spawn: {inp.get('agent') or '?'} | {opening}", prompt
    return tool, json.dumps(inp)[:200]


def kind_of(key: str, read_per_call: float) -> str | None:
    """a, b, c or d (module doc), None for no candidate."""
    if key.startswith("read: "):
        return None if "<" in key else "b"  # one file; `.work/<batch>/report.md` is each batch's own
    if key.startswith("spawn: "):
        return None if key.endswith("(follow-up)") else "c"
    if not key.startswith("sh: "):
        return None
    scripted = all(TOOL_CMD.match(p) or p.startswith(".work/") for p in key[4:].split(" + "))
    if scripted:
        return "d" if read_per_call >= LONG_OUT else None
    return "a"


def back_chars(state: dict) -> int:
    content, err = state.get("content"), state.get("error")
    n = sum(len(str(c.get("text") or c.get("data") or "")) for c in content if isinstance(c, dict)) \
        if isinstance(content, list) else len(str(content or ""))
    return n + (len(str(err.get("message") or "")) if isinstance(err, dict) else len(str(err or "")))


def mine(db: Path, days: float, roles: set[str] | None = None, project: str = "",
         now: float | None = None) -> dict:
    """The window's clusters, its metrics and every `flow.py` verb's uses over the last `STALE_DAYS` days."""
    now = now or time.time()
    since, since_verbs = (now - days * 86400) * 1000, (now - STALE_DAYS * 86400) * 1000
    con = role_data.connect(db)
    try:
        sess = {sid: role_of(title, parent) for sid, title, parent in con.execute(
            "select id, title, parent_id from session_v2 where directory like ?", (f"%{project}%",))}
        sess = {s: r for s, r in sess.items() if not roles or r in roles}
        rows = con.execute("select session_id, data, time_created from session_part where type = 'tool' "
                           "and time_created > ?", (min(since, since_verbs),)).fetchall()
    finally:
        con.close()
    agg: dict[str, dict] = {}
    verbs: collections.Counter = collections.Counter()
    role_sh = collections.defaultdict(list)       # role -> its shell calls' keys
    m = {"calls": 0, "shell": 0, "tools": 0, "flow": 0, "spawns": 0, "prompt": 0, "back": 0, "sessions": set()}
    for sid, data, at in rows:
        if sid not in sess:
            continue
        try:
            j = json.loads(data)
        except ValueError:
            continue
        state = j.get("state") or {}
        inp, tool = state.get("input") or {}, j.get("name") or j.get("tool") or "?"
        if tool == "shell":
            verbs.update(v for v in FLOW_VERB.findall(str(inp.get("command") or "")) if at > since_verbs)
        if at <= since:
            continue
        key, example = shape(tool, inp, project)
        wrote, back = len(json.dumps(inp, ensure_ascii=False)), back_chars(state)
        a = agg.setdefault(key, {"calls": 0, "written": 0, "read": 0, "sessions": set(), "roles": collections.Counter(),
                                 "examples": []})
        a["calls"] += 1
        a["written"] += wrote
        a["read"] += back
        a["sessions"].add(sid)
        a["roles"][sess[sid]] += 1
        if example and len(a["examples"]) < 2 and example[:200] not in a["examples"]:
            a["examples"].append(example[:200])
        m["calls"] += 1
        m["back"] += back
        m["sessions"].add(sid)
        if tool == "shell":
            cmd = str(inp.get("command") or "")
            m["shell"] += 1
            m["tools"] += bool(TOOL_CMD.search(cmd))
            m["flow"] += bool(FLOW_VERB.search(cmd))
            role_sh[sess[sid]].append(key)
        elif tool == "subagent" and not inp.get("sessionID"):
            m["spawns"] += 1
            m["prompt"] += len(str(inp.get("prompt") or ""))
    clusters = []
    for key, a in agg.items():
        cost = a["written"] + a["read"]
        n = a["calls"] if key.startswith("spawn: ") else len(a["sessions"])  # each spawn starts a session
        clusters.append({"routine": key, "kind": kind_of(key, a["read"] / a["calls"]), "calls": a["calls"],
                         "sessions": n, "written": a["written"], "read": a["read"], "cost": cost, "rank": cost * n,
                         "roles": dict(a["roles"].most_common(4)), "examples": a["examples"]})
    clusters.sort(key=lambda c: (-c["rank"], c["routine"]))
    once = {k for k, a in agg.items() if a["calls"] == 1}
    return {"clusters": clusters, "verbs": dict(verbs), "metrics": metrics_row(m, role_sh, once, days, now)}


def metrics_row(m: dict, role_sh: dict, once: set, days: float, now: float) -> dict:
    share = lambda a, b: f"{a / b:.3f}" if b else ""
    row = {"date": time.strftime("%Y-%m-%d", time.localtime(now)), "days": f"{days:g}",
           "sessions": len(m["sessions"]), "calls": m["calls"], "shell_calls": m["shell"],
           "tools_share": share(m["tools"], m["shell"]), "flow_share": share(m["flow"], m["shell"]),
           "prompt_chars_per_spawn": round(m["prompt"] / m["spawns"]) if m["spawns"] else "",
           "readback_per_session": round(m["back"] / len(m["sessions"])) if m["sessions"] else ""}
    for r in ROLES:
        keys = role_sh.get(r, [])
        row[f"oneoff_{r}"] = share(sum(k in once for k in keys), len(keys))
    return row


def load_json(path: Path) -> dict:
    try:
        got = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def rid(routine: str) -> str:
    """A routine's short stable id: shown in the `SCRIPT?` line and the md, a known.json key too."""
    return hashlib.sha1(routine.encode("utf-8")).hexdigest()[:8]


def said_of(known: dict, routine: str) -> str | None:
    """known.json's text for a routine, keyed by the routine or by its id; None when not settled."""
    return None if (got := known.get(routine, known.get(rid(routine)))) is None else str(got)


def settle(clusters: list[dict], known: dict, baseline: dict) -> tuple[list[dict], dict]:
    """The candidates, each with its `status` (new, growing, known), and the baseline with every newly settled rank."""
    out, base = [], dict(baseline)
    for c in clusters:
        if not c["kind"] or c["calls"] < MIN_TIMES:
            continue
        said = said_of(known, c["routine"])
        if said is None:
            status = "new"
        else:  # the rank when settled; settling it again (a new text) starts over
            if not isinstance(base.get(c["routine"]), list) or base[c["routine"]][0] != said:
                base[c["routine"]] = [said, c["rank"]]
            grows = not said.startswith("rejected") and c["rank"] >= GROW * max(base[c["routine"]][1], 1)
            status = "growing" if grows else "known"
        out.append({**c, "id": rid(c["routine"]), "status": status, "known": said})
    return out, base


def stale_verbs(verbs_used: dict, seen: dict, today: str) -> tuple[list[str], dict]:
    """`flow.py` verbs first seen `STALE_DAYS`+ days ago and unused since; `seen` gains today's new verbs."""
    sys.path.insert(0, str(HERE))
    try:
        import flow  # noqa: E402  (its VERBS)
    finally:
        sys.path.remove(str(HERE))
    seen = {**{v: today for v in flow.VERBS}, **{v: d for v, d in seen.items() if v in flow.VERBS}}
    cut = time.strftime("%Y-%m-%d", time.localtime(time.mktime(time.strptime(today, "%Y-%m-%d")) - STALE_DAYS * 86400))
    return sorted(v for v, d in seen.items() if d <= cut and not verbs_used.get(v)), seen


def script_line(c: dict) -> str:
    return f"SCRIPT? {c['id']} {c['routine'][:90]} {c['calls']}/{c['sessions']} {c['cost'] // 1000}k chars"


def nag(cands: list[dict], n: int = 10) -> list[dict]:
    """The candidates to settle, in the order the plugin shows them: the coordinator's top one first (its routines live
    in few sessions and rank low), then by rank. The plugin drops one whose known.json text is no longer `known`."""
    live = [c for c in cands if c["status"] != "known"]
    lead = [c for c in live if next(iter(c["roles"]), "") == "coordinator"][:1]
    return [{"routine": c["routine"], "id": c["id"], "status": c["status"], "known": c["known"],
             "line": script_line(c)} for c in (lead + [c for c in live if c not in lead])[:n]]


def seed(cands: list[dict], top: int) -> dict:
    """The first run's known.json (one project's first real run had 636 `new`): every candidate below the top
    `top` by rank is `watch`, so a SCRIPT? line is news; the nag's lead (the coordinator's own) stays new. A watched one
    comes back as `growing` at `GROW`x its rank of this run."""
    keep = {c["routine"] for c in cands[:top]} | {n["routine"] for n in nag(cands, 1)}
    return {c["routine"]: "watch" for c in cands if c["routine"] not in keep}


def shown(work: Path, n: int = SHOWN) -> list[str]:
    """The SCRIPT? lines a turn shows: the nag's top `n` whose known.json text is the run's (a new one settled, or a `growing`
    one settled anew, drops at once). The twin of `tools/work/alive.mjs`'s `scripts`, which the plugin calls."""
    nags = load_json(work / "flow" / "candidates.json").get("nag") or []
    known = load_json(work / "flow" / "known.json")
    return [c["line"] for c in nags if said_of(known, c["routine"]) == c.get("known")][:n]


def report(cands: list[dict], stale: list[str], row: dict, top: int) -> str:
    live = [c for c in cands if c["status"] != "known"]
    lines = [f"# Routine candidates, {row['date']} ({row['days']} days, {row['sessions']} sessions, {row['calls']} calls)",
             "", f"{len(live)} to settle ({sum(c['status'] == 'new' for c in live)} new, "
             f"{sum(c['status'] == 'growing' for c in live)} growing), {len(cands) - len(live)} settled. Settle one in "
             "`.work/flow/known.json`: `\"<id or routine>\": \"scripted: <command>\" | \"rejected: <reason>\" | \"watch\"`.",
             "Kinds: a shell routine -> verb; b file re-read -> prompt/digest; c spawn prompt -> template; "
             "d long output -> quieter mode."]
    cell = lambda s: s.replace("|", "\\|").replace("\n", " ").replace("`", "'")[:120]

    def table(rows: list[dict]) -> list[str]:
        out = ["", "| # | id | status | kind | routine | calls | sessions | k chars | roles | examples |",
               "|---|---|---|---|---|---|---|---|---|---|"]
        for k, c in enumerate(rows, 1):
            roles = ", ".join(f"{r} {n}" for r, n in c["roles"].items())
            ex = " ; ".join(f"`{cell(e)}`" for e in c["examples"])
            out.append(f"| {k} | `{c['id']}` | {c['status']} | {c['kind']} | `{cell(c['routine'])}` | {c['calls']} | "
                       f"{c['sessions']} | {c['cost'] // 1000} | {roles} | {ex} |")
        return out

    lines += table(live[:top])
    lines += ["", "## The coordinator's own (it makes most of the calls)"]
    lines += table([c for c in live if next(iter(c["roles"]), "") == "coordinator"][:10])
    lines += ["", "## Stale `flow` verbs (unused %d days)" % STALE_DAYS, "", ", ".join(stale) or "none", "",
              "## Today's metrics", "", ", ".join(f"{k}={v}" for k, v in row.items() if v != "")]
    return "\n".join(lines) + "\n"


def put_metrics(path: Path, row: dict) -> None:
    """Today's row replaces an earlier one of the same date (one row a day)."""
    rows = []
    if path.is_file():
        with path.open(encoding="utf-8", newline="") as f:
            rows = [r for r in csv.DictReader(f) if r.get("date") != row["date"]]
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=METRICS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows + [row])


def write(work: Path, name: str, text: str) -> None:
    path = work / "flow" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def run(db: Path, work: Path, days: float = 7, roles: set[str] | None = None, project: str = "", top: int = 30,
        dry: bool = False, now: float | None = None) -> list[str]:
    now = now or time.time()
    got = mine(db, days, roles, project, now)
    flow_dir, dump = work / "flow", lambda d: json.dumps(d, indent=1, ensure_ascii=False) + "\n"
    known = load_json(flow_dir / "known.json")
    if not dry and not (flow_dir / "known.json").is_file():  # the first run seeds it: the long tail is no news
        known = seed(settle(got["clusters"], {}, {})[0], top)
        write(work, "known.json", dump(known))
    cands, base = settle(got["clusters"], known, load_json(flow_dir / "baseline.json"))
    stale, seen = stale_verbs(got["verbs"], load_json(flow_dir / "verbs.json"), got["metrics"]["date"])
    row, nags = got["metrics"], nag(cands)
    if not dry:
        write(work, "candidates.json", dump({"at": time.strftime("%Y-%m-%dT%H:%M", time.localtime(now)), "days": days,
                                             "roles": sorted(roles or []), "metrics": row, "stale": stale,
                                             "nag": nags, "candidates": cands}))
        write(work, "candidates.md", report(cands, stale, row, top))
        write(work, "baseline.json", dump(base))
        write(work, "verbs.json", dump(seen))
        put_metrics(flow_dir / "metrics.csv", row)
    new = [c for c in cands if c["status"] == "new"]
    grow = sum(c["status"] == "growing" for c in cands)
    out = [f"flow-mine {row['date']}: {row['calls']} calls in {row['sessions']} sessions, {len(new)} new and {grow} "
           f"growing candidates, {len(stale)} stale verbs; {flow_dir / 'candidates.md'}"]
    return out + [n["line"] for n in nags[:SHOWN]] + [f"STALE flow verb: {v}" for v in stale]


def main(argv: list[str]) -> int:
    opts, args = {}, list(argv)
    while args:
        flag = args.pop(0)
        if flag == "--dry":
            opts[flag] = True
        elif flag in ("--days", "--roles", "--project", "--db", "--work", "--top") and args:
            opts[flag] = args.pop(0)
        else:
            print(__doc__.split("\n\n")[1], file=sys.stderr)
            return 2
    work = Path(opts["--work"]) if "--work" in opts else main_work()
    project = opts.get("--project") or work.parent.name
    roles = set(opts["--roles"].split(",")) if opts.get("--roles") else None
    db = Path(opts["--db"]) if "--db" in opts else opencode_db()
    if not role_data.have_db(db):
        print(f"flow-mine: no opencode database at {db}")
        return 0
    print("\n".join(run(db, work, float(opts.get("--days", 7)), roles, project, int(opts.get("--top", 30)),
                        bool(opts.get("--dry")))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
