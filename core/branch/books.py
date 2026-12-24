"""What a merge writes into the project's docs, so that nobody has to do it by hand: the numbers of its decisions, its row
and its spec, a row for each thing it left out, its report in `reports/built.md`, its entry in `MERGES.md`. It stands in the merge
commit itself (`merge.py`); docs that git never sees get it once the commit has landed. A project without docs has no books, until
a job leaves something out. Done twice it gives the same."""
import re
from datetime import datetime
from pathlib import Path

import common
from branch import missing, ready, server, shared, state, to_try, why
from branch.why import TOKEN, cause
from plan import decisions, docs, rows

MERGED = re.compile(r"merged(?:[^\w/%?]|[\d_]|\b(?:on|at|in|to|into|main|commit|(?=\w*[a-f])[0-9a-f]{7,40})\b)*", re.I)  # more words: what is left of it, or another meaning
FORM = "# Merges\n\nWhat was merged, the newest first. A merge writes its entry itself.\n"
REPORTS = "# Reports of what was built\n\nEach as its builder wrote it, the newest last. A merge adds them.\n"
WAITS = "not yet"  # so an entry begins whose job was not published when it was written; a later merge looks again
SHIPS = 40  # results of gates read to see whether one was deployed


def within(commit: str) -> bool:
    """`commit` holds the docs. With a hidden folder they lie there, and a commit of the project holds none of ours."""
    if common.home() != common.main_checkout():
        return False
    at = common.docs_folder()
    return not at.startswith(".work/") and not shared.git("cat-file", "-e", f"{commit}:{at}").returncode


def wanted(commit: str, b: dict) -> bool:
    """Is there something for the merge commit? A project that has no docs gets its first ones with the first thing left out."""
    return within(commit) or common.home() == common.main_checkout() and not common.docs_folder().startswith(".work/") and bool(missing.left(b["id"]))


def keep(top: Path, b: dict, head: str, since: str | None = None) -> list[str]:
    """Writes them in the checkout `top`: the files that changed. `since`: `main` before the merge, whose numbers go on."""
    given, files = _numbers(top, since) if since else ({}, [])
    files += rows.missing(top, b["id"], missing.left(b["id"]))  # before its own row goes, whose number stays its own
    more = _others(top, b["id"])
    for name in b["id"], *more:
        files += rows.landed(top, name)
    files += _report(top, b, head, given)
    return list(dict.fromkeys(files)) + _entry(top, b, head, given, more)


def _covers(name: str) -> list[str]:
    return [x for x in ready.covers(common.read(shared.folder(name) / "report.md") or "") if x != name]


def _others(top: Path, name: str) -> list[str]:
    """The other rows that go: those that the job's report covers, and any whose own status says that it is merged. Never one that is
    a job of its own still, nor by a report's word one that the owner holds back: `_left` names those. Where a spec lies says
    nothing: that of a first half is in `done/` too."""
    book, out = rows.Backlog(top), [x for x in _covers(name) if not rows.stops(x, top)]
    at_work = {x["id"] for x in state.batches() if x["below"] not in ("merged", "closed")}
    out += [x.id for x in book.rows if x.id and MERGED.fullmatch(x.get("status").strip(" *")) and not docs.where("specs", f"{x.id}.md", top=top).is_file()]
    return [x for x in dict.fromkeys(out) if x in book.ids and x not in {name, *at_work}]


def after(b: dict) -> list[str]:
    """Once it has landed: the docs that no commit holds, and what no code can settle, a line each for the coordinator."""
    top, commit, said = common.home(), b["merged"]["merge"], ""
    if not common.docs(top=top).is_dir() and not missing.left(b["id"]):
        return []
    if not (inside := within(commit)):
        with docs.hold(top):
            files = [top / x for x in keep(top, b, b["merged"]["head"])]
            said = docs.keep(top, files, f"Book {b['id']}, which is merged.")
    return [said] * bool(said) + _left(top, b, commit if inside else None)


def _numbers(top: Path, since: str) -> tuple[dict[str, int], list[str]]:
    """`DNEW-<lane>` becomes `main`'s next number in every file that the job changed."""
    book = decisions.Decisions(top)
    name = f"{common.docs_folder()}/DECISIONS.md"
    had = decisions.Decisions(top, shared.told("show", f"{since}:{name}") if shared.told("ls-tree", "--full-tree", since, "--", name) else "")
    known = {x.get("#") for x in had.rows}  # a token that came into `main` by hand is no decision of this job
    tokens = dict.fromkeys(x.get("#") for x in book.rows if x.get("#").startswith("DNEW-") and x.get("#") not in known)
    number = {x: n for n, x in enumerate(tokens, max([*book.numbers(), 0]) + 1)}
    files = []
    for name in shared.told("diff", "--name-only", "-z", "--no-renames", "--diff-filter=d", since, "HEAD", cwd=top).split("\0")[:-1] if number else ():
        path = top / name
        if path.is_file() and not shared.is_link(path):
            was = path.read_bytes()
            if (new := _numbered(was.decode("utf-8", "surrogateescape"), number).encode("utf-8", "surrogateescape")) != was:
                path.write_bytes(new)
                files.append(name)
    return number, files


def _numbered(text: str, number: dict[str, int]) -> str:
    return TOKEN.sub(lambda m: str(number.get(m[0], m[0])), text)


def _add(path: Path, text: str, top: Path) -> list[str]:
    docs.refuse_foreign(path, text)
    common.write(path, text)
    return [path.relative_to(top).as_posix()] if path.is_relative_to(top) else []


def _report(top: Path, b: dict, head: str, given: dict[str, int]) -> list[str]:
    """The builder's report as a part of its own: `.work/` is cleaned up some day. Its headings go down, so that each part has one."""
    text, path = common.read(shared.folder(b["id"]) / "report.md"), common.docs("reports", "built.md", top=top)
    whole, name = docs.read(path) or REPORTS, f"## {b['id']} · {head[:8]} · "
    if not (text or "").strip() or any(x.startswith(name) for x in whole.splitlines()):
        return []
    lines, fenced, heads = text.strip().splitlines(), False, {}
    for n, line in enumerate(lines):
        fenced ^= line.lstrip().startswith("```")
        if not fenced and (m := re.match(r"(#{1,6}) \S", line)):
            heads[n] = len(m[1])
    down = max(0, 3 - min(heads.values(), default=3))
    lines = [("#" * min(6, heads[n] + down) + x[heads[n]:]) if n in heads else x for n, x in enumerate(lines)]
    end = "\r\n" if "\r\n" in whole else "\n"
    part = [f"{name}{datetime.now():%Y-%m-%d}", "", *_numbered("\n".join(lines), given).split("\n")]
    return _add(path, whole.rstrip() + end * 2 + end.join(part) + end, top)


def _entry(top: Path, b: dict, head: str, given: dict[str, int], more: list[str]) -> list[str]:
    path, here = common.docs("MERGES.md", top=top), shared.folder(b["id"])
    text = docs.read(path) or FORM
    end = "\r\n" if "\r\n" in text else "\n"
    lines, name = text.splitlines(keepends=True), f"· {b['id']} · {head[:8]}"
    if any(x.startswith("### ") and x.rstrip().endswith(name) for x in lines):
        return []
    _went_out(lines)
    said = {"What": " ".join(b["title"].split()), "Also done": ", ".join(more), "From": why.reason(b["id"], top),
            "Try": to_try.shown(to_try.steps(common.read(here / "report.md") or ""))[0], "Up": _up(top),
            "Left out": "; ".join(f"{missing.said(x)} (`{x['row']}`): {x['why']}" for x in missing.left(b["id"])), "Decisions": ", ".join(map(str, given.values()))}
    at = next((n for n, x in enumerate(lines) if x.startswith("### ")), None)
    if at is None:
        lines[-1] = lines[-1].rstrip("\r\n") + end
        lines += [end] * bool(lines[-1].strip())
        at = len(lines)
    lines[at:at] = [x + end for x in (f"### {datetime.now():%Y-%m-%d %H:%M} {name}", *(f"- **{k}:** {_numbered(v, given)}" for k, v in said.items() if v), "")]
    return _add(path, "".join(lines), top)


def _up(top: Path) -> str:
    """Is it on the server? At its merge no job is yet, so this says what brings it there; the next merge looks again."""
    if server.on():
        return f"{WAITS}, it goes out by a merge request"
    if shared.sha(server.ORIGIN):
        return f"{WAITS}, it goes out " + ("by itself once `main` is tested" if common.owner("ship") == "auto" else "on the owner's word")
    return "no, this project has no server" + "; `kit app status` says what the owner's app runs" * bool((common.read(top / ".kit/app.json") or {}).get("up"))


def _went_out(lines: list[str]) -> None:
    """Each entry that said `not yet`, as it is now."""
    there, ci, head, deploys = [x for x in (server.ORIGIN, server.JOIN) if shared.sha(x)], common.work() / "ci", None, None
    for n, line in enumerate(lines):
        if line.startswith("### "):
            head = _landed(*found.groups()) if (found := re.search(r"(?: · ([^\s·]+))? · ([0-9a-f]{7,40})\s*$", line)) else None
        elif head and line.startswith(f"- **Up:** {WAITS}") and (at := shared.sha(head)) and any(shared.within(at, x) for x in there):
            if deploys is None:
                newest = sorted(ci.glob("????????.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:SHIPS]
                deploys = [x["sha"] for p in newest if (x := common.read(p) or {}).get("sha") and "deploy=yes" in str(x.get("shipped"))]
            owed = [x.split()[1] for x in (common.read(ci / "ship-owed") or "").splitlines() if x.startswith("deploy ")]
            holds = lambda some, at=at: any(shared.sha(x) and shared.within(at, x) for x in some)
            says = f"{WAITS}, it is published and its deploy is still owed" if holds(owed) else "yes, published" + " and deployed" * holds(deploys)
            lines[n] = f"- **Up:** {says}{line[len(line.rstrip()):]}"


def _landed(name: str | None, head: str) -> str:
    """The commit that `main` has of it. An entry names the job's own last one, which no history holds: its record knows both."""
    rec = common.read(shared.folder(name) / "merged.json") if name and shared.folder(name).is_dir() else None
    return rec["merge"] if rec and str(rec.get("head")).startswith(head) else head


def _left(top: Path, b: dict, commit: str | None) -> list[str]:
    """Lines of the roadmap that speak of the job; its row, after a merge by hand; its number, when no decision has it."""
    names, path, out = [b["id"], *_covers(b["id"])], common.docs("ROADMAP.md", top=top), []
    says = "|".join(f"`{word}`" + rf"|(?<![\w./-]){word}(?![\w/-]|\.\w)" * bool(re.search(r"[-._\d]", word)) for word in map(re.escape, names))  # a plain word may be prose
    for n, line in enumerate((common.read(path) or "").splitlines(), 1):
        if re.search(says, line):
            out.append(f"{docs.short(path, top)}:{n} speaks of it, is that still true: {' '.join(line.split())[:160]}")
    at_work = {x["id"] for x in state.batches() if x["below"] not in ("merged", "closed")}
    for x in names:
        if x in rows.order(top) and (x == b["id"] or x not in at_work):
            kept = x != b["id"] and rows.stops(x, top)
            out.append(f"its report says that {x} is done too, and that row stays, for {kept}. Only once that is settled: kit plan done {x}" if kept
                       else f"its row is still in the backlog: kit plan done {x}")
    out += [f"its spec stays open, a wish still names it ({at}): once that is built too, kit plan done {x}" for x in names
            if (spec := docs.where("specs", f"{x}.md", top=top)).is_file() and (at := rows.wished(spec, top))]
    if waits := [x for x in missing.waiting(None) if x["job"] == b["id"]]:
        out += [*(f"it left out: {missing.names([x])}" for x in waits), ("before anything goes out, " if any(x.get("gone", True) for x in waits) else "it holds nothing up. When it suits them, ") + missing.HOW]  # a line each: `close.py` cuts a long one
        out += [f"no row of the backlog has {x['row']}: kit plan add {x['row']} \"missing: {x['what']}\" --status \"{rows.OWED}\"" for x in waits if x["row"] not in rows.order(top)]
    out += [f"{x} is done with it, says its report, and still a job of its own: is it, then kit drop {x}" for x in names[1:] if x in at_work]
    now = rows.Now(rows.Backlog(top))
    out += [f"{x.id} may start, and a spec of its name lies in specs/done/: is it built, then kit plan done {x.id}" for x in now.book.rows
            if x.id and x.id not in names and docs.where("specs", "done", f"{x.id}.md", top=top).is_file()
            and not docs.where("specs", f"{x.id}.md", top=top).is_file() and not now.why(x)]
    if commit:
        token = why.own(b["branch"])
        whole = re.escape(token) + r"(-[0-9]+)?([^A-Za-z0-9_.-]|\.?$|\.[^A-Za-z0-9_-])"  # not that of a lane whose name goes on
        for at in shared.git("grep", "-n", "-I", "-E", "-e", whole, commit, "--").stdout.splitlines()[:3]:
            out.append(f"no decision has the name {token}: {at.split(':', 1)[1][:160]}")
    return out
