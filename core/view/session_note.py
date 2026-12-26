"""The notes in `live/sessions/`: one per batch (builder, reviewer and tests in one story), one for the coordinator's chat.

`batch_text` and `chat_text` make the text. `update` puts it into the folder through `files.Shelf`: the last line of a note says whose
note it is, a file without it is the owner's and stays as it is, and what the owner typed into a note is kept.
"""
import os
import re
import textwrap
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path

from find.mask import mask
from view import facts, files, now as page
from view.try_it import try_line

KEPT = timedelta(hours=24)            # a closed batch's note stays this long, then it moves to `old/`
LAST = 5                              # messages a note shows
DEVICES = re.compile(r"(con|prn|aux|nul|conin\$|conout\$|com[\d¹²³]|lpt[\d¹²³])(\..*)?", re.I)      # Windows takes no file of these names
WHO = {"owner": "You", "agent": None}                                     # None: the session's role


# ---- the text ----

def batch_text(b, f, brief, report, records, asks, said, spent):
    """`b`: the batch from `branch.state`; `f`: what `facts.collect` gives; `records`: `ready`, `result`, `conflict` and the `reviews`;
    `said`: [(role, message)]; `spent`: the sums of `engine.spend`."""
    out = [f"**{_status(b, f)}**"]
    if first := next((x for x in (brief or "").splitlines() if x.strip() and not x.startswith("#")), None):
        out += ["", f"**The job:** {short(first)}"]
    if done := _part(report, "What changed"):
        out += ["", "## What was done", *(row for x in done[:LAST] for row in _drawing(x) or [f"- {short(x, 200)}"])]
        out += [f"- and {len(done) - LAST} more"] if len(done) > LAST else []
        if b["merged"] or b["state"] != "closed":           # a dropped job is nowhere to be seen
            over = f["over"].get(b["id"])
            see = f"replaced by {page.clean(over)}" if over else try_line(report, f".work/{b['id']}/report.md", b["merged"] and b.get("tree"))
            out += ["", f"**Try it{', once it is merged' if see and not b['merged'] else ''}:** {see or 'nothing to see'}"]
    if asks:
        out += ["", "## Questions", *(f"- {_ask(a, b, f['now'])}" for a in asks)]
    out += ["", "## What happened", *(f"- {day(at)}: {text}" for at, text in _story(b, records))]
    return "\n".join(out + _said(said) + _cost(spent)) + "\n"


def chat_text(said, spent):
    out = ["The chat where you say what you want. Where everything stands: [Now](../Now.md)."]
    return "\n".join(out + _said(said) + _cost(spent)) + "\n"


def day(at):
    return page.when(at) if at else "at an unknown time"


def short(text, limit=300):
    """One line of what a session wrote: its Markdown gone, cut after a sentence if one ends in the second half."""
    text = re.sub(r"```.*?(```|\Z)", " (code) ", text, flags=re.S)
    text = re.sub(r"^\s*(?:#{1,6}\s|[-*>]\s|\d+[.)]\s|\|)\s*", "", text, flags=re.M).replace("**", "")
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > limit:
        ends = [m.end() for m in re.finditer(r"[.!?](?= )", text[:limit])]
        text = text[:ends[-1]] + " …" if ends and ends[-1] > limit // 2 else text
    return page.clean(text, limit + 2, code=True)


def status_only(b, f, body):
    """A note whose session cannot be read now: where the job stands is told anew, the rest stays."""
    return f"**{_status(b, f)}**\n" + body.partition("\n")[2]


def _status(b, f):
    f = {**f, "dated": True}                                # a note is read weeks later
    if b["state"] == "closed" and not b["closed"] and not b["merged"]:
        return f"Closed {day(page.stamp(b['since']))}; how it ended cannot be read."
    if b["closed"] and b["closed"]["as"] != "merged":
        why = f": {page.clean(b['closed']['why'])}" if b["closed"]["why"] else ""
        return f"Dropped {day(page.stamp(b['closed']['at']))}{why}."
    if b["merged"] and b["stop"]:
        return f"Merged {day(page.stamp(b['merged']['at']))}. The work is in the main version, only " \
               f"{page.left_undone(b['stop']['why'], f['names'])}. The coordinator decides."
    if b["closed"] and not b["merged"]:                     # its record is damaged
        return f"Merged {day(page.stamp(b['closed']['at']))}."
    if b["merged"]:
        failed = f", but a step after it failed: {page.plain(b['merged']['after_error'], f['names'])}" if b["merged"]["after_error"] else ""
        return f"Merged {day(page.stamp(b['merged']['at']))}{failed}."
    row = next((x for x in f["batches"] if x["id"] == b["id"]), None)
    if row is None:                                         # its records cost it the row on the page
        return "Where it stands cannot be read. The page names the file, under Stuck."
    if b["state"] == "stopped":
        text = f"stuck: {page.stop_text(row, f['names'])}" + ("" if _by_owner(b) else ". The coordinator decides")
    elif page.to_send(row, f):
        text = page.send_it(row)
    else:
        text = page.in_line(row, f) if b["state"] in ("queued", "mergeable") else page.work(row, f)[1]
    return text[0].upper() + text[1:] + "."


def _by_owner(b):
    return b["stop"]["why"].startswith(page.OWNERS)


def _part(report, heading):
    """The points of one part of a report, each with the lines that belong to it."""
    found = re.search(rf"^## {heading}\b[^\n]*\n(.*?)(?=^## |\Z)", report or "", re.M | re.S)
    points = [""]
    for i, piece in enumerate(re.split(r"^( *(?:(?:[-*]|\d+[.)]) +)?```.*\n(?:.*\n)*? *```[ \t]*)$", found[1], flags=re.M) if found else []):
        points[-1:] = [points[-1], piece, ""] if _drawing(piece) else [points[-1] + (" (code)" if i % 2 else piece)]
    points = [p for x in points for p in ([x] if _drawing(x) else re.split(r"\n(?=[-*] |\d+[.)] )|\n\s*\n", x))]
    return [p for p in points if p.strip()]


def _drawing(point):
    """The lines of a short code block that names no language, for the note to show as they are, but for a key in them; [] for all else."""
    found = re.fullmatch(r" *```(?:te?xt)?[ \t]*\n(.*)\n *```[ \t]*", point, re.S)
    rows = mask(textwrap.dedent(found[1])).split("\n") if found else []
    fits = rows and len(rows) <= 15 and max(map(len, rows)) <= 100
    return ["```", *rows, "```"] if fits and not re.search("<!--|```", found[1]) else []        # no mark of the kit's, no fence


def _ask(a, b, now):
    ask, pick, one = page.clean(a["ask"], 160), page.clean(a["pick"], 60), facts.question(a, b, now)
    if a["done"] or one and one["stands"] == "lost":
        at = page.stamp(a.get("closed_at"))
        nobody = f". It reached nobody: {page.clean(a['why'], 160)}" + ((f". Now in job {page.clean(a['job'])}" if a.get("job") else ". Closed, no job has it") if a["done"] else ". Not delivered yet") if a.get("reached") is False else ""
        return f"{ask} " + (f"You said{f', {day(at)}' if at else ''}: {page.clean(a['answer'], 200)}" if a["answer"] else f"{pick} stands{f', closed {day(at)}' if at else ''}") + nobody
    if not one:
        return f"{ask} Never answered; it ended with the job"
    if one["stands"] != "open":
        return f"**Question {a['n']}:** {ask} Went on without your answer: {pick}{page.pick_does(one)}"
    return f"**Question {a['n']}, open:** {ask} " + page.standing(one, {"now": None})


def _story(b, records):
    """[(when, what)], the oldest first."""
    out = [(b["batch"]["at"], "asked for")] if b["batch"] else []
    if ready := records["ready"]:
        out.append((ready["at"], "built" if ready["round"] == 1 else f"built, round {ready['round']}"))
    if result := records["result"]:
        text = {"GREEN": "the tests passed", "KNOWN-RED": "the tests passed, but for known failures",
                "NEW-RED": "the tests failed"}.get(result["verdict"], "the tests broke off")
        out.append((result["at"], text))
    for r in records["reviews"]:
        out.append((r["at"], "the review found nothing to fix" if r["verdict"] == "ready" else "the review found something to fix"))
    if records["conflict"]:
        out.append((records["conflict"]["at"], "clashed with a job that merged first"))
    if b["stop"]:
        out.append((b["stop"]["at"], "you stopped it" if _by_owner(b) else
                    ("the clean-up stands still" if b["merged"] else "stopped") + ", the coordinator decides"))
    if b["merged"]:
        out.append((b["merged"]["at"], "merged" + (" without a review" if b["merged"]["unreviewed"] else "")))
    if b["closed"] and b["closed"]["as"] != "merged":
        out.append((b["closed"]["at"], "dropped"))
    return sorted(((page.stamp(at), text) for at, text in out), key=lambda x: x[0] or datetime.min)


def _said(said):
    """`said`: [(role, message)]. What code sent is left out."""
    told = [(page.stamp(m["at"]) or datetime.min, WHO[m["who"]] or role.capitalize(), m["text"]) for role, m in said if m["who"] in WHO and m["text"].strip()]
    rows = [f"- **{who}, {day(at)}:** {short(text)}" for at, who, text in sorted(told, key=lambda x: x[0])[-LAST:]]
    return ["", "## Last words", *rows] if rows else []


def _cost(spent):
    if not spent["steps"]:
        return []
    return ["", f"Cost so far: {_count(spent['in'] + spent['cached'])} tokens read, {_count(spent['cached'])} of them cheap ones from "
                f"the cache, {_count(spent['out'])} written, in {page.some(spent['steps'], 'request', 'requests')}."]


def _count(n):
    return f"{n / 1e6:.1f}M" if n >= 999_500 else f"{n / 1e3:.0f}k" if n >= 1000 else str(n)


# ---- the files ----

def moved_out(b, at):
    return b["state"] == "closed" and at - (page.stamp((b["closed"] or {}).get("at") or b["since"]) or at) >= KEPT


def file_name(title):
    """The title without what Windows or a link in Obsidian forbids; "" when nothing is left."""
    name = re.sub(r'[\\/:*?"<>|#^\[\]\x00-\x1f]', " ", unicodedata.normalize("NFC", title))
    name = re.sub(r"\s+", " ", name)[:80].strip(" .")
    return "" if DEVICES.fullmatch(name) else name


def ours(live, names=None):
    """{key: file} of the notes in `live`. Of a note and the owner's copy of it, the one with its name in `names`, {key: name}."""
    out = {}
    for path in sorted(Path(live).glob("*.md")):
        key = files.key_of(files.raw(path) or b"")
        if key and (key not in out or _named(path, (names or {}).get(key))):
            out[key] = path
    return out


def update(live, notes, shelf):
    """Brings the folder up to date. `notes`: [(key, title, old, make)]; `make()` gives the text, and is not called for a
    note that already went to `old/`. Returns how many files changed and what went wrong, by note."""
    live, changed, trouble = Path(live), 0, []
    mine = ours(live, {key: file_name(title) for key, title, *_ in notes})
    for key, title, old, make in notes:
        key = re.sub(r"[\s>]+", "-", key)                   # the mark line is read back word by word, and --> ends it
        here = mine.get(key)
        if old and not here:
            continue
        try:
            text = files.seal(key, make())
            tail = file_name(key) or "note"                 # an id is no safer than a title
            name, before = file_name(title) or tail, files.raw(here) if here else None
            if before == text.encode("utf-8") and not old and _named(here, name):
                continue
            if here and (old or not _named(here, name)):
                to = _free(live / "old" if old else live, name, tail, here)
                to.parent.mkdir(parents=True, exist_ok=True)
                os.replace(here, to)                # what the owner typed goes along, `put` keeps it
                here = to
            if before != text.encode("utf-8"):
                shelf.put(here or _free(live, name, tail), text)
            changed += 1
        except Exception as e:                      # one note never costs the others, nor the page
            trouble.append(f"the note on \"{title}\": {e}")
    return changed, trouble


def _named(path, name):
    stem = unicodedata.normalize("NFC", path.stem)
    return stem == name or stem.startswith(f"{name} (")


def _free(folder, name, key, me=None):
    """A path in `folder` where no file stands: the owner's file or another note keeps its name."""
    for tail in ("", f" ({key})", *(f" ({key} {n})" for n in range(2, 100))):
        path = folder / f"{name}{tail}.md"
        if not path.exists() or me and path.samefile(me):   # itself: only the case of its name changes
            return path
    raise FileExistsError(f"{folder / name}.md and 98 more")
