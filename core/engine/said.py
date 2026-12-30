"""What of a message is the owner's own, and did he say these words? The rules are the same for every engine; the engine brings the
texts."""
import bisect
import datetime
import functools
import re

SHORT_WORDS = 2  # so short a piece proves nothing: it counts only where the quote is the whole message
SHORT_H = 24
# The harness wrote these into a message that the engine takes for typed. One that never closes counts only at the
# start: the owner may just speak of it.
_TAG = r"<(system-reminder|background-result|task-notification)\b"
WRAPPED = re.compile(rf"{_TAG}(?:(?!<\1\b).)*?</\1>|\A\s*{_TAG}(?!.*</\2>).*", re.S)
POSTED = re.compile(r"\s*(?:\[watch\]|WATCH\[)")


def own(text):
    """What the owner wrote himself of a message that came through his input box; "" when that is nothing, or a program's line."""
    mine = WRAPPED.sub("", text)
    return "" if POSTED.match(mine) or not mine.strip() else mine


HOLE = re.compile(r"(!`[^`]*`)|\$(?:ARGUMENTS|\d+)")  # where a `/command` takes what a program prints, or what they type behind its name


def typed(text, commands):
    """(what the owner typed of this message, the `/command` that all the rest of it is the text of, or ""). The coding tool keeps such a
    text as their own message with no mark, and a project may bring a command that says yes. What a program printed in it nobody typed, and
    where it ends does not show: of such a one nothing counts. `commands`: as the engine gives them."""
    found, flat = [], " ".join(text.split())
    shapes = [(name, shape) for name, body in commands.items() if (shape := _shape(body))]
    for name, (_, *shape) in shapes:
        if (mine := _behind(text.strip(), *shape)) is not None:
            found.append((mine, name))
    if not found:  # the file says something else by now
        found = [("", name) for name, (begins, *_) in shapes if len(begins) == 60 and flat.startswith(begins)]
    return min(found, key=lambda x: len(x[0]), default=(text, ""))


def printed(commands):
    """Is one of them nothing but a program? That may print any text, so `typed` passes it over. Ask this too where a single word is a yes."""
    return any("!`" in x and not re.search(r"\w", HOLE.sub("", x)) for x in map(_bare, commands.values()))


def _bare(body):
    return re.sub(r"\A---\n.*?\n---(?:\n|\Z)", "", body.replace("\r\n", "\n"), flags=re.S).strip()


@functools.lru_cache(maxsize=256)
def _shape(body):
    """(its first 60 letters, a rule for each piece of a command's text, does a program print in it, has it a place for what they type), or
    None when it has no word of its own."""
    body = _bare(body)
    pieces, holes = [""], []
    for at, to, hole in [*((m.start(), m.end(), m) for m in HOLE.finditer(body)), (len(body), len(body), None)]:
        pieces[-1] = body[holes[-1].end() if holes else 0:at]
        if hole:
            holes.append(hole)
            pieces.append("")
    if not re.search(r"\w", "".join(pieces)):
        return None
    rule = lambda x: re.sub(r"\\s\+\Z", r"(?:\\s|\\Z)", "".join(r"\s+" if y.isspace() else re.escape(y) for y in re.split(r"(\s+)", x) if y))
    return " ".join(pieces[0].split())[:60], [rule(x) for x in pieces], any(x[1] for x in holes), any(not x[1] for x in holes)


def _behind(text, rules, runs, takes):
    """What stands in the places of a command's text, or None when this message is not that text. Each piece is looked for once, from
    where the last one ended."""
    mine, at = [], 0
    for i, rule in enumerate(rules):
        last = takes and i == len(rules) - 1  # with no place for it, what they typed comes behind the text
        m = re.compile(rule + r"\s*\Z" * last, re.I).search(text, at) if i else re.compile(rule, re.I).match(text)
        if not m:
            return None
        mine += [text[at:m.start()].strip()] * bool(i)
        at = m.end()
    if text[at:] and not takes:
        if not text[at].isspace():
            return None
        mine.append(text[at:].strip())
    return "" if runs else "\n".join(x for x in dict.fromkeys(mine) if x)


def behind(found):
    """For a reader of `found`: that the rest of the message was a command's text."""
    return f"behind the command `/{found['command']}`" if found.get("command") else ""


CLOSES = {"'": "'", '"': '"', "\u2018": "\u2019'", "\u201c": "\u201d\"", "\u201e": "\u201c\u201d\"", "\u00ab": "\u00bb"}  # each mark that opens a quote, and what closes it
OPENS = re.compile(rf"(?<![\w{''.join(CLOSES)}])[{''.join(CLOSES)}](?=\S)")
WROTE = re.compile(rf"\[the agent [\w.-]+ wrote, \d{{4}}-\d\d-\d\d \d\d:\d\d: (?=[{''.join(CLOSES)}])")
CITED = re.compile(r'"[^"\n]+"|[\u201c\u201e][^\u201c\u201d\n]+[\u201c\u201d]|\u00ab[^\u00bb\n]+\u00bb')  # not in single marks: an apostrophe looks like one
LOOKS = 300  # in one message, through all that the agents of its chat wrote: a pasted file may have thousands of quote marks; real ones needed 51 at most
ENDS = re.compile(rf"(?<=[{''.join({*''.join(CLOSES.values())})}])\]")


class Quoted:
    """The owner answers an agent by its own sentence in quote marks. Where such a message is shown, `mark` says of each such passage which
    agent wrote it and when: `[the agent builder wrote, 2026-01-31 09:05: 'It is done'] no it is not`. By code: the passage stands in an
    earlier message of an agent in that chat. Agents repeat the owner's words, so it does not count where the owner wrote it before that,
    nor where the agent has it only in double quote marks or behind `>`: it may have mended their spelling. `typed`: gives what they wrote in
    all chats, as `owner_texts` does, for what an agent repeats from another one; without it that is read, a week of it. It is asked for
    only when a passage is an agent's, as reading it takes seconds."""

    def __init__(self, engine, typed=None):
        self.engine, self.chats, self._typed = engine, {}, typed or functools.partial(engine.owner_texts, kit=True)

    @functools.cached_property
    def typed(self):
        return _Told([(t["at"], t["text"], "") for t in self._typed() if not t["question"]])

    def mark(self, text, sid, at):
        """`at`: when they sent it, as the engine gives it. After LOOKS searches the rest stays as it is."""
        out, end, start, left = [], 0, OPENS.search(text), [LOOKS]
        while start and left[0]:
            begins = start.start()
            if found := self._passage(text, start, sid, at, left):
                closes, wrote, agent = found
                agent = re.sub(r"[^\w.-]", "-", agent or (self.engine.who(sid) or {}).get("agent") or "unknown")
                out += [text[end:begins], f"[the agent {agent} wrote, {wrote[:16].replace('T', ' ')}: ", text[begins:closes], "]"]
                end = closes
            start = OPENS.search(text, max(end, begins + 1))
        return "".join(out) + text[end:]

    def _passage(self, text, start, sid, at, left):
        """(where the longest quote ends that begins here and is an agent's, when it was written, by whom if that is known), or None. An apostrophe looks like
        the end of a quote, so each end is tried, until the words up to there are no agent's any more. `left`: [how many searches are left]."""
        agents, theirs = self._chat(sid)
        best = None
        for close in re.finditer(rf"[{CLOSES[start[0]]}](?!\w)", text[start.end():]):
            if not left[0]:
                break
            left[0] -= 1
            words = _flat(text[start.end():start.end() + close.start()])
            if words.strip() and not agents.holds(words, at):
                break
            if len(words.split()) > SHORT_WORDS and not ENDS.search(text, start.end(), start.end() + close.end() + 1):  # `unmarked` would take that one for ours
                best = start.end() + close.end(), words
        if not best:
            return None
        first, wrote = agents.oldest(best[1]), agents.newest(best[1], at)
        return (best[0], *wrote) if wrote and not any(x.holds(best[1], first) for x in (theirs, self.typed)) else None

    def _chat(self, sid):
        if sid not in self.chats:
            rows = self.engine.messages(sid)
            self.chats[sid] = (_Told([(m["at"], re.sub(r"(?m)^[ \t]*>.*$", "", m["text"]), m.get("agent")) for m in rows if m["who"] == "agent"]),
                               _Told([(m["at"], m["text"], "") for m in rows if m["who"] == "owner"]))
        return self.chats[sid]


class _Told:
    """Messages, the oldest first, as one row of words: a search over a day of 4,000 is one look through it."""

    def __init__(self, rows):
        rows = sorted(rows, key=lambda row: row[0])
        self.rows, self.starts, self.parts = rows, [0], [_flat(text) + "\n" for _, text, _ in rows]
        for part in self.parts:
            self.starts.append(self.starts[-1] + len(part))
        self.words, self.times = "".join(self.parts), [row[0] for row in rows]

    def _end(self, before):
        return self.starts[bisect.bisect_left(self.times, before)]

    def holds(self, words, before):
        """Does one that is older than `before` have these words?"""
        return self.words.find(words, 0, self._end(before)) >= 0

    def oldest(self, words):
        """When the first one with these words was written."""
        return self.times[bisect.bisect_right(self.starts, self.words.find(words)) - 1]

    def newest(self, words, before):
        """(when, by whom) of the newest one older than `before` that has these words as its own, not only as a quote, or None."""
        end = self._end(before)
        while (at := self.words.rfind(words, 0, end)) >= 0:
            i = bisect.bisect_right(self.starts, at) - 1
            when, text, whom = self.rows[i]
            if self.parts[i].count(words) > sum(_flat(x).count(words) for x in CITED.findall(text)):
                return when, whom
            end = self.starts[i]
        return None


def _flat(text):
    """Its words alone, a blank around each: no bold signs, no address behind a link."""
    return f" {' '.join(w for x in _words(re.sub(r'\]\([^)\n]*\)', ']', text)) if (w := x.strip('_')))} "


def shown(engine, found):
    """The text of one message, as `owner_texts` gives it, for somebody who reads it."""
    return Quoted(engine).mark(found["text"], found["sid"], found["at"])


def unmarked(text):
    """As they wrote it, without what `Quoted.mark` put in."""
    out, at = [], 0
    while head := WROTE.search(text, at):
        out.append(text[at:head.start()])
        ends = ENDS.search(text, head.end())
        at = ends.end() if ends else len(text)
        out.append(text[head.end():ends.start() if ends else at])
    return "".join(out) + text[at:]


def cut(text, at):
    """The text from there on. Within a passage of an agent it begins with who wrote it: a part of it alone would pass for the owner's."""
    head = next((m for m in reversed([*WROTE.finditer(text)]) if m.start() < at), None)
    if not head or (ends := ENDS.search(text, head.end())) and ends.end() <= at:
        return text[at:]
    return head[0] + (text[head.end()] + "..." + text[at:] if at > head.end() else text[head.end():])


def _words(text):
    """What `Quoted.mark` put in is no word of the message: who quotes it as it was shown quotes it right."""
    return re.findall(r"\w+", WROTE.sub("", text).casefold())


def _holds(have, pieces):
    """Do the pieces stand in this one message, one after the other?"""
    if have == sum(pieces, []):
        return True
    at = 0
    for piece in pieces:
        n = len(piece)
        at = next((i + n for i in range(at, len(have) - n + 1) if have[i:i + n] == piece), None) if n > SHORT_WORDS else None
        if at is None:
            return False
    return True


def find(quote, texts, now=None):
    """The newest of `texts` [{"sid","at","text",...}] that holds the whole quote, or None. Case, punctuation and spaces do not
    count; `...` and ` / ` stand for words left out. A quote of one or two words must be a message of the last 24 hours."""
    pieces = [w for p in re.split(r"\.\.\.|\u2026|\s/\s", quote) if (w := _words(p))]
    if not pieces:
        return None
    since = ""
    if sum(map(len, pieces)) <= SHORT_WORDS:
        since = ((now or datetime.datetime.now()) - datetime.timedelta(hours=SHORT_H)).isoformat(timespec="seconds")
    for t in sorted(texts, key=lambda t: t["at"], reverse=True):
        if t["at"] >= since and _holds(_words(t["text"]), pieces):
            return t
    return None
