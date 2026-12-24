"""`kit words`: what the owner said in the last week, in every chat, the newest first, whole and as typed, and where the files say each
stands. `kit words <job>`: all that is on one job, however old and also when it is merged. It is read from the chats and the files; no
model is asked. `--after <session>` prints what a chat needs that was just shortened: a plug-in in `guard/` puts it there."""
import argparse
import re
from datetime import datetime, timedelta

import common
from branch import asks, state
from engine import said
from find import mask
from roles import goal, roles, start

DAYS, MOST = 7, 8000  # characters into a shortened chat: about 2,000 tokens
LONG = 400  # of one message there; here it stands whole
TOLD = 30000  # characters of a child's orders: they come whole up to here, so that no chat is full again from them alone
NAMED = 3  # places of one message
RUN, LEAST = 6, 4  # so many words in a row, found in a file, are his words; a sentence of fewer than LEAST proves nothing


class Args(argparse.ArgumentParser):
    def error(self, message):
        common.refuse(message, "kit words, kit words <job>, or kit words --after <session>", 2)


def main(argv):
    ap = Args(prog="kit words", allow_abbrev=False)
    ap.add_argument("job", nargs="?")
    ap.add_argument("--after")
    got = ap.parse_args(argv[1:])
    text = after(got.after) if got.after else of(got.job) if got.job else _blocks((texts := _said(DAYS)) + _passed(texts)) \
        or f"The owner said nothing in {DAYS} days"
    print(text) if text else None
    return 0


def of(job):
    """All his words on this job: given to it by number, typed into its chats, answered to a question of it, or found in its brief."""
    found = state.of(job) or common.refuse(f"no batch {job}", "kit batch lists them")
    began = datetime.fromisoformat((found["batch"] or {}).get("at") or datetime.now().isoformat())
    out = [x for x in _said((datetime.now() - began.replace(tzinfo=None)).days + DAYS) if job in x["jobs"]]
    have, ids = {x["text"] for x in out}, {x["id"] for x in out}
    for x in asks.read(job):
        if not (x["typed"] and (x["typed"]["id"] in ids or x["typed"]["text"] in have)):
            out.append(_wish(found, x))
    given = "\n".join(x["text"] for x in asks.read(job))
    out += [{"at": a.get("closed_at") or a["at"], "text": a["answer"], "to": f"question {a['n']}, \"{a['ask']}\"", "notes": []}
            for a in common.read(common.work() / "kit" / "asks.json") or [] if a["batch"] == job and a["answer"] and a["answer"] not in given and a["answer"] not in have]
    return _blocks(out) or f"The owner said nothing on {job} that is kept"


TOP = "Your chat was shortened."


def after(sid):
    """What a shortened chat is told: the goal and the core values first, as their files have them now, in every chat of this project,
    also one that another chat started. Then what is its own. "": a chat of another project."""
    one = next((s for s in common.engine().sessions() if s["id"] == sid), None)
    return goal.head(then="\n---\n") + (_own(one) or TOP) if one else ""


def _own(one):
    """What this chat has to know again, or "": one whose job is over, one he typed nothing into."""
    if one["parent"]:
        return _order(one["id"])
    sid, talks, top = one["id"], one["role"] in _talks(), TOP
    if not one["ours"] and talks:
        texts = _said(DAYS)
        lines = _fit([x for x in texts if x["open"] and (x["talks"] or x["left"])] + _passed(texts, DAYS))
        asked = [f"- {a['n']}: {a['ask']}" for a in common.read(common.work() / "kit" / "asks.json") or [] if not a["done"]]
        lines += ["Questions that wait for them:", *asked] if asked else []
        return "\n".join([f"{top} What the owner said, the newest first, and where it stands by the files; do not repeat it to them. A wish that "
                          "is in no file: write it down now. The jobs: `kit batch`.", *lines]) if lines else ""
    b = state.of(one["batch"]) if one["batch"] else None
    if b and (b["merged"] or b["closed"]):
        return ""
    files = [str(x) for name in ("brief.md", "asks.md") if b and (x := common.work() / b["id"] / name).is_file()]
    lines = _fit([{**x, "notes": x["notes"][:1] if x["silent"] else []} for x in _said(DAYS) if x["sid"] == sid])
    return "\n".join([f"{top} Before the next step read again, whole: {', '.join(files)}." if files else top,
                      *(["What the owner typed in this chat, the newest first:", *lines] if lines else [])]) if files or lines else ""


def _order(sid):
    """What a child was told to do, word for word: the newest order that owes a file and all that came after it. No file holds it, and
    OpenCode's summary keeps none of it as it was written."""
    told = [x for m in common.engine().messages(sid) if m["who"] == "code" and (x := m["text"].partition(goal.ORDER)[2].strip())]
    told = told[max((n for n, x in enumerate(told) if start._line(x, "Result")), default=0):]
    first, more, n = told[:1], told[1:], 0
    while more[1:] and sum(map(len, first + more)) > TOLD:  # the newest wins, so the oldest behind the order itself goes
        more, n = more[1:], n + 1
    out = [f"({n} older messages behind this one are left out: ask who started you for them.)"] if n else []
    return "\n\n".join([f"{TOP} What you were told to do, word for word, the newest last:", *first, *out, *more]) if told else ""


def _passed(texts, days=None):
    """The wishes that are left and stand with none of `texts`: older ones, and those known in the coordinator's words only. `days`: not
    those of a job that ended longer ago."""
    there, since = {y for x in texts for y in x["left"]}, datetime.now() - timedelta(days=days or 0)
    return [_wish(b, x) for b in state.batches() if not (days and _over(b) and datetime.fromisoformat(_over(b)).replace(tzinfo=None) < since)
            for x in asks.read(b["id"]) if x["end"] in asks.LEFT and (b["id"], x["n"]) not in there]


def _wish(b, x):
    whose = {} if x["typed"] and x["typed"]["text"] == x["text"] else {"whose": "in the coordinator's words"}
    return {"at": (x["typed"] or x)["at"].replace(" ", "T"), "text": x["text"], "to": f"job {b['id']}", "notes": [_number(b, x)], "safe": False, **whose}


def _blocks(found):
    return "\n".join(_block(x) for x in sorted(found, key=lambda x: x["at"], reverse=True))


def _block(x):
    """One message whole, for `kit words`."""
    whose = f", {x['whose']}" if x.get("whose") else ""
    return "\n".join([f"## {x['at'][:10]} {x['at'][11:16]}, to {x['to']}{whose}", *(f"> {line}".rstrip() for line in x["text"].splitlines()),
                      *(f"- {note}" for note in x["notes"]), ""])


def _fit(found):
    """One line for each, no more characters than a shortened chat should get. What stands in a file already goes first, then the oldest."""
    lines = [f"- {x['at'][5:10]} {x['at'][11:16]}: \"{asks.short(x['text'], LONG)}\"" + " (whole: `kit words`)" * (len(" ".join(x["text"].split())) > LONG)
             + (f" -> {'; '.join(x['notes'])}" if x["notes"] else "") for x in found]
    drop = sorted(range(len(found)), key=lambda i: (found[i]["safe"], i))  # the last one goes first
    out = set()
    while sum(len(x) + 1 for i, x in enumerate(lines) if i not in out) > MOST:
        out.add(drop.pop())
    return [x for i, x in enumerate(lines) if i not in out] + [f"{len(out)} more: `kit words`"] * bool(out)


def _said(days):
    """Each message of his, the newest first: {"at", "sid", "text", "to", "notes", "jobs": that it stands with, "talks": said to the
    coordinator, "silent": no word came back, "open": not both done and told, "safe": all of it is in a file, "left": [(job,
    number)] that is still to do}."""
    engine, talks, chats, texts, grams = common.engine(), _talks(), {}, [], {}
    commands, all_ = engine.commands().values(), engine.owner_texts(days, kit=True)
    since = (datetime.now() - timedelta(days=days)).isoformat(timespec="seconds")
    jobs = {engine.session_id(role, b["id"]): b["id"] for b in state.batches() for role in roles.table(common.home())}
    for b in state.batches():
        asks.take(b["id"], all_)
    for t in all_:
        if not (text := asks.own(t["text"], commands)):
            continue
        if t["sid"] not in chats:
            who = engine.who(t["sid"]) or {}
            chats[t["sid"]] = (who.get("agent") in talks, who.get("title") or t["sid"],
                               [m["at"] for m in engine.messages(t["sid"], since) if m["who"] == "agent" and m["text"].strip()])
        text = mask.mask(text, line=False)
        pieces = [(p.strip(), _grams(said._words(p))) for p in re.split(r"(?<=[.!?;])\s+|\n+", text) if p.strip()]
        texts.append((t, text, pieces))
        grams.update((g, set()) for _, some in pieces for g in some)
    places, whole = _places(grams)
    out, heard = [], set()
    for t, text, pieces in texts:
        talk, title, answers = chats[t["sid"]]
        holds = {i for i, x in enumerate(places) if x["until"] >= t["at"]}  # one that was written before cannot hold it: he says it again
        known = whole.get(text, set()) & holds
        there = [places[i] for i in sorted({i for _, some in pieces for g in some for i in grams[g]} & holds | known)]
        # a finished file that has words they said before too: it may hold the first saying only, and be written since for another reason
        twice = {i for _, some in pieces for g in some if g in heard for i in grams[g] & holds if places[i]["done"] is True}
        heard |= {g for _, some in pieces for g in some}
        still = [x["name"] for x in there if not x["done"]] + [f"{places[i]['name']}, and they said it before too" for i in sorted(twice)]
        late = [x["name"] for x in there if x["done"] and x["done"] is not True and not any(y > x["done"] for y in answers)]
        silent = not any(x >= t["at"] for x in answers)
        loose = [p for p, some in pieces if some and not any(grams[g] & holds for g in some)] if not known else []
        short = [p for p, some in pieces if not some] if not known else []
        names = [*still, *(f"{x}, and no word from you since" for x in late), *(x["name"] for x in there if x["name"] not in {*still, *late, *(places[i]["name"] for i in twice)})]
        notes = ["no word from you since"] * silent + names[:NAMED] + [f"and {len(names) - NAMED} more places"] * (len(names) > NAMED)
        notes += [f"in no file: \"{' '.join(loose)}\"" if there else "in no file"] * bool(loose)
        notes += [f"too short to look up: \"{' '.join(short)}\"" if there or loose else "too short to look up"] * bool(short)
        job = jobs.get(t["sid"])
        out.append({"at": t["at"], "id": t["id"], "sid": t["sid"], "text": text, "notes": notes, "talks": talk, "silent": silent,
                    "safe": not (silent or loose or short or twice), "left": [x["left"] for x in there if x["left"]], "to": f"\"{title}\"" + (f", question \"{t['question']}\"" if t["question"] else ""), "jobs": {x["job"] for x in there} | {job},
                    "open": bool(silent or still or late or loose or short)})
    return out[::-1]


def _grams(words):
    """Each run of RUN words, or the whole of a shorter sentence; [] when it is too short to prove anything."""
    n = min(RUN, len(words))
    return [" ".join(words[i:i + n]) for i in range(len(words) - n + 1)] if n >= LEAST else []


def _places(grams):
    """([{"name", "done": None while it is open, True or when it ended, "job", "until": when it was last written or ended, "left"}] of all that
    can hold words of his, {a message: the places that hold it whole}). `grams` gets for each run of words the numbers of the places it
    stands in: one pass over each, as a week is 1,000 messages and 500 files."""
    out, texts, whole, work = [], [], {}, common.work()

    def place(text, name, done, until, job=None, left=None):
        out.append({"name": name, "done": done, "job": job, "until": until, "left": left})
        texts.append(text)
    for b in state.batches():
        over = _over(b)
        for x in asks.read(b["id"]):
            for text in {x["text"], (x["typed"] or x)["text"]}:
                whole.setdefault(text, set()).add(len(out))
            open_ = x["end"] in asks.LEFT
            place(x["text"] + "\n" + (x["typed"] or {}).get("text", ""), _number(b, x), None if open_ else over or (True if x["by"] else None),
                  x["at"].replace(" ", "T") + ":59", b["id"], (b["id"], x["n"]) if open_ else None)
        text, at = _file(work / b["id"] / "brief.md")
        place(text, f"job {b['id']} ({_stands(b)})", over, min(at, over or at), b["id"])
    docs = common.docs()
    for path in sorted([*docs.glob("*.md"), *docs.glob("specs/*.md"), *docs.glob("specs/done/*.md")]):
        name = path.relative_to(docs).as_posix()
        planned = name == "BACKLOG.md" or name.startswith("specs/") and not name.startswith("specs/done/")
        text, at = _file(path)
        place(text, f"planned, {name}" if planned else name, None if planned else True, at)
    for path in (work / "kit" / "owner.json", work / "kit" / "asks.json", work / "LESSONS.md"):
        text, at = _file(path)
        place(text.replace("\\n", " "), path.name, True, at)
    for i, text in enumerate(texts):
        words = said._words(text)
        for n in range(LEAST, RUN + 1):
            for gram in {" ".join(words[k:k + n]) for k in range(len(words) - n + 1)} & grams.keys():
                grams[gram].add(i)
    return out, whole


def _file(path):
    """(its text, when it was last written), or ("", "")."""
    try:
        return path.read_text(encoding="utf-8", errors="replace"), datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds")
    except OSError:
        return "", ""


def _over(b):
    """When the job ended, or None."""
    return (b["merged"] or b["closed"] or {}).get("at")


def _stands(b):
    return "merged" if b["merged"] else b["closed"]["as"] if b["closed"] else b["below"]


def _number(b, x):
    """What became of number `x` of job `b`, in the report's words. One without an answer is never done, whatever became of its job."""
    how = f"replaced by {x['by']}" if x["by"] else f"its report says \"{asks.state(x)}\"" if x["how"] else \
        f"never answered, and the job is {_stands(b)}" if _over(b) else "its builder has not answered yet"
    return f"number {x['n']} of job {b['id']} ({_stands(b)}), {how}"


def _talks():
    return [name for name, role in roles.table(common.home()).items() if role.get("default")]
