"""The spawn gate's two rules for the coordinator's own spawns (`roles.py gate`; tools/work/role_gate.py `RULES` runs
them only for a top-level session of the coordinator's role). Both were text in its brief and each was broken while
it sat there (a project's coordinator, 2026-12):
- `spawn-line`: a follow-up by `sessionID` names the context it reuses on a line `reuse: <context>`; a fresh spawn
  says why it needs none on a line `fresh: <why>`. Unrelated jobs had chained on one warm builder.
- `start-read`: no spawn until `docs/workflow/coordinator.md` was read since the session's last compaction (or its
  start, with none): a coordinator ran on its summary alone and skipped its briefs.
"""
import json
import re

LINE = re.compile(r"(?mi)^[ \t]*((reuse|fresh):[ \t]*\S.*?)[ \t]*\r?$")
BRIEF = "docs/workflow/coordinator.md"
RULE = 'docs/workflow/coordinator-core.md, "Spawns"'
# a shell read of the brief: the program that prints it, then the path (a bare mention, `git log -- <it>`, is no read)
SHELL_READ = re.compile(r"(?:^|[;&|(]\s*|\s)(?:cat|type|gc|Get-Content|head|tail|sed|less|more|find\.py)\b[^;&|]*?"
                        r"docs[\\/]workflow[\\/]coordinator\.md(?![\w.-])")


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


def is_read(part):
    st = part.get("state") or {}
    inp = st.get("input") if isinstance(st.get("input"), dict) else {}
    if st.get("status") != "completed":
        return False
    tool = part.get("name") or part.get("tool")
    if tool == "read":
        p = str(inp.get("path") or inp.get("filePath") or "").replace("\\", "/")
        return p == BRIEF or p.endswith("/" + BRIEF)
    return tool in ("shell", "bash") and bool(SHELL_READ.search(str(inp.get("command") or "")))


def brief_read(db, sid):
    """[since, at]: the session's last compaction (ms; 0: none) and its newest read of BRIEF at or after it (None)."""
    since = db.execute("select max(time_created) from session_message where session_id = ? and type = 'compaction'",
                       (sid,)).fetchone()[0] or 0
    at = None
    for t, data in db.execute("select time_created, data from session_part where session_id = ? and type = 'tool' and"
                              " time_created >= ? and data like '%coordinator.md%'", (sid, since)):
        try:
            if is_read(json.loads(data)):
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
