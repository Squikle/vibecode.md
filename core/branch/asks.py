"""`.work/<batch>/asks.md`: what was asked of a job after it began, each with a number. A chat is shortened, and what was only said
in it is gone; this file stays. `kit spawn --note` writes it, and `take` what the owner typed into the builder's own chat. The record is
the message, not its text: what is said again is a new number. Each has one `end`: "open", "done", "not done", "went on" (it asked for
nothing new) or "replaced"."""
import contextlib
import re
from datetime import datetime

import common
from branch import records
from engine import said
from find import mask
from roles import roles

HEAD = re.compile(r"## (\d+)\. (\d{4}-\d\d-\d\d \d\d:\d\d)(?:, replaces \d+)?(?:, replaced by (\d+))?")
TOP = ("# Asked after the job began\n\nThe kit writes this file. Where one goes against `brief.md`, it wins, and where two go against each other, the "
       "higher number wins. What the owner typed is theirs; the coordinator's words are not. A decision of the project gives way only to what "
       "the owner typed: then name it in the line. Each number that is not replaced needs a line in `report.md`, under `## Asked`; one line "
       "may close several, `- 2, 4: ...`:\n`- <number>: done, <what, or where one sees it>`, or `- <number>: not done because <why>`, or, "
       "where it asked for nothing new, `- <number>: went on`.\n")
ANSWER = re.compile(r"\s*[-*]\s+\**(\d+(?:\s*,\s*\d+)*)\**\s*[:.]\**\s*"
                    r"(done\s*[,:]\s*[^\w\n]*\w.*|not done\W+because\s+\S.*|went on[^\w\n]*$)", re.I)
TYPED = re.compile(r"The owner typed, (\d{4}-\d\d-\d\d \d\d:\d\d)(?:, to \".*\")?(?:, message (\S+))?:")
PASSED = "In the coordinator's words"
LEFT = ("open", "not done")  # what replaced a wish stands in its place


def path(batch):
    return common.work() / batch / "asks.md"


def read(batch, report=None):
    """[{"n", "at", "text", "typed", "by", "end", "how"}], the oldest first. `text`: what was sent; `typed`: {"at", "id", "text"}, the owner's
    own message behind it as they typed it, or None; the two are one where nobody put it into other words. `by`: the number that replaced
    it, or None. `how`: what the report says of it."""
    out, into = [], None
    for line in (common.read(path(batch)) or "").splitlines():
        if head := HEAD.fullmatch(line.strip()):
            out.append({"n": int(head[1]), "at": head[2], "text": "", "typed": None, "by": head[3] and int(head[3])})
            into = out[-1]
        elif out and (his := TYPED.fullmatch(line.strip())):
            into = out[-1]["typed"] = {"at": his[1], "id": his[2], "text": ""}
        elif out and line.startswith(">"):  # quoted, so a line of theirs that looks like a head is none
            into["text"] += line[1:].removeprefix(" ") + "\n"
    said = answers((common.read(common.work() / batch / "report.md") if report is None else report) or "")
    for x in out:
        for some in (x, x["typed"] or {"text": ""}):
            some["text"] = some["text"].strip()
        x["text"] = x["text"] or (x["typed"] or x)["text"]
        x["how"] = said.get(x["n"], "")
        x["end"] = "replaced" if x["by"] else next((e for e in ("done", "not done", "went on") if x["how"].lower().startswith(e)), "open")
    return out


def take(batch, texts=None):
    """A number for each message that the owner typed into the builder's own chat since the job began and that has none. `texts`: their
    messages, if somebody has read them already."""
    engine = common.engine()
    sid, handed = engine.session_id("builder", batch), records.read(common.work() / batch / "ready.json", "ready") or {}
    if not (mine := _since(batch, [sid], texts, sid=sid, live=handed.get("at"))):
        return
    with common.lock(f"asked-{batch}"):
        have = {x["typed"]["id"] for x in read(batch) if x["typed"]}
        commands = engine.commands().values()
        for t in mine:
            if t["id"] not in have and (text := own(t["text"], commands)):
                _write(batch, [_theirs(t), _quote(mask.mask(text, line=False))], at=t["at"])


def _since(batch, sids, texts=None, **more):
    """What the owner typed into these chats since the job began."""
    began = (records.read(common.work() / batch / "batch.json", "batch") or {}).get("at")
    if not began:
        return []
    began = datetime.fromisoformat(began).replace(tzinfo=None)
    if texts is None:
        texts = common.engine().owner_texts((datetime.now() - began).days + 1, kit=True, **more)
    return [t for t in texts if t["sid"] in sids and t["at"] >= began.isoformat(timespec="seconds")]


def aside(batch):
    """[(role, what the owner typed to it)] of the job's other chats: it has no number and stops nothing, so the merge message names it."""
    engine = common.engine()
    whose = {engine.session_id(role, batch): role for role in roles.table(common.home()) if role != "builder"}
    commands = engine.commands().values()
    return [(whose[t["sid"]], mask.mask(text, line=False)) for t in _since(batch, whose) if (text := own(t["text"], commands))]


def own(text, commands):
    """What the owner typed of this message: the text of a `/command` is the kit's, what stands behind it is theirs."""
    text = text.strip()
    commands = [x.strip() for x in commands if x.strip()]
    text = next((text[len(x):].strip() for x in commands if text.startswith(x)), text)
    return "" if any(" ".join(text.split()).startswith(" ".join(x.split())[:60]) for x in commands) else text


def put(batch, text, replaces=None, words=None):
    """This wish as `read` gives it. Its message is looked up in the owner's chats, by `words` where `text` says more than theirs. Only a
    sending that is repeated keeps its number: the same words of the same message, while that number is the last one and open. A message
    typed to the builder itself is one wish: its open number holds. No key and no password goes into the file."""
    his, note = _typed(words or text), mask.mask(text.strip(), line=False)
    with common.lock(f"asked-{batch}"):
        have = read(batch)
        if replaces is not None and replaces not in [x["n"] for x in have]:
            common.refuse(f"no number {replaces} in {path(batch)}", f"there are: {', '.join(str(x['n']) for x in have) or 'none'}", 2)
        alone = his and not words and his["same"]
        there = [x for x in have if x["end"] == "open" and x["typed"] and his and x["typed"]["id"] == his["id"]
                and his["sid"] == common.engine().session_id("builder", batch)]
        last = (there or have or [{"n": 0, "end": "", "typed": None, "text": ""}])[-1]
        again = there or (last["end"], (last["typed"] or {}).get("id"), last["text"]) == ("open", his and his["id"], his["text"] if alone else note)
        n = last["n"] if again else max((x["n"] for x in have), default=0) + 1
        if replaces not in (None, n):
            whole = re.sub(rf"(?m)^(## {replaces}\. [^\n]*?)(?:, replaced by \d+)?$", rf"\1, replaced by {n}", common.read(path(batch)))
            common.write(path(batch), whole)
        if there and not alone and note != last["text"]:  # "ten of them" says nothing without its question
            common.write(path(batch), re.sub(rf"(?m)^## {n}\. .*$", lambda m: f"{m[0]}\n\n{PASSED}:\n\n{_quote(note)}", common.read(path(batch))))
        if not again:
            parts = [] if alone else [PASSED + ("" if his else ", and no message of the owner holds them") + ":", _quote(note)]
            _write(batch, parts + ([_theirs(his), _quote(his["text"])] if his else []), replaces)
        return next(x for x in read(batch) if x["n"] == n)


def _write(batch, parts, replaces=None, at=None):
    n = max((x["n"] for x in read(batch)), default=0) + 1
    head = f"## {n}. {datetime.fromisoformat(at) if at else datetime.now():%Y-%m-%d %H:%M}" + (f", replaces {replaces}" if replaces is not None else "")
    common.write(path(batch), "\n\n".join([(common.read(path(batch)) or TOP).rstrip(), head, *parts]) + "\n")


def _theirs(t):
    asked = f", to \"{short(t['question'])}\"" if t["question"] else ""
    return f"The owner typed, {t['at'][:10]} {t['at'][11:16]}{asked}, message {t['id']}:"


def told(x):
    """The lines that give a wish to its builder: whose words they are stands above them."""
    his = [f"The owner typed, {x['typed']['at']}:", x["typed"]["text"]] if x["typed"] else []
    return his if x["typed"] and x["typed"]["text"] == x["text"] else [f"{PASSED}:", x["text"], *his]


def _quote(text):
    return "\n".join(f"> {x}".rstrip() for x in text.splitlines())


def _typed(words):
    """The owner's newest message of a week that holds these words, or that stands in them, as they typed it: a plugin may have given
    the coordinator other words, so both are looked at. None: there is none, or the chats cannot be read now."""
    with contextlib.suppress(Exception):  # a help: it stops no wish on its way
        for t in reversed(common.engine().owner_texts(kit=True)):
            forms = [t["text"], t.get("seen") or t["text"]]
            if any(said.find(words, [{**t, "text": x}]) or said.find(x, [{"at": t["at"], "text": words}]) for x in forms):
                return {**t, "text": mask.mask(t["text"].strip(), line=False), "same": said._words(words) in map(said._words, forms)}
    return None


def answers(report):
    """{number: what the report says of it}, from the lines under `## Asked`."""
    out, on = {}, False
    for line in report.splitlines():
        if line.startswith("## "):
            on = line.strip().lower() == "## asked"
        elif on and (row := ANSWER.match(line)):
            out |= {int(n): row[2].strip() for n in row[1].split(",")}
    return out


def unread(batch):
    """Why the builder's chat cannot be read, or None: then all that was typed there has its number."""
    try:
        take(batch)
    except Exception as e:  # another version of the coding tool may fail in any way
        return e


def open_(batch, report=None):
    return ended(batch, "open", report=report)


def ended(batch, *ends, report=None):
    unread(batch)
    return [x for x in read(batch, report) if x["end"] in ends]


def state(x):
    return {"open": "open", "replaced": f"replaced by {x['by']}"}.get(x["end"]) or short(x["how"], 160)


def beside(batch, x):
    """For the coordinator, who decides whether two go against each other: what is left beside number `x`, or ""."""
    others = [f"{y['n']} \"{short(y['text'], 100)}\" ({state(y)})" for y in ended(batch, *LEFT) if y["n"] != x["n"]]
    return f"Number {x['n']} of {batch}. Not done beside it: {'; '.join(others)}. " \
           "Does it take the place of one: the same words again with --replaces <number>" if others else ""


def line(x):
    return f"{x['n']}, {x['at']}: {short(x['text'])}" + " (the coordinator's words)" * (x["typed"] is None or x["typed"]["text"] != x["text"])


def how(batch, left):
    ns = ", ".join(str(x["n"]) for x in left)
    return f'under "## Asked" in report.md, one line for all or one for each (whole: {path(batch)}): "- {ns}: done, <what, or where one sees ' \
           f'it>", or "- {ns}: not done because <why>", or, where it asked for nothing new, exactly "- {ns}: went on"'


def short(text, most=200):
    text = " ".join(text.split())
    return text if len(text) <= most else text[:most - 3] + "..."
