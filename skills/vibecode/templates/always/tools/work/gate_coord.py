"""The spawn gate's two rules for the coordinator's own spawns (`roles.py gate`; tools/work/role_gate.py `RULES` runs
them only for a top-level session of the coordinator's role). Both were text in its brief and each was broken while
it sat there (a project's coordinator, 2026-12):
- `spawn-line`: a follow-up by `sessionID` names the context it reuses on a line `reuse: <context>`; a fresh spawn
  says why it needs none on a line `fresh: <why>`. Unrelated jobs had chained on one warm builder.
- `start-read`: no spawn until `docs/workflow/coordinator.md` was read since the session's last compaction (or its
  start, with none): a coordinator ran on its summary alone and skipped its briefs. Only its own checkout's copy
  counts: another worktree's brief can be older or newer than the one it runs by.
"""
import json
import os
import posixpath
import re

LINE = re.compile(r"(?mi)^[ \t]*((reuse|fresh):[ \t]*\S.*?)[ \t]*\r?$")
BRIEF = "docs/workflow/coordinator.md"
RULE = 'docs/workflow/coordinator-core.md, "Spawns"'
# a shell read of the brief: the program that prints it, then the path (a bare mention, `git log -- <it>`, is no read)
SHELL_READ = re.compile(r"(?:^|[;&|(]\s*|\s)(?:cat|type|gc|Get-Content|head|tail|sed|less|more|find\.py)\b[^;&|]*?"
                        r"(?<![^\s'\"])['\"]?(?P<path>[^\s;&|'\"<>]*?docs[\\/]workflow[\\/]coordinator\.md)(?![\w.-])")
CD = re.compile(r"(?:^|[;&|(]\s*)(?:cd|Set-Location|sl|pushd)\s+['\"]?([^\s;&|'\"]+)")  # a folder the read runs in


def spawn_line(c, seen):
    """None, or (why, fix) for a coordinator's call with no `reuse:` (a follow-up) or `fresh:` (a fresh spawn) line."""
    want = "reuse" if c["session"] else "fresh"
    seen["line"] = next((m[1] for m in LINE.finditer(c["prompt"] or "") if m[2].lower() == want), None)
    if seen["line"]:
        return None
    if c["session"]:
        return (f"a follow-up to {c['session']} with no `reuse:` line ({RULE})",
                "name what it reuses on a line `reuse: <the context it needs>`; a job that needs none of it is a "
                "fresh spawn with a line `fresh: <why>`")
    return (f"a fresh {c['agent']} with no `fresh:` line ({RULE})",
            "say why it needs no warm session's context on a line `fresh: <why>`; a job that does goes to the warm "
            "same-role session by `sessionID` with a line `reuse: <the context it needs>`")


def where(path, cwd):
    """`path` as one absolute form, read from `cwd`: `/`, no `..`; a drive's path in lower case (case is not kept)."""
    p = str(path).replace("\\", "/")
    if not (p.startswith("/") or re.match(r"[A-Za-z]:/", p)):
        p = str(cwd).replace("\\", "/").rstrip("/") + "/" + p
    p = posixpath.normpath(p)
    return p.lower() if re.match(r"[A-Za-z]:/", p) else p


def real(path, cwd):
    """`where`'s form with its links followed (`/var` is `/private/var` on macOS), so a session folder and a path
    that name one file two ways match."""
    return where(os.path.realpath(where(path, cwd)), "/")


def is_read(part, own, cwd):
    """Whether this tool part read the brief at `own` (`real`'s form), its relative paths read from `cwd`."""
    st = part.get("state") or {}
    inp = st.get("input") if isinstance(st.get("input"), dict) else {}
    if st.get("status") != "completed":
        return False
    tool = part.get("name") or part.get("tool")
    if tool == "read":
        return real(inp.get("path") or inp.get("filePath") or "", cwd) == own
    if tool not in ("shell", "bash"):
        return False
    command, here = str(inp.get("command") or ""), where(inp.get("workdir") or cwd, cwd)
    for m in SHELL_READ.finditer(command):
        folder = here
        for cd in CD.finditer(command, 0, m.start()):
            folder = where(cd[1], folder)
        if real(m["path"], folder) == own:
            return True
    return False


def brief_read(db, sid, root):
    """[since, at]: the session's last compaction (ms; 0: none) and its newest read of `root`'s BRIEF at or after it
    (None); a relative path reads from the session's folder (`session_v2.directory`; none: `root`)."""
    row = db.execute("select directory from session_v2 where id = ?", (sid,)).fetchone()
    cwd, own = (row[0] if row and row[0] else root), real(f"{root}/{BRIEF}", "/")
    since = db.execute("select max(time_created) from session_message where session_id = ? and type = 'compaction'",
                       (sid,)).fetchone()[0] or 0
    at = None
    for t, data in db.execute("select time_created, data from session_part where session_id = ? and type = 'tool' and"
                              " time_created >= ? and data like '%coordinator.md%'", (sid, since)):
        try:
            if is_read(json.loads(data), own, cwd):
                at = max(at or 0, t)
        except (ValueError, AttributeError):
            continue
    return [since, at]


def start_read(got, seen):
    """None, or (why, fix) when `got` (`brief_read`'s pair; None: no brief in this tree) holds no read."""
    if got is None:
        return None
    seen["brief"] = got
    if got[1] is not None:
        return None
    return (f"no read of {BRIEF} since its {'last compaction' if got[0] else 'start'} ({RULE})",
            f"read {BRIEF} and the start reads it names again, then spawn")


JUDGES = {  # a logged refusal re-read from its facts (role_gate.right)
    "spawn-line": lambda agent, kind, f: f["line"] is None if "line" in f else None,
    "start-read": lambda agent, kind, f: f["brief"][1] is None if "brief" in f else None,
}
