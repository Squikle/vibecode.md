"""What agents read: the KB of tool results per session, by class (the reads a doc split or a map would save).

Usage: python3 -I -X utf8 tools/work/reads.py [--db <opencode.db>] [--since 14d] [--lanes 10] [--top 5]
                                              [--root <main tree>] [name=<session id> ...]
  No names: the `--lanes` newest builder sessions that ran `gate.py run` and name a batch merged on `main` (`git log
  --merges`) in their title or brief, and the newest session with 10+ tool calls of each role in OTHERS. Prints per
  session the KB by class, then per role the start KB, the median KB per job (one session is one job) and the `--top`
  heaviest files, then per class the KB, whole reads and repeats.

A tool result's text is `session_part.data` `state.content[].text` in the opencode database (read-only, through
`role_data`, which also gives each session's role); `opencode session export` reads the same store. Classes: `start`
(AGENTS.md, `docs/HANDOVER.md`, `docs/PLANNING.md`, `docs/workflow/*.md`, `tools/work/*.md`), `docs` (by file), `specs`,
`architecture` (`docs/architecture/`), `code:<folder>` (its top two folders; `code:other`: a top file or a path
relative to a folder the call moved into), `work` (`.work/`), `overflow` (a full output opencode
saved past its cap, read back), `scratch` (a temp file), tool output `gate`, `tests`, `git`, `map` (map.py, kmap, find.py), `search` (git grep,
rg, grep and their shell twins, the grep tool), `shell`; `helper` (a subagent's answer), `edit`, `web`, `other`. A
shell `cat`, `type`, `gc` or `find.py --section <file>` is a read of that file. Per class also: whole reads (no range) over
20 KB, and repeats (a file read again in one session, any range: an upper bound).
A path is the repository's when it sits under the main tree (`--root`, default this checkout's) or one of its
`<main tree>-wt/<name>` worktrees; a top folder is one the main tree tracks.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import collections
import json
import pathlib
import re
import statistics
import subprocess
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # `python3 -I` leaves it off
import role_data  # noqa: E402

connect = role_data.connect
OTHERS = ("coordinator", "product", "architect", "integrator", "reviewer", "librarian")
MIN_CALLS = 10  # a role's newest session with fewer tool calls is a warm or idle one, not a job
WHOLE_KB = 20
BRIEF_CHARS = 1500  # a lane's brief names its batch in its first lines
GATE_RUN = re.compile(r"gate\.py\s+run\b")
START = re.compile(r"^(AGENTS\.md|docs/(HANDOVER|PLANNING)\.md|docs/workflow/[\w-]+\.md|tools/work/[\w-]+\.md)$", re.I)
SHELL_READ = re.compile(r"(?:\b(?:get-content|gc|cat|type)\s+(?:-path\s+)?|find\.py\s+--section\s+)['\"]?"
                        r"([\w.:\\/-]+\.\w+)", re.I)
RANGED = re.compile(r"-totalcount|-tail|-head|-first|-skip|-index|select-object|--section|\bhead\b|\btail\b", re.I)
SHELL = [("gate", r"\bgate\.py\s+(run|ship|status|wait)\b|\.work[\\/]ci[\\/]|\bknown-reds\b"),
         ("tests", r"\blk\.py\s+test\b|pytest|unittest|vitest|\bnpm\s+(run\s+)?(test|typecheck)\b|playwright|\btsc\b"),
         ("map", r"\bmap\.py\b|\bkmap\b|\bfind\.py\b"),
         ("search", r"\bgit\s+grep\b|select-string|\bsls\b|\brg\b|\bgrep\b|findstr"),
         ("git", r"(^|[;&|]\s*)git\b")]
SHELL = [(n, re.compile(p, re.I)) for n, p in SHELL]
TOOLS = {"grep": "search", "glob": "search", "subagent": "helper", "task": "helper", "webfetch": "web",
         "websearch": "web", "edit": "edit", "write": "edit"}
OVERFLOW = re.compile(r"[\\/]opencode[\\/](tool-output|shell)[\\/]|[\\/]\.local[\\/]share[\\/]opencode[\\/]", re.I)
SCRATCH = re.compile(r"[\\/](Temp|tmp)[\\/]", re.I)
ROOT = role_data.main_work(HERE.parents[1]).parent  # the main tree


def root_prefix(name):
    """A path's part up to the repository: the main tree `<name>/` or a worktree `<name>-wt/<any>/`."""
    return re.compile(rf"^.*?[\\/]{re.escape(name)}(?:-wt[\\/][^\\/]+)?[\\/]", re.I)


def top_folders(root):
    """The folders the main tree tracks at its top (`git ls-tree`); none when git cannot say."""
    out = subprocess.run(["git", "-C", str(root), "ls-tree", "-d", "--name-only", "-z", "HEAD"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    return frozenset(n for n in out.stdout.split("\0") if n) if out.returncode == 0 else frozenset()


ROOT_PREFIX, TOPS = root_prefix(ROOT.name), None  # TOPS: read on first use (`tops()`)


def tops():
    global TOPS
    if TOPS is None:
        TOPS = top_folders(ROOT)
    return TOPS


def rel(path):
    """A path as the repository's relative path (any worktree), else None for a path outside it."""
    p = str(path or "").replace("\\", "/")
    if m := ROOT_PREFIX.match(p):
        return p[m.end():]
    return None if re.match(r"^([A-Za-z]:|/|~)", p) or not p else p.removeprefix("./")


def file_class(path):
    """(class, path) of a file read."""
    if OVERFLOW.search(str(path or "")):
        return "overflow", None  # a tool's full output that opencode saved past its cap, read back
    if SCRATCH.search(str(path or "")):
        return "scratch", None  # a session's own temp file (a probe's output, a scratchpad note)
    r = rel(path)
    if r is None:
        return "other", None
    if START.match(r):
        return "start", r
    for prefix, name in (("docs/specs/", "specs"), ("docs/architecture/", "architecture"), ("docs/", "docs"),
                         (".work/", "work")):
        if r.startswith(prefix):
            return name, r
    parts = r.split("/")
    if parts[0] not in tops() or len(parts) < 2:
        return "code:other", r  # a top file, or a path relative to a folder the call moved into
    return "code:" + "/".join(parts[:2] if len(parts) > 2 else parts[:1]), r


def classify(tool, inp):
    """(class, file or None) of one tool call."""
    if tool == "read":
        return file_class(inp.get("path") or inp.get("filePath"))
    if tool not in ("shell", "bash"):
        return TOOLS.get(tool, "other"), None
    cmd = inp.get("command") or ""
    for m in SHELL_READ.finditer(cmd):  # a chain's first read may be outside the repository (a limits line)
        cls, f = file_class(m.group(1))
        if cls != "other":
            return cls, f
    for name, rx in SHELL:
        if rx.search(cmd):
            return name, None
    return "shell", None


def ranged(tool, inp):
    return bool(inp.get("offset") or inp.get("limit")) if tool == "read" else bool(RANGED.search(inp.get("command") or ""))


def kb_of(state):
    """The KB of a tool result's text (`content[].text`; an older part's `output`)."""
    content = state.get("content")
    if isinstance(content, list):
        text = "".join(c.get("text") or "" for c in content if isinstance(c, dict))
    else:
        text = state.get("output") or ""
    return len(str(text).encode("utf-8")) / 1024


def tally(parts):
    """Per class: KB, calls, whole reads over WHOLE_KB, repeats; the KB per file; the session's total and start KB."""
    classes = collections.defaultdict(lambda: dict.fromkeys(("kb", "n", "whole_n", "whole_kb", "rep_n", "rep_kb"), 0))
    files, seen, notext = collections.Counter(), set(), 0
    for p in parts:
        st = p.get("state") or {}
        if st.get("status") not in ("completed", "error") or not isinstance(st.get("input"), dict):
            continue
        notext += not isinstance(st.get("content"), list) and "output" not in st  # counted 0 KB: shown, so a blind spot is seen
        tool, inp, kb = p.get("name") or p.get("tool") or "?", st["input"], kb_of(st)
        cls, f = classify(tool, inp)
        c = classes[cls]
        c["kb"] += kb
        c["n"] += 1
        if f:
            files[f] += kb
            if kb > WHOLE_KB and not ranged(tool, inp):
                c["whole_n"] += 1
                c["whole_kb"] += kb
            if f in seen:
                c["rep_n"] += 1
                c["rep_kb"] += kb
            seen.add(f)
    return {"classes": dict(classes), "files": files, "total": sum(c["kb"] for c in classes.values()),
            "start": classes["start"]["kb"] if "start" in classes else 0.0, "notext": notext}


def parts_of(db, sid):
    out = []
    for (data,) in db.execute("select data from session_part where session_id = ? and type = 'tool'"
                              " order by time_created", (sid,)):
        try:
            out.append(json.loads(data))
        except ValueError:
            continue
    return out


def merged_ids(subjects):
    """Batch ids from merge subjects: `Merge branch '<id>'`, `Merge <id>: ...`; not `main`, not a commit."""
    ids = set()
    for s in subjects:
        m = re.match(r"Merge branch '([\w.-]+)'$", s) or re.match(r"Merge ([\w.-]+):", s)
        if m and m.group(1) not in ("main", "commit"):
            ids.add(m.group(1))
    return ids


def merged_on_main():
    out = subprocess.run(["git", "-C", str(ROOT), "log", "--merges", "--format=%s", "main"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    return merged_ids(out.stdout.splitlines())


def calls(db, sid):
    return db.execute("select count(*) from session_part where session_id = ? and type = 'tool'", (sid,)).fetchone()[0]


def gated(db, sid):
    """A lane that ran `gate.py run`: one that finished a batch (READY needs the gate), not a warm or a port session."""
    return any(GATE_RUN.search(json.dumps(p.get("state", {}).get("input", {}))) for p in parts_of(db, sid)
               if (p.get("name") or p.get("tool")) in ("shell", "bash"))


def pick(db, since, lanes, merged):
    """The measured set: the `lanes` newest builder sessions that gated and name a merged id in their title or brief,
    then each OTHERS role's newest job."""
    ss = sorted(role_data.sessions(db, since).values(), key=lambda s: -s["created"])
    names = [re.compile(rf"(?<![\w-]){re.escape(i)}(?![\w-])") for i in merged]
    out = []
    for s in ss:
        text = s["title"] + " " + (s["brief"] or "")[:BRIEF_CHARS]
        if len(out) < lanes and s["role"] == "builder" and any(rx.search(text) for rx in names) and gated(db, s["id"]):
            out.append(s)
    for role in OTHERS:
        out += [s for s in ss if s["role"] == role and calls(db, s["id"]) >= MIN_CALLS][:1]
    return out


def one(db, sid, name):
    """A named session with its role (as `role_data` decides it), without listing every session."""
    r = db.execute("select agent, title, parent_id from session_v2 where id = ?", (sid,)).fetchone()
    brief = role_data.first_user(db, sid)
    return {"id": sid, "role": role_data.role_of(r[0], brief, r[1], r[2]) if r else "?", "title": name, "brief": brief}


def median(ts, key):
    return statistics.median(t[key] for t in ts)


def report(db, sessions, top):
    """Markdown: per session, per role (the brief is the first message; AGENTS.md is the system prompt, not counted),
    per class (all sessions, and the lanes alone: most reads are theirs)."""
    rows, by_role = [], collections.defaultdict(list)
    for s in sessions:
        t = tally(parts_of(db, s["id"]))
        t["brief"] = len((s.get("brief") or "").encode("utf-8")) / 1024
        by_role[s.get("role", "?")].append(t)
        big = sorted(t["classes"].items(), key=lambda kv: -kv[1]["kb"])[:4]
        rows.append(f"| {s.get('role', '?')} | {s.get('title', '')[:40]} | {t['total']:.0f} | {t['brief']:.0f} | "
                    f"{t['start']:.0f} | " + ", ".join(f"{c} {v['kb']:.0f}" for c, v in big) + " |")
    out = ["## Sessions", "", "| Role | Session | KB | Brief KB | Start KB | Heaviest classes (KB) |",
           "|---|---|---|---|---|---|", *rows, "", "## Per role", "",
           "| Role | Jobs | Brief KB | Start reads KB | KB per job | Heaviest files (KB) |", "|---|---|---|---|---|---|"]
    for role, ts in by_role.items():
        files = sum((t["files"] for t in ts), collections.Counter())
        out.append(f"| {role} | {len(ts)} | {median(ts, 'brief'):.1f} | {median(ts, 'start'):.1f} | "
                   f"{median(ts, 'total'):.1f} | " + ", ".join(f"`{f}` {kb:.0f}" for f, kb in files.most_common(top)) + " |")
    out += ["", "Brief, start reads, KB per job: medians.", "", "## Per class", "",
            "| Class | KB | Lanes KB | Calls | Whole >20 KB (n, KB) | Repeats (n, KB) |", "|---|---|---|---|---|---|"]
    allc, lanes = collections.defaultdict(collections.Counter), collections.Counter()
    for role, ts in by_role.items():
        for t in ts:
            for c, v in t["classes"].items():
                allc[c].update(v)
                lanes[c] += v["kb"] if role == "builder" else 0
    for c, v in sorted(allc.items(), key=lambda kv: -lanes[kv[0]] - kv[1]["kb"] / 1e6):
        out.append(f"| {c} | {v['kb']:.0f} | {lanes[c]:.0f} | {v['n']} | {v['whole_n']}, {v['whole_kb']:.0f} | "
                   f"{v['rep_n']}, {v['rep_kb']:.0f} |")
    notext = sum(t["notext"] for ts in by_role.values() for t in ts)
    out += ["", f"Tool results with no text (counted 0 KB): {notext} of {sum(v['n'] for v in allc.values())} calls."]
    return "\n".join(out)


def main(argv):
    global ROOT, ROOT_PREFIX, TOPS
    opts, names = {"--db": None, "--since": "14d", "--lanes": "10", "--top": "5", "--root": None}, []
    it = iter(argv)
    for a in it:
        if a in opts:
            opts[a] = next(it, None)
        elif "=" in a:
            names.append(a.split("=", 1))
        else:
            raise SystemExit(__doc__)
    if opts["--root"]:
        ROOT = pathlib.Path(opts["--root"]).resolve()
        ROOT_PREFIX, TOPS = root_prefix(ROOT.name), None
    db = connect(opts["--db"])
    m = re.fullmatch(r"(\d+)d", opts["--since"] or "")
    if not m:
        raise SystemExit("reads: --since wants days, like 14d")
    since = int((time.time() - int(m.group(1)) * 86400) * 1000)
    if names:
        picked = [one(db, sid, name) for name, sid in names]
    else:
        picked = pick(db, since, int(opts["--lanes"]), merged_on_main())
    print(report(db, picked, int(opts["--top"])))


if __name__ == "__main__":
    main(sys.argv[1:])
