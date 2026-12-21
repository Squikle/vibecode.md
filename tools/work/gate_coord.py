"""The spawn gate's two rules for the coordinator's own spawns (`roles.py gate`; tools/work/role_gate.py `RULES` runs
them only for a top-level session of the coordinator's role). Both were text in its brief and each was broken while
it sat there (a project's coordinator, 2026-12):
- `spawn-line`: a follow-up by `sessionID` names the context it reuses on a line `reuse: <context>`; a fresh spawn
  says why it needs none on a line `fresh: <why>`. Unrelated jobs had chained on one warm builder.
- `start-read`: no spawn until `docs/workflow/coordinator.md` was read since the session's last compaction (or its
  start, with none): a coordinator ran on its summary alone and skipped its briefs. Only read-tool reads of its own
  checkout's copy count, and only once they cover READ_SHARE of its lines: another worktree's brief can be older or
  newer than the one it runs by, a read of line 1 alone passed, and a one-line edit after a whole read must not.
"""
import json
import math
import os
import pathlib
import posixpath
import re

LINE = re.compile(r"(?mi)^[ \t]*((reuse|fresh):[ \t]*\S.*?)[ \t]*\r?$")
BRIEF = "docs/workflow/coordinator.md"
RULE = 'docs/workflow/coordinator-core.md, "Spawns"'
READ_SHARE = 0.9  # of the brief's lines its reads must cover: a one-line edit after a whole read (123 of 124) passes
READ_LIMIT = 2000  # lines: the read tool's default `limit` (opencode), a read with no `limit` covers this many
NUMBERED = re.compile(r"(?m)^[ \t]*(\d+)(?:: |\t|→)")  # a line the read tool returned: `<n>: `, `<n>\t` or `<n>→`
WAIVE = re.compile(r'(?m)^[ \t]*(Waive start-read:[ \t]*"(?![ \t]*<[^"\r\n]*>[ \t]*")[^"\r\n]*\S[^"\r\n]*")[ \t]*\r?$')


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


def read_lines(part, own, cwd):
    """The line numbers this tool part got back of the brief at `own` (`real`'s form; a relative path read from
    `cwd`), or None: not a completed read-tool read of it. A shell read never counts: a silent one (`head -n 0`)
    proves nothing. A read can stop before its `limit` (a byte cap), so the lines are the ones it returned: the
    result's `metadata.display` span, else the `N: ` lines of its text (`output`, or `content` as stored); a part
    that stores no result at all gets the span it asked for (`offset` 1-based, 0 or none: 1; no `limit`: READ_LIMIT)."""
    st = part.get("state") or {}
    inp = st.get("input") if isinstance(st.get("input"), dict) else {}
    if not (st.get("status") == "completed" and (part.get("name") or part.get("tool")) == "read"
            and real(inp.get("path") or inp.get("filePath") or "", cwd) == own):
        return None
    first = max(1, int(inp.get("offset") or 1))
    asked = range(first, first + int(READ_LIMIT if inp.get("limit") is None else inp["limit"]))
    shown = ((st.get("metadata") or {}).get("display") or {}) if isinstance(st.get("metadata"), dict) else {}
    if isinstance(shown, dict) and isinstance(shown.get("lineStart"), int) and isinstance(shown.get("lineEnd"), int):
        return set(range(shown["lineStart"], shown["lineEnd"] + 1))
    text = result_text(st)
    if text is None:
        return set(asked)
    body = text.split("<content>", 1)[-1].split("</content>", 1)[0]
    return {n for n in map(int, NUMBERED.findall(body)) if n in asked}


def result_text(st):
    """A read's returned text: `output` (a string), or `content`'s text parts as stored; None: no result stored."""
    if isinstance(st.get("output"), str):
        return st["output"]
    c = st.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(x.get("text", "") if isinstance(x, dict) else str(x) for x in c)
    return None


def lines_of(root):
    """How many lines `root`'s BRIEF has now: the span its reads must cover."""
    return len((pathlib.Path(root) / BRIEF).read_text(encoding="utf-8", errors="replace").splitlines())


def brief_read(db, sid, root, total=None):
    """[since, at, read, total]: the session's last compaction (ms; 0: none), the newest read of `root`'s BRIEF at or
    after it once its reads since then cover READ_SHARE of its `total` lines (None: not yet), how many lines they cover and `total`
    (None: counted now); a relative path reads from the session's folder (`session_v2.directory`; none: `root`)."""
    row = db.execute("select directory from session_v2 where id = ?", (sid,)).fetchone()
    cwd, own = (row[0] if row and row[0] else root), real(f"{root}/{BRIEF}", "/")
    since = db.execute("select max(time_created) from session_message where session_id = ? and type = 'compaction'",
                       (sid,)).fetchone()[0] or 0
    total = lines_of(root) if total is None else total
    at, seen, last = None, set(), None
    for t, data in db.execute("select time_created, data from session_part where session_id = ? and type = 'tool' and"
                              " time_created >= ? and data like '%coordinator.md%'", (sid, since)):
        try:
            got = read_lines(json.loads(data), own, cwd)
        except (ValueError, AttributeError, TypeError):
            continue
        if got is not None:
            seen.update(n for n in got if n <= total)
            last = max(last or 0, t)
    if len(seen) >= math.ceil(READ_SHARE * total) and last is not None:
        at = last
    return [since, at, len(seen), total]


def waive_line(prompt):
    m = WAIVE.search(prompt or "")
    return m.group(1) if m else None


def start_read(got, seen, prompt=""):
    """None, or (why, fix) when `got` (`brief_read`'s tuple; None: no brief in this tree) holds no read.
    The owner's quoted waiver on a line `Waive start-read: "<their words>"` passes it (logged in `seen["waive"]`)."""
    if got is None:
        return None
    seen["brief"] = got
    if got[1] is not None:
        return None
    seen["waive"] = waive_line(prompt)
    if seen["waive"]:
        return None
    when = "last compaction" if got[0] else "start"
    waiver = '; or on the owner\'s waiver, quote their words on a line `Waive start-read: "<their words>"`'
    if got[2:] and got[2]:
        return (f"only {got[2]} of the {got[3]} lines of {BRIEF} read since its {when} ({RULE})",
                f"read {BRIEF} whole with the read tool (no offset or limit) and the start reads it names, then spawn{waiver}")
    return (f"no read of {BRIEF} since its {when} ({RULE})",
            f"read {BRIEF} with the read tool and the start reads it names again, then spawn{waiver}")


JUDGES = {  # a logged refusal re-read from its facts (role_gate.right)
    "spawn-line": lambda agent, kind, f: f["line"] is None if "line" in f else None,
    "start-read": lambda agent, kind, f: (f["brief"][1] is None and not f.get("waive")) if "brief" in f else None,
}
