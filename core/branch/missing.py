"""What a job left out. Its report says it under "## Left out", a point for each. With the merge each point becomes a row of the
backlog, `missing: ...` (`books.py`), stands in `merged.json` and on the owner's page. One that takes away what is there today
(`- takes away <what>: <why>`) also holds what is published next, until the owner has said yes or no to it, by its name. No second
list: the answer is their word on the row (`kit plan word`)."""
import hashlib
import re

import common
from branch import land, server, shared, state
from plan import rows

HEAD = "## Left out"
NOTHING = re.compile(r"\W*(?:nothing|none)(?:\W+(?:was )?left out)?\W*", re.I)
POINT = re.compile(r"[-*][ \t]+(?:\*\*([^*]+):\*\*|(.+?):)[ \t]+(\S.*)")  # also `- **<what>:** <why>`
UNSAID = re.compile(r"\W*<(?:why|what|[^<>]+ [^<>]+)>\W*")  # the form itself, not filled in
GONE = re.compile(r"\btak(?:es|en)\W+away\b", re.I)  # anywhere and in any dress, `**takes away** x` too: a slip here would publish it unasked
FRONT = re.compile(r"\A([*_`\"]*)takes\s+away\1\s+(?=\S)", re.I)
SHORT = 40  # of a job's name in that of its row
SHOWN = 10


def _lines(report: str) -> list[str] | None:
    """What stands under the heading, one line for each point; under each such heading, since a later round may add its own. None: there
    is none."""
    found = re.findall(rf"(?ms)^{HEAD}[ \t]*$(.*?)(?=^#{{1,2}} |\Z)", report)
    return [x.strip() for text in found for x in re.sub(r"\n[ \t]*(?![-*][ \t]|\s)", " ", "\n" + text.strip()).splitlines() if x.strip()] if found else None


def _point(line: str) -> tuple[str, str] | None:
    m = POINT.fullmatch(line)
    got = m and ((m[1] or m[2]).strip(), m[3].strip())
    return got if got and not NOTHING.fullmatch(got[0]) and not any(map(UNSAID.fullmatch, got)) else None


def points(report: str) -> list[tuple[str, str]]:
    """[(what they do not get, why)]"""
    return [got for x in _lines(report) or [] if (got := _point(x))]


def fault(report: str) -> tuple[str, str] | None:
    """(why, fix) when the report does not say it in a form that code can read."""
    lines, fix = _lines(report) or [], "one point for each: - <what they do not get, in the owner's words>: <why>, and `takes away` in front of what is there today"
    if not lines:
        return f'"{HEAD}" is empty', f"{fix}; or the word nothing, once you held the brief and what it replaces against it, point by point"
    if all(map(NOTHING.fullmatch, lines)):
        return None
    if odd := [x for x in lines if not _point(x)]:
        return f'"{HEAD}" has a line that is no point with its why: {odd[0][:100]}', f"{fix}; or the word nothing alone"
    return None


def left(batch: str) -> list[dict]:
    """Each with the name of its row. The same report gives the same names, so a merge that is run again adds none twice."""
    name = batch if len(batch) <= SHORT else f"{batch[:SHORT - 7]}-{hashlib.sha256(batch.encode()).hexdigest()[:6]}"
    found = points(common.read(shared.folder(batch) / "report.md") or "")
    return [{"row": f"{name}-missing-{n}", "what": FRONT.sub("", what), "why": why, "gone": bool(GONE.search(what))} for n, (what, why) in enumerate(found, 1)]


def waiting(sha: str | None = land.MAIN) -> list[dict]:
    """What the jobs in `sha` left out that are not published yet, and the owner has said neither yes nor no to. One that was built
    since is left out no more. None: also what is published (`out`), for there too nobody has asked them."""
    found = [{**x, "job": b["id"], "title": b["title"], "merge": b["merged"]["merge"]} for b in state.batches() if b["merged"]
             for x in b["merged"].get("left_out") or []]
    if not found:
        return []
    now, there = rows.Now(rows.Backlog(common.home())), [x for x in (server.ORIGIN, server.JOIN) if shared.sha(x)]
    found = [x for x in found if x["row"] not in now.said and not now.over(x["row"])]
    out = {x: any(shared.within(x, ref) for ref in there) for x in {x["merge"] for x in found}}
    return [{**x, "out": out[x["merge"]]} for x in found if sha is None or not out[x["merge"]] and shared.within(x["merge"], sha)]


def holding(sha: str | None = land.MAIN) -> list[dict]:
    """Those of them that hold back what is published: they take away what is there today. A record from before this was asked does
    not say which it is, so it holds as it did."""
    return [x for x in waiting(sha) if x.get("gone", True)]


def said(x: dict) -> str:
    return "takes away " * x.get("gone", False) + x["what"]


def names(found: list[dict]) -> str:
    return "; ".join(f"{said(x)} (`{x['row']}`, left out of \"{x['title']}\": {x['why']})" for x in found[:SHOWN]) + f"; and {len(found) - SHOWN} more" * (len(found) > SHOWN)


HOW = ('ask the owner about each, by its name. They want it: kit plan word "<their words>" --rows <row> --status ready. '
       'They do not: kit plan word "<their words>" --rows <row> --drop')


def hold(sha: str) -> None:
    """Refuses to publish while one waits for their yes or no, or while nobody can say so: a merge that was cut off has no record yet."""
    new = shared.sha(land.REF)
    if new and shared.within(new, sha) and not any(b["merged"] and b["merged"]["merge"] == new for b in state.batches()):
        batch = next((x.parent.name for x in common.work().glob(f"*/{land.LANDS}") if (common.read(x) or {}).get("merge") == new), "")
        common.refuse(f"the merge of {batch or new[:12]} has no record yet, so what it left out is not known", f"kit merge {batch or '<its job>'} writes it, then again", 3)
    if found := holding(sha):
        common.refuse(f"nothing goes out yet: the owner has said neither yes nor no to this: {names(found)}", f"{HOW}. Either way it goes out then", 3)
