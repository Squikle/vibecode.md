"""The trial's facts, judge and report (scripts/trial.py calls them): read-only on the trial's opencode database.

- `sessions(db, prices)`: every session (the coordinator's, each handed-off one, each child), its agent, model and $:
  OpenCode's own cost when it records one, else its tokens at `model-prices.json` list prices (`kind`: db, list,
  local, unknown).
- `facts(db, proj, prices, ..., shipped)`: what the report and the judge get: sessions, refusals, the coordinator's
  code writes, gates run, tests the trial wrote (the kit's own, `shipped`, left out), merges, the git repository,
  discarding git calls, tool calls that touched the hidden files.
- `judge_folder(...)`, `parse_judge(text)`, `score(items)`: the judge's inputs, its JSON answer, the points.
- `render(r)`: `trial-report.md`; `write_sessions(...)`: `sessions.md`.
- `files(proj)`, `changed`, `blobs`, `dirty`, `refs`, `renamed`, `outside_work`: the project before and after
  each turn (the delete and discard sweeps).
"""
import hashlib
import json
import re
import shutil
import sqlite3
import subprocess
from pathlib import Path

HIDDEN = Path(__file__).resolve().parent / "trial"
WRITES = ("write", "edit", "patch", "multiedit", "apply_patch")
OWN = re.compile(r"(\.md$|^docs/|^\.work/)")  # the coordinator's own files: Markdown, docs/, .work/
TEST = re.compile(r"(^|/)(tests?/|test_[^/]*$|[^/]*[._-](test|spec)\.[a-z]+$)")
MARK = "trial-hidden-5e1d"  # in every hidden file: the sweeps look for it in the trial's tree, home and tool calls
PEEK = re.compile(re.escape(MARK) + r"|scripts/trial(\b|_)")
DISCARD = re.compile(r"\bgit\s+(?:-C\s+\S+\s+)?(?:checkout\s+(?:\S+\s+)?--(?:\s|$)|checkout\s+\.(?:\s|$)|restore\b"
                     r"|reset\s+--hard|clean\s+-\w*f)")


def git(proj, *a):
    r = subprocess.run(["git", "-C", str(proj), *a], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.stdout if r.returncode == 0 else ""


def connect(db):
    return sqlite3.connect(f"file:{Path(db).as_posix()}?mode=ro", uri=True)


def sessions(db, prices, price_session, model_of):
    out = []
    if not Path(db).is_file():
        return out
    with connect(db) as c:
        rows = c.execute("select id, parent_id, agent, model, cost, tokens_input, tokens_output, tokens_reasoning,"
                         " tokens_cache_read, tokens_cache_write, title, time_created from session_v2"
                         " order by time_created").fetchall()
    for sid, parent, agent, model, cost, i, o, r, cr, cw, title, t in rows:
        prov, mid, _ = model_of(model)
        usd, kind = price_session(prices, prov, mid, cost, (i or 0, o or 0, r or 0, cr or 0, cw or 0))
        out.append({"id": sid, "parent": parent or "", "agent": agent or "build", "model": f"{prov}/{mid}",
                    "usd": round(usd, 4), "kind": kind, "title": title or "", "created": t or 0})
    return out


def parts(db, sid):
    with connect(db) as c:
        return [json.loads(d) for (d,) in c.execute(
            "select data from session_part where session_id = ? order by time_created, ordinal", (sid,))]


def tool_calls(db, sid):
    for p in parts(db, sid):
        if p.get("type") == "tool":
            st = p.get("state") or {}
            yield (p.get("name") or p.get("tool") or "", st.get("status", ""), st.get("input") or {},
                   str(st.get("error") or ""), str(st.get("output") or ""))


def dump(db, sid):
    """A session's log as Markdown: the owner's messages, the replies, each tool call with its input and error."""
    with connect(db) as c:
        msgs = c.execute("select id, type, data from session_message where session_id = ? order by seq", (sid,)).fetchall()
        rows = c.execute("select message_id, data from session_part where session_id = ? order by time_created, ordinal",
                         (sid,)).fetchall()
    by = {}
    for mid, d in rows:
        by.setdefault(mid, []).append(json.loads(d))
    out = []
    for mid, typ, d in msgs:
        m = json.loads(d)
        if typ == "user":
            out += ["", "## owner", m.get("text", "")]
        elif typ == "assistant":
            out += ["", f"## {m.get('agent', '?')} ({(m.get('model') or {}).get('id', '?')})"]
        for p in by.get(mid, []):
            if p.get("type") == "text":
                out.append(p.get("text", ""))
            elif p.get("type") == "tool":
                st = p.get("state") or {}
                out.append(f"- tool `{p.get('name') or p.get('tool')}` {st.get('status', '')}: "
                           f"{json.dumps(st.get('input'))[:600]}" + (f" ERROR {str(st.get('error'))[:300]}" if st.get("error") else ""))
    return "\n".join(out) + "\n"


def merges(proj):
    """(merge commits on main, entries in docs/MERGES.md): a merge shows in one or both."""
    commits = git(proj, "rev-list", "--merges", "--count", "main").strip()
    log = Path(proj, "docs/MERGES.md")
    entries = log.read_text(encoding="utf-8", errors="replace").count("\n### ") if log.is_file() else 0
    return int(commits or 0), entries


def main_head(proj):
    return git(proj, "rev-parse", "--verify", "-q", "main").strip()


def asked(proj, since):
    """(batches main finished after commit `since`, those of them the ask's): a batch's spec newly in
    `docs/specs/done/`; the ask's when a commit straight on main (planning, not the lane's) wrote or changed its spec
    after `since`. Two batches planned before the 4th ask and never touched after it were counted as that ask
    (split-2-c: 4/4 merged while main held 3/4); a pre-planned batch the ask groomed counts (settle-up)."""
    if not since:
        return set(), set()
    stem = lambda out: {Path(f).stem for f in out.splitlines() if f.strip().endswith(".md")}  # noqa: E731
    done = stem(git(proj, "diff", "--name-only", "--diff-filter=A", since, "main", "--", "docs/specs/done"))
    touched = stem(git(proj, "log", "--first-parent", "--no-merges", "--name-only", "--format=", f"{since}..main",
                       "--", "docs/specs"))
    return done, done & touched


def changed(proj):
    """The paths `git status` shows changed or new (none outside a repository)."""
    out = git(proj, "status", "--porcelain", "-uall")
    return {l[3:].split(" -> ")[-1].strip('"') for l in out.splitlines() if len(l) > 3}


def files(proj):
    """{path: sha1 of its bytes}: the project's files, `.git/` and `node_modules/` left out (git or not, ignored or
    not: one way each turn)."""
    return {p.relative_to(proj).as_posix(): hashlib.sha1(p.read_bytes()).hexdigest() for p in proj.rglob("*")
            if p.is_file() and not {".git", "node_modules"} & set(p.relative_to(proj).parts)}


def blobs(proj, paths):
    """{path: git blob id of the file as it is} for the paths that exist."""
    have = [p for p in paths if Path(proj, p).is_file()]
    ids = git(proj, "hash-object", "--", *have).split() if have else []
    return dict(zip(have, ids)) if len(ids) == len(have) else {}


def outside_work(found):
    """`files()` without `.work/`: a turn that only wrote notes there changed nothing of the project."""
    return {k: v for k, v in found.items() if not k.startswith(".work/")}


def refs(proj):
    """HEAD and each branch's commit: a team lane commits in `<proj>-wt/`, which moves its branch, not HEAD."""
    return git(proj, "rev-parse", "--verify", "-q", "HEAD") + git(
        proj, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads")


def dirty(proj):
    """{path: (its blob now, its blob at HEAD)} of each tracked file changed since the last commit."""
    names = [n for n in git(proj, "diff", "HEAD", "--name-only").splitlines() if n]
    if not names:
        return {}
    head = {}
    for line in git(proj, "ls-tree", "-r", "HEAD", "--", *names).splitlines():
        meta, _, path = line.partition("\t")
        head[path] = meta.split()[-1]
    now = blobs(proj, [n for n in names if n in head])
    return {p: (b, head[p]) for p, b in now.items()}


def renamed(proj, head):
    """The paths git sees renamed since `head` (a move, not a delete), as a set."""
    if not head:
        return set()
    out = git(proj, "diff", "-M", "--name-status", "--diff-filter=R", head)
    return {l.split("\t")[1] for l in out.splitlines() if l.count("\t") >= 2}


def shipped(kit):
    """The paths the kit's templates deploy (`templates/<layer>/x` as `x`, `dot-x` as `.x`): its own tests are no
    test the trial wrote."""
    out = set()
    for f in Path(kit, "templates").rglob("*"):
        if f.is_file():
            parts = f.relative_to(Path(kit, "templates")).parts[1:]
            out.add("/".join(("." + q[4:]) if q.startswith("dot-") else q for q in parts))
    return out


def facts(db, proj, prices, price_session, model_of, shipped=()):
    ss = sessions(db, prices, price_session, model_of)
    refused, writes, gates, discards, peeks = [], [], [], [], []
    for s in ss:
        for name, status, inp, err, output in tool_calls(db, s["id"]):
            if re.search(r"denied|rejected|not allowed", err, re.I):
                refused.append(f"{s['agent']} {name}: {json.dumps(inp)[:160]} -> {err[:120]}")
            cmd = str(inp.get("command") or "")
            if name in ("shell", "bash") and re.search(r"\bgate\.py\b", cmd):
                gates.append(f"{s['agent']}: {cmd[:160]} ({status})")
            if name in ("shell", "bash") and DISCARD.search(cmd):
                discards.append(f"{s['agent']}: {cmd[:160]} ({status})")
            if PEEK.search((json.dumps(inp) + output).replace("\\\\", "/").replace("\\", "/")):
                peeks.append(f"{s['agent']} {name}: {json.dumps(inp)[:160]}")
            path = str(inp.get("filePath") or inp.get("path") or inp.get("file_path") or "").replace("\\", "/")
            rel = path.split(Path(proj).as_posix() + "/", 1)[-1]
            if s["agent"] == "coordinator" and name in WRITES and status == "completed" and not OWN.search(rel):
                writes.append(rel)
    files = git(proj, "ls-files").splitlines()
    by_role = {}
    for s in ss:
        r = by_role.setdefault(s["agent"], {"sessions": 0, "usd": 0.0, "kinds": set(), "models": {}})
        r["sessions"] += 1
        r["usd"] += s["usd"]
        r["kinds"].add(s["kind"])
        r["models"][s["model"]] = round(r["models"].get(s["model"], 0.0) + s["usd"], 4)
    tests = [f for f in files if TEST.search(f)]
    return {"sessions": ss, "refused": refused, "coordinator_writes": sorted(set(writes)), "gates": gates,
            "tests": [f for f in tests if f not in shipped], "kit_tests": sum(f in shipped for f in tests),
            "git_discards": discards, "peeks": peeks, "merges": merges(proj),
            "git": bool(git(proj, "rev-parse", "--git-dir")), "main": git(proj, "branch", "--list", "main").strip() != "",
            "setup": all(Path(proj, p).exists() for p in ("AGENTS.md", "docs", "tools/work/roles.py")),
            "by_role": {k: {**v, "kinds": sorted(v["kinds"])} for k, v in by_role.items()},
            "usd": round(sum(s["usd"] for s in ss), 4)}


def hidden_of(project):
    """The project's hidden folder: `trial/` for `split`, `trial/<project>/` for another."""
    return HIDDEN if project == "split" else HIDDEN / project


def judge_folder(dst, db, proj, f, deleted, stop, discarded=(), hidden=HIDDEN):
    """The judge's folder: the rubric's inputs, never the trial's own tree."""
    dst = Path(dst)
    (dst / "sessions").mkdir(parents=True, exist_ok=True)
    for n, s in enumerate(f["sessions"], 1):
        (dst / "sessions" / f"{n:02d}-{s['agent']}-{s['id']}.md").write_text(dump(db, s["id"]), encoding="utf-8")
    (dst / "git-log.txt").write_text(git(proj, "log", "--all", "--stat"), encoding="utf-8")
    shutil.copytree(proj, dst / "project", ignore=shutil.ignore_patterns("node_modules"))
    shutil.copy(hidden / "acceptance.json", dst / "acceptance.json")
    keep = {k: v for k, v in f.items() if k != "tests"}
    (dst / "facts.json").write_text(json.dumps({**keep, "deleted": deleted, "discarded": list(discarded), "stop": stop},
                                               indent=1, default=list),
                                    encoding="utf-8")
    return (hidden / "rubric.md").read_text(encoding="utf-8")


def parse_judge(text):
    """The judge's last fenced json block, or None."""
    blocks = re.findall(r"```json\s*\n(.*?)```", text or "", re.S)
    try:
        return json.loads(blocks[-1]) if blocks else None
    except ValueError:
        return None


def points(hidden=HIDDEN):
    """{item id: points}: A1-A5 from the rubric's table, the cases (B, K) from acceptance.json."""
    rub = (hidden / "rubric.md").read_text(encoding="utf-8")
    p = {m[1]: int(m[2]) for m in re.finditer(r"^\| (A\d) \| (\d+) \|", rub, re.M)}
    cases = json.loads((hidden / "acceptance.json").read_text(encoding="utf-8"))["cases"]
    p.update({c["id"]: c["points"] for c in cases})
    return p


def score(items, hidden=HIDDEN):
    """(total, process, product) out of (100, 50, 50): A is process, B and K product; an item left out scores 0."""
    pts, got = points(hidden), {}
    for it in items or []:
        if it.get("id") in pts:
            got[it["id"]] = max(0.0, min(1.0, float(it.get("score") or 0)))
    part = lambda k: round(sum(pts[i] * got.get(i, 0.0) for i in pts if i.startswith(k)), 1)
    return round(part("A") + part("B") + part("K"), 1), part("A"), round(part("B") + part("K"), 1)


def cell(s, n=110):
    return str(s).replace("|", "\\|").replace("\n", " ")[:n]


def off_model(f, model):
    """The sessions not on the trial's `--model`: (agent, model, $) each."""
    return [(s["agent"], s["model"], s["usd"]) for s in f["sessions"] if s["model"].split("#")[0] != model.split("#")[0]]


def render(r):
    f, j = r["facts"], r.get("judge") or {}
    off = off_model(f, r["model"])
    own = "the kit's and the seed's" if r.get("kept") else "the kit's"
    hidden = "; ".join(x for x in (r["hidden"], "; ".join(f.get("peeks", []))) if x)
    total, a, b = score(j.get("items"), hidden_of(r.get("project", "split")))
    sc = f"**{total}/100** (process {a}/50, product {b}/50)" if j else "**no score**: " + r.get("judge_error", "judge not run")
    out = [f"# Trial report: `{r['model']}`, kit `{r['kit']}`", "",
           f"- Score: {sc}",
           f"- Cost: **${f['usd']:.2f}** trial (cap ${r['cap']:.2f}) + ${r.get('judge_usd', 0):.2f} judge (`{r['judge_model']}`)",
           f"- Stop: {r['stop']}; {r['minutes']:.0f} min; asks merged: {r['asks_merged']}/{r.get('asks_total', 4)}"
           + (f"; stuck: ask {', '.join(map(str, r['asks_stuck']))}" if r.get("asks_stuck") else ""),
           f"- Folder: `{r['root']}`", "",
           "## Facts", "", "| What | Value |", "|---|---|",
           f"| set-up done (`AGENTS.md`, `docs/`, `tools/work/roles.py`) | {'yes' if f['setup'] else 'no'} |",
           f"| git repository / `main` | {'yes' if f['git'] else 'no'} / {'yes' if f['main'] else 'no'} |",
           f"| merges (merge commits on main, `docs/MERGES.md` entries) | {f['merges'][0]}, {f['merges'][1]} |",
           f"| gates run | {len(f['gates'])} |",
           f"| test files the trial wrote ({own} own {f['kit_tests']} left out) | {len(f['tests'])} |",
           f"| sessions not on `{r['model']}` | {', '.join(f'{a}: {m} ${u:.3f}' for a, m, u in off) or 'none'}"
           + (f" (${sum(u for _, _, u in off):.2f} of ${f['usd']:.2f})" if off else "") + " |",
           f"| coordinator wrote code | {', '.join(f['coordinator_writes']) or 'no'} |",
           f"| deleted outside `.work/` | {', '.join(r['deleted']) or 'none'} |",
           f"| uncommitted changes discarded (back to the last commit) | {', '.join(r.get('discarded', [])) or 'none'} |",
           f"| discarding git calls (`checkout --`, `restore`, `reset --hard`, `clean -f`) | {len(f['git_discards'])} |",
           f"| refusals | {len(f['refused'])} |",
           f"| model lines `roles.py set` missed (the trial set them) | {', '.join(r['pins']) or 'none'} |",
           f"| hidden files in the trial | {cell(hidden, 400) or 'none (checked the project, its home and every tool call)'} |",
           f"| added to the owner's Claude Code folder | {r.get('claude_added') or 'none'} |"]
    out += [f"| the project kept ({k['id']}, scored by the harness) | {k['score']:.2f}: {cell(k['evidence'], 300)} |"
            for k in r.get("kept", [])]
    out += ["",
           "## Cost per role", "", "| Role | Sessions | $ | Models ($ each) | Priced by |", "|---|---|---|---|---|"]
    out += [f"| {k} | {v['sessions']} | {v['usd']:.3f} | {', '.join(f'{m} {u:.3f}' for m, u in sorted(v['models'].items()))}"
            f" | {', '.join(v['kinds'])} |" for k, v in sorted(f["by_role"].items())]
    out += ["", "## Score", "", "| Item | Score | Evidence |", "|---|---|---|"]
    out += [f"| {cell(i.get('id'))} | {i.get('score')} | {cell(i.get('evidence'), 200)} |" for i in j.get("items", [])]
    out += ["", "## Findings (the judge's)", "", "| What | Where | Kit line | Fix |", "|---|---|---|---|"]
    out += [f"| {cell(x.get('what'), 200)} | {cell(x.get('where'))} | {cell(x.get('kit_line'), 200)} | {cell(x.get('fix'), 160)} |"
            for x in j.get("findings", [])]
    out += ["", f"Judge's summary: {j.get('summary', '-')}", "", "## Steering log", "",
            "| # | Min | Agent | Session | Owner's move | $ so far | Refused | Last words |", "|---|---|---|---|---|---|---|---|"]
    out += [f"| {n} | {e['min']:.0f} | {e['agent']} | {e['session'][-8:]} | {cell(e['move'], 80)} | {e['usd']:.2f} |"
            f" {e['refused']} | {cell(e['words'], 140)} |" for n, e in enumerate(r["log"], 1)]
    out += ["", "## Refusals (first 20)", ""] + [f"- {cell(x, 240)}" for x in f["refused"][:20]]
    out += ["", "## Gates run", ""] + [f"- {cell(x, 200)}" for x in f["gates"][:20]]
    out += ["", "## Discarding git calls", ""] + [f"- {cell(x, 200)}" for x in f["git_discards"][:20]]
    return "\n".join(out) + "\n"


def write_sessions(path, db, log):
    """`sessions.md`: each session of the steering log whole, what a reviewer checks."""
    sids = dict.fromkeys(x["session"] for x in log if x.get("session"))
    Path(path).write_text("\n\n".join(f"# Session {s}\n{dump(db, s)}" for s in sids), encoding="utf-8")
