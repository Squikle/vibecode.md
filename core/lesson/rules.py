"""The lessons of the project: read, told at the act they govern, filed, counted up. They are private: `.work/LESSONS.md` of the
main checkout, one for all lanes, which git never sees. With `"lessons": "docs"` in .kit/kit.json they are in the docs folder.

A lesson is a heading `## L<n>. [<acts>] <the rule>` and lines `- <what>: <text>`: `Guard` (the check that holds it), `Seen`
(how often it happened), `Also` (numbers of the file it came from), `From`, `Filed`, and whatever else it tells. The file is
searched, never read whole, so it has no limit. For other parts: `told`, `job` and `owed` (that one asks git: never in a tick)."""
import contextlib
import hashlib
import os
import re
import time
from pathlib import Path

import common
from lesson import both, fit, guards, take as forms

FILE = "LESSONS.md"
BEFORE = ".LESSONS.before"  # with a dot in front no search reads it
ACTS = ("start", "build", "review", "plan", "design", "docs", "answer")
OLDER = {"spawn": "start", "merge": "start", "pace": "start"}  # acts of the older kit, whose reader is the coordinator too
FEW = 3  # told for one job: more of them, and none is read
AGAIN = 2  # of those tagged for the act that came back, though no word of the job names them
WIDE = 220  # characters of a rule where it is told
SAME = 0.6  # so much of its words in one that is there, and a new lesson is a repeat
CHECK = 80  # characters of its check behind a rule that is told
STATES = 10  # so many of a private list are kept: git has no history of it
RECENT_DAYS = 14  # an older report's `lesson candidate:` is settled
HEAD = re.compile(r"^## L(\d+[a-z]?)\.[ \t]*(?:\[([^\]]*)\](?!\())?[ \t]*(.*?)\s*$")
FIELD = re.compile(r"^- ([A-Z][^:\n]{0,60}):\s*(.*)$")
TAG = re.compile(r"([a-z]+)(?::([a-z][a-z-]*|\*))?")
ID = re.compile(r"L?(\d+[a-z]?)", re.I)
CANDIDATE = re.compile(r"(?i)\blesson candidate:[ \t]*([^|\n]*[^|\s])")  # behind the `|` stands its check
LOGGED = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d LESSON[ \t]+(.*\S)")  # the older kit's log
DECLINED = "## Declined"
SEED = ("# Lessons\n\nThe project's own lessons, each told at the act it governs. Filed by `kit lesson add`, never by hand; "
        "searched, never read whole.\n")


def acts_of(raw):
    """([(act, role or None)], the words that are none) of a lesson's bracket."""
    acts, bad = [], []
    for word in re.split(r"[\s,]+", (raw or "").strip()):
        m = TAG.fullmatch(word)
        if m and (act := OLDER.get(m[1], m[1])) in ACTS:
            acts.append((act, None if m[2] in (None, "*") else m[2]))
        elif word:
            bad.append(word)
    return acts, bad


def parse(text, where=FILE):
    """The lessons of a register."""
    out, cur, last = [], None, None
    for k, row in enumerate(text.splitlines(), 1):
        if m := HEAD.match(row):
            acts, bad = acts_of(m[2])
            cur = {"id": f"L{m[1]}", "raw": m[2], "acts": acts, "bad": bad, "rule": m[3], "guard": "", "seen": 1, "last": "", "also": [],
                   "rest": [], "filed": "", "from": "", "where": f"{where}:{k}"}
            out.append(cur)
            last = None
        elif row.startswith("## "):
            cur = None
        elif cur and (m := FIELD.match(row)):
            key, value = m[1], m[2]
            if key in ("Guard", "Filed", "From"):
                last = key.lower()
                cur[last] = f"{cur[last]} | {value}" if cur[last] else value
            elif key == "Seen":
                cur["seen"] = int(n[1]) if (n := re.match(r"(\d+)", value)) else 1
                cur["last"] = n[1] if (n := re.search(r", last ([\d-]+)$", value)) else ""
            elif key == "Also":
                cur["also"] = [f"L{n}" for n in re.findall(r"\d+[a-z]?", value)]
            else:
                cur["rest"].append((key, value))
                last = None
        elif cur and row.strip():
            if last:
                cur[last] += " " + row.strip()
            else:
                cur["rest"].append(("", row.strip()))
    return out


def private():
    said = common.settings().get("lessons", ".work")
    return said != "docs" if said in ("docs", ".work") else common.refuse(
        f"`lessons` in .kit/kit.json is {said!r}", '"docs" for lessons in git, or take the line out')


def place(top=None):
    return common.work() / FILE if private() else common.docs(FILE, top=top or common.root())


def _in_git():
    """(why a private list would get into git, what to do), or None. Asked before every write, not only the first: a list may be
    copied to a computer whose clone has no such line, and a line may go again. A tracked file is never an ignored one."""
    top = common.work().parent
    if os.path.normcase(os.path.realpath(top / ".work")) != os.path.normcase(os.path.join(os.path.realpath(top), ".work")):
        return "`.work` is a link, so git cannot say whether it keeps the lessons private", f"a real folder {top.as_posix()}/.work"
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}  # a hook in a lane has the index of the lane

    def git(ok, *args):
        done = common.run(["git", *args], 60, cwd=top, env=env)
        if done.returncode in ok:
            return done.stdout.splitlines(), None
        words = (done.stderr.strip() or f"exit {done.returncode}").splitlines()[0]
        return [], (f"git did not answer: {words[:200]}", f'`git -C "{top.as_posix()}" status` shows what is wrong with it')
    held, silent = git((0,), "ls-files", "--", f":(top,icase).work/{FILE}", f":(top,icase).work/{BEFORE}")
    if held:
        names = " ".join(sorted({"/".join(x.split("/")[:2]) for x in held}))
        return f"git has {held[0]}, and lessons are private", f'tell the owner; they ask for it in their own `build` chat: git -C "{top.as_posix()}" rm -r -q --cached {names}, then commit that'
    names = f".work/{FILE}", f".work/.{FILE}.x.tmp", f".work/{BEFORE}/x.md"  # the second: what a killed write leaves
    hides, mute = git((0, 1), "check-ignore", "--", *names)
    if not (silent or mute) and len(hides) < len(names):
        return "git sees .work/, and lessons are private", f"a line `.work/` in {top.as_posix()}/.gitignore"
    return silent or mute


def _save(text):
    """Every change of the list goes through here. A private one leaves the state before in `.work/.LESSONS.before/`."""
    if private() and (found := _in_git()):
        common.refuse(*found)
    path = place()
    if private() and (old := common.read(path)) is not None and old != text:
        before = path.with_name(BEFORE)
        common.write(before / f"{time.time_ns()}.md", old)
        for state in sorted(before.glob("*.md"))[:-STATES]:
            state.unlink(missing_ok=True)
    common.write(path, text)


def _found(text):
    """(the lessons of a file, whatever form it has, {number: why it is none})"""
    return _own(text) if re.search(r"(?m)^## L\d+[a-z]?\.", text) else forms.read(text)


def _other():
    """(the list in the place that the setting does not name, its lessons): nobody reads it there."""
    path = common.docs(FILE) if private() else common.work() / FILE
    return path, _found(common.read(path) or "")[0]


def left():
    """What stands where nobody reads it: filed with the older kit, or before the setting was changed. One line, or ""."""
    path, found = _other()
    if not found:
        return ""
    stored = [_stored(x, _source(path)) for x in found]
    here = both.Here(map(_masked, lessons()), stored, (_source(place()), _source(path)))
    asked = [(x, here.of(x)[0]) for x in stored]
    new, less = sum(old is None for _, old in asked), {old["id"] for x, old in asked if old and both.lacks(x, old)}
    says = [f"{new} lessons that nobody is told"] * bool(new) + [f"{len(less)} with another count, check, act or note ({fold(less)})"] * bool(less)
    return f'{path} holds {" and ".join(says)}; if it is a list of mistakes: `kit lesson take "{path}"`' + (
        ', or `"lessons": "docs"` in .kit/kit.json to keep them in git' if private() else "") if says else ""


def lessons(mine=False):
    """Those on `main`, then what this checkout has more: in a lane its own new ones. `mine`: this checkout's first."""
    tops, out = {place(top).resolve(): top for top in (common.home(), common.desk())}, []
    for path, top in reversed(tops.items()) if mine else tops.items():
        have = {x["id"] for x in out}
        out += [x for x in parse(common.read(path) or "", _short(path, top)) if x["id"] not in have]
    return out


def _short(path, top):
    """As the agent that is told can open it: a lane has no `.work/` of its own, and it is started from another folder."""
    path, top = Path(path).resolve(), Path(top).resolve()
    return (path if private() else path.relative_to(top)).as_posix()


def of(act, role, lesson):
    """Is it tagged for this act? With a role, a tag for another role is not its own."""
    return any(a == act and (r is None or role is None or r == role) for a, r in lesson["acts"])


def sentence(text, wide=WIDE):
    """As much as has room, to the end of a sentence where there is one. What is cut ends in ` ...`: else it reads as the whole
    rule, and its "unless" is lost unseen."""
    text = " ".join(text.split())
    if len(text) <= wide:
        return text
    room = text[:wide - 4]
    cut = max((m.end() - 1 for m in re.finditer(r"[.;] ", room)), default=0)
    return (room[:cut] if cut > wide // 3 else room.rsplit(" ", 1)[0]) + " ..."


def line(lesson):
    times = f", {lesson['seen']} times" if lesson["seen"] > 1 else ""
    check = f" | check: {sentence(lesson['guard'], CHECK)}" if lesson["guard"] else ""
    return f"{lesson['id']} {sentence(lesson['rule'])} ({lesson['where']}{times}){check}"


def choose(all_of_them, act, role=None, about=""):
    """The lessons for an act. Without a job: each one tagged for it, the most repeated first. With one, `about` (its brief,
    its files): the few that fit it, also of those nobody has tagged, and the tagged ones that came back."""
    named = guards.again(all_of_them)
    back = {x["id"]: max(x["seen"] - 1, named[x["id"]]) for x in all_of_them}
    mine = [x for x in all_of_them if of(act, role, x)]
    mine.sort(key=lambda x: (-back[x["id"]], -fit.age(x)))
    if not about:
        return mine
    pool = mine + [x for x in all_of_them if not x["acts"]]
    got = [x for _, x, _, _ in fit.best(pool, about, FEW, lambda x: 1 if x["acts"] else fit.leans(x["rule"], act))]
    return got + [x for x in mine if back[x["id"]] and x not in got][:AGAIN]


def told(act, role=None, about=""):
    """The lines for an agent's first message: number, rule in one sentence, where it stands, its check. With a job the last
    line says how many more there are for that act: a rule that shares no word with the job is not dropped without a word. Then
    `left`, when a list waits to be taken over."""
    there = lessons()
    got = choose(there, act, role, about)
    more, word = sum(of(act, role, x) for x in there) - sum(of(act, role, x) for x in got), f"{act}:{role}" if role else act
    return [line(x) for x in got] + [f"{more} more for {word}: `kit lesson for {word}`"] * bool(more) + list(filter(None, [left()]))


def owed(everything=False):
    """A line for each lesson without a check that stands in the code, the most repeated first; [] when all have one."""
    return [guards.line(x) for x in guards.judge(lessons(), common.main_checkout()) if everything or x["owed"]]


def job(name):
    """What is known of a job when it starts: its brief and its spec."""
    if not re.fullmatch(r"[\w.-]+", name):
        common.refuse(f"{name!r} is no job's name", "the word after `kit start`", 2)
    texts = [common.read(path) for path in (common.work() / name / "brief.md", common.docs("specs", f"{name}.md"),
                                            common.docs("specs", "done", f"{name}.md"))]
    return "\n".join(filter(None, texts)) or common.refuse(
        f"no .work/{name}/brief.md and no spec {name}.md", '`--about "<what it is>"` instead', 2)


# --- writing

def _next(texts, step=1):
    """The next number. A lane's lesson is on no other branch yet, so the last one given out is kept for all of them. Those of the
    list in the other place count too: it may still be taken over."""
    seen = common.work() / "kit" / "lesson.json"
    there = [int(m[1]) for text in texts for m in re.finditer(r"(?m)^## L(\d+)", text)]
    last = max([0, *there, *(int(re.match(r"\d+", n)[0]) for x in _other()[1] for n in x["ids"])])
    n = max(last, (common.read(seen) or {}).get("last", 0)) + step
    common.write(seen, {"last": n})
    return n


def _with(text, blocks, declined=()):
    head, mark, tail = text.partition(f"\n{DECLINED}")
    if more := [row for row in declined if row not in tail.splitlines()]:
        mark, tail = True, (tail.rstrip("\n") or "\n") + "\n" + "\n".join(more) + "\n"
    return head.rstrip("\n") + "\n\n" + "\n\n".join(blocks) + "\n" + (f"\n{DECLINED}{tail}" if mark else "")


def _flat(text):
    return " ".join((text or "").split())


def alike(rule, there):
    """The lesson that says the same already, or None."""
    new = fit.words(rule)
    best = max(((sum((fit.words(x["rule"]) & new).values()) / max(1, min(sum(new.values()), sum(fit.words(x["rule"]).values()))), n)
                for n, x in enumerate(there) if x["rule"]), default=(0, 0))
    return there[best[1]] if best[0] >= SAME and sum(new.values()) > 1 else None


def tags(acts):
    """The bracket of a lesson from `--act` words; a word that is no act is refused."""
    said = " ".join(acts).replace(",", " ")
    found, bad = acts_of(said)
    if bad or not found:
        common.refuse(f"{' '.join(bad) or 'nothing'} is no act",
                      f"--act {'|'.join(ACTS)}, with `:<role>` when only that role needs it", 2)
    return " ".join(said.split())


def add(rule, acts, guard="", source="", new=False):
    """Files a lesson under the next number: that number."""
    said = tags(acts)
    if not (rule := _flat(rule)) or rule.startswith("<"):
        common.refuse("no rule", "say what to do next time, in one sentence", 2)
    with common.lock("lesson"):
        there = lessons()
        if not new and (old := alike(rule, there)):
            common.refuse(f"{old['id']} says it already: {sentence(old['rule'], 120)}",
                          f'`kit lesson again {old["id"]} --why "<why its check missed>"`; it is another one: --new')
        text = common.read(place()) or SEED
        n = _next([text, common.read(place(common.home())) or ""])
        block = [f"## L{n}. [{said}] {rule}", *([f"- Guard: {_flat(guard)}"] if guard else []),
                 *([f"- From: {_flat(source)}"] if source else []), f"- Filed: {time.strftime('%Y-%m-%d %H:%M')}"]
        _save(_with(text, ["\n".join(block)]))
    return f"L{n}"


def _edited(text, number, act):
    """The list with the lines of one lesson rewritten: `act(lines, the lesson) -> lines`."""
    rows = text.splitlines()
    at = next((k for k, row in enumerate(rows) if (m := HEAD.match(row)) and f"L{m[1]}" == number), None)
    if at is None:
        common.refuse(f"no {number} in {place()}", "`kit lesson for <act>` or a search in that file shows the numbers", 2)
    end = next((k for k in range(at + 1, len(rows)) if rows[k].startswith("## ")), len(rows))
    body = [row for row in rows[at:end] if row.strip()]
    return "\n".join([*rows[:at], *act(body, parse("\n".join(body))[0]), "", *rows[end:]]).rstrip("\n") + "\n"


def _change(number, act):
    """In the list of this checkout. What `act` gets was read under the lock, so of two at once neither is lost."""
    with common.lock("lesson"):
        _save(_edited(common.read(place()) or "", number, act))


def named(word):
    """The lesson a number names, also by a number it brought along from another file."""
    m = ID.fullmatch(word)
    number, all_of_them = f"L{m[1].lower()}" if m else "", lessons()
    return next((x for x in all_of_them if x["id"] == number), None) or next(
        (x for x in all_of_them if number in x["also"]), None) or common.refuse(f"no lesson {word}", left() or "a number as in `L12`", 2)


def again(word, why, guard=""):
    """It happened again: the count goes up, with the reason its check missed; a new check takes the old one's place."""
    old = named(word)
    if not (why := _flat(why)) or why.startswith("<"):
        common.refuse(f"{old['id']} had {'the guard: ' + sentence(old['guard'], 160) if old['guard'] else 'no guard at all'}. Why did it miss?",
                      f'kit lesson again {old["id"]} --why "<why>" --guard "<the check that will catch it>"', 2)
    day, times = time.strftime("%Y-%m-%d"), []

    def act(rows, now):
        times.append(now["seen"] + 1)
        return both.counted([*(both.past(rows) if guard else rows), *([f"- Guard: {_flat(guard)}"] if guard else []), f"- Missed {day}: {why}"], times[0], day)
    _change(old["id"], act)
    return old["id"], times[0]


def guard(word, check):
    """The check that holds a lesson from now on; the one before stays readable."""
    old = named(word)
    if not (check := _flat(check)) or check.startswith("<"):
        common.refuse("no check", "a name that can be looked up: a file, a test, a command", 2)
    _change(old["id"], lambda rows, _: [*both.past(rows), f"- Guard: {check}"])
    return old["id"]


def tag(words, acts):
    """Sets the acts of lessons, `L4,L7-9`."""
    said = tags(acts)
    have, want = {x["id"] for x in lessons()}, unfold(words)
    if lost := [n for n in want if n not in have]:
        common.refuse(f"no lesson {', '.join(lost)}", "`kit lesson check` names those without an act", 2)
    with common.lock("lesson"):
        text = common.read(place()) or ""
        for number in want:
            text = _edited(text, number, lambda rows, x: both.acted(rows, x, said))
        _save(text)
    return want


def decline(what, why):
    with common.lock("lesson"):
        text = common.read(place()) or SEED
        text = text if DECLINED in text else text.rstrip("\n") + f"\n\n{DECLINED}\n"
        _save(text.rstrip("\n") + f"\n- {_flat(what)} (declined: {_flat(why)})\n")


# --- check

def fold(ids):
    """`L6, L9, L12-14`."""
    out, plain = [], sorted(int(i[1:]) for i in ids if i[1:].isdigit())
    for n in plain:
        if out and out[-1][1] == n - 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ", ".join([f"L{a}" if a == b else f"L{a}-{b}" for a, b in out] + sorted(i for i in ids if not i[1:].isdigit()))


def unfold(words):
    out = []
    for word in re.split(r"[\s,]+", " ".join(words).strip()):
        m = re.fullmatch(r"L?(\d+)-L?(\d+)", word, re.I)
        out += [f"L{n}" for n in range(int(m[1]), int(m[2]) + 1)] if m and int(m[2]) - int(m[1]) < 2000 else [
            f"L{n[1].lower()}" if (n := ID.fullmatch(word)) else common.refuse(f"{word!r} is no number", "as in `L4 L7-9`", 2)]
    return out


def waiting(now=None):
    """[(where, text)]: a `lesson candidate:` of a report of the last days, or a LESSON line of the older kit's log, that is
    neither filed nor declined."""
    held, work, now, out = both.norm(common.read(place()) or ""), common.work(), now or time.time(), []
    files = [(work / "coordinator-log.md", LOGGED)]
    for path in sorted({*work.glob("*/report*.md"), *work.glob("*/review*.md")}):
        with contextlib.suppress(OSError):
            files += [(path, CANDIDATE)] if now - path.stat().st_mtime < RECENT_DAYS * 86400 else []
    for path, form in files:
        for k, row in enumerate((common.read(path) or "").splitlines(), 1):
            if (m := form.search(row)) and not m[1].startswith("<") and _start(m[1]) not in held:
                out.append((f".work/{path.relative_to(work).as_posix()}:{k}", m[1]))
    return out


def _start(text):
    """What a candidate is known by. Words only: `decline` is printed with it, and a shell runs what stands in `` or $()."""
    return both.norm(text)[:60]


def _twice(there):
    """What is said of each number that stands twice."""
    at = {}
    for x in there:
        at.setdefault(x["id"], []).append(x["where"])
    return [f"{number} is there twice: {', '.join(where)}" for number, where in at.items() if len(where) > 1]


def problems():
    """What `check` says: a line each, with what to do."""
    there, out = lessons(), []
    for x in there:
        if x["bad"]:
            out.append(f"{x['where']}: {x['id']}: {' '.join(x['bad'])} is no act; `kit lesson tag {x['id']} --act <{'|'.join(ACTS)}>`")
    out += [f"{said}; give the second one the next free number" for said in _twice(there)]
    if private() and common.read(place()) is not None and (found := _in_git()):
        out.append("; fix: ".join(found))
    out += filter(None, [left()])
    if bare := [x["id"] for x in there if not x["acts"] and not x["bad"]]:
        out.append(f"{len(bare)} without an act, told only where a job's words fit: {fold(bare)}; `kit lesson tag <numbers> --act <act>[:<role>]`")
    out += [f'{where}: not filed: {sentence(text, 120)}; `kit lesson add "<the rule>" --act <act> --from "{where}"`, or '
            f'`kit lesson decline "{_start(text)}" "<why>"`' for where, text in waiting()]
    return out


# --- from another file

PLAIN = re.compile(r"\b(p)(ass)\b(?![^\n:=]{0,45}(?::|=>?|->|\bis\b)\W{0,4}(?=\S*\d)(?=\S*[a-z])\S{6,})|\b(k)(ey)(?=\s+is\s+[a-z]+\b)", re.I)


def _safe(text):
    """Without what looks like a password or key. "The last pass: green" and "a key is missing" are sentences, so they stay."""
    from find.mask import mask
    return mask(PLAIN.sub(lambda m: "\u2060".join(filter(None, m.groups())), text)).replace("\u2060", "")


def _source(path):
    """What a `From` line calls a file: its path in the project. One from outside gets a mark of its folder: the list of another
    project has the same name, and its L1 is not this one."""
    path = Path(path).resolve()
    tops = {Path(x).resolve() for x in (common.root(), common.home(), common.main_checkout(), common.main_tree())}
    if top := max(filter(path.is_relative_to, tops), key=lambda x: len(x.parts), default=None):  # one may lie in another
        return path.relative_to(top).as_posix()
    return f"{path.name} ({hashlib.sha256(path.parent.as_posix().encode()).hexdigest()[:6]})"


def _masked(x):
    """A lesson here as another file would hold it: else one with a password in it is a new one there each time."""
    return {**x, **{key: _safe(x[key]) for key in ("rule", "guard")}, "rest": [(label, _safe(text)) for label, text in x["rest"]]}


def _block(x, number, name, acts, hide, twin=""):
    ids = [n for n in x["ids"] if n != number]
    said, rule = x["tag"] or "", x["rule"]
    if said and not acts_of(said)[0]:  # a title may begin with a bracket of its own
        said, rule = "", f"[{said}] {rule}"
    was, said = said, " ".join(acts) or said
    rows = [f"## L{number}. " + (f"[{said}] " if said or rule.startswith("[") else "") + rule, *([f"- Guard: {x['guard']}"] if x["guard"] else []),
            *([f"- Seen: {x['seen']} times" + (f", last {x['last']}" if x.get("last") else "")] if x["seen"] > 1 else []),
            *([f"- Also: {', '.join('L' + n for n in ids)}"] if ids else [])]
    own = {"Seen": "Seen before", "Also": "Also said", "From": "From before", "Filed": "Filed before", "": "More"}  # those lines are the list's
    rows += [f"- {own.get(label, label)}: {text if label else text.lstrip('- ')}" for label, text in x["rest"] if label != both.TWIN]
    rows += [f"- {both.TWIN}: {twin}"] if twin else []
    rows += [f"- Acts before: {was}"] if was and was != said else []
    moved = f", there L{x['ids'][0]}" if x["ids"] and number not in x["ids"] else ""
    rows += [f"- From: {name}, line {x['line']}{moved}", *([f"- Filed: {x['date']}"] if x["date"] else [])]
    return "\n".join(hide(row) for row in rows)


def _stored(x, name):
    """A lesson of another file as it would stand here, with nothing changed: only that can be compared."""
    number = (x["ids"] or ["0"])[0]
    return {**parse(_block(x, number, name, (), _safe))[0], "ids": [f"L{n}" for n in x["ids"]], "came": x.get("from", "")}


def _own(text):
    """What `take.read` gives, of a list in this form: the docs folder's, or another project's."""
    return [{"ids": [x["id"][1:], *(n[1:] for n in x["also"])], "tag": x["raw"], "rule": x["rule"], "guard": x["guard"], "seen": x["seen"], "last": x["last"], "from": x["from"],
            "rest": x["rest"] + [("From", x["from"])] * bool(x["from"]), "date": x["filed"], "line": int(x["where"].rsplit(":", 1)[1])}
            for x in parse(text)], {}


def taking(path, acts=(), kept=()):
    """Reads one file into the register. `kept`: numbers that no lesson gets anew, those of the other files to come. One that is
    here already gets the count, check and acts that only the file knows.
    {"new", "had", "more", "worded", "clash", "twins", "gone", "numbers", "none", "moved", "hidden", "homes"}; run twice it adds nothing."""
    path = Path(path)
    text = common.read(path)
    if text is None:
        common.refuse(f"no file {path}", "the file that holds the lessons", 2)
    if path.resolve() == place().resolve():
        common.refuse(f"{path} is the project's own list", "name another file", 2)
    if row := forms.wide(text):
        common.refuse(f"{path}, line {row}: a table of lessons with more columns, a form that is not known", "take a copy of the file without that table and say what stayed out, or take the list it was made from", 2)
    found, none = _found(text)
    if not found:
        common.refuse(f"{path} holds no lesson in a form that is known", "`kit lesson --help` shows the forms", 2)
    name = _source(path)
    places = (_source(place()), name) if name == _source(_other()[0]) else None
    stored = [_stored(x, name) for x in found]
    hidden, new, had, moved, blocks, more, worded, clash, twins, gone = [], [], 0, [], [], set(), [], set(), [], []
    with common.lock("lesson"):
        mine = common.read(place()) or SEED
        if twice := _twice(parse(mine, _short(place(), common.desk()))):  # else a check goes to the first of the two
            common.refuse("; ".join(twice), "give the second one the next free number, then take again", 2)
        there = parse(mine) + (parse(common.read(place(common.home())) or "") if place() != place(common.home()) else [])
        used, fresh, here = {x["id"] for x in there}, [], both.Here(map(_masked, there), stored, places)
        for x, as_here in zip(found, stored):
            if here.of(as_here)[0]:
                had += 1
                continue
            here.add(as_here)
            number = next((n for n in x["ids"] if f"L{n}" not in used), None)
            used.add(f"L{number}")
            fresh.append((number, x, as_here))
        filed = {}
        for x in there:
            filed.setdefault(both.flat(_safe(x["rule"])), x["id"])
        for number, x, as_here in sorted(fresh, key=lambda one: (one[0] is None, int(re.match(r"\d+", one[0] or "0")[0]), one[1]["line"])):
            if number is None:  # its own number is taken: a new one above all of them, so no other lesson moves
                number = str(_next([mine, *(f"## {n}" for n in used), *(f"## L{n}" for n in (*none, *kept))]))
                moved += [(x["ids"][0], number)] if x["ids"] else []
                used.add(f"L{number}")

            def hide(row, number=number):
                if (safe := _safe(row)) != row:
                    hidden.append(f"L{number}")
                return safe
            twin = as_here["rule"] and filed.setdefault(both.flat(as_here["rule"]), f"L{number}")
            twin = "" if twin == f"L{number}" else twin
            twins += [(f"L{number}", twin)] if twin else []
            blocks.append(_block(x, number, name, acts, hide, twin))
            new.append(f"L{number}")
        now = _with(mine, blocks, [row for row in text.partition(f"\n{DECLINED}")[2].splitlines() if row.startswith("- ")]) if blocks else mine
        def seen():
            return both.Here(map(_masked, parse(now)), stored, places)
        here = seen()
        for x in stored:  # also of two in that file that say the same: the second one's check is not lost
            old, why = here.of(x)
            if not old:  # it is on `main`, and this lane has not got it yet
                continue
            if lost := both.lacks(x, old):
                now = _edited(now, old["id"], lambda rows, was, x=x, old=old: both.brought(rows, x, old))
                clash |= {old["id"]} if "both" in (lost.get("check"), lost.get("acts")) else set()
                more.add(old["id"])
                here = seen()
            if why == "number" and both.flat(x["rule"]) != both.flat(old["rule"]):
                worded.append(old["id"])
            if not places and x["id"] not in (old["id"], *old["also"], "L0"):
                gone.append((x["id"], old["id"]))
        if now != mine:
            _save(now)
        _next([f"## {n}" for n in (*used, *(f"L{n}" for x in found for n in x["ids"]))], 0)  # nobody gets one of these again
    return {"new": new, "had": had, "more": sorted(more - set(new)), "worded": worded, "clash": sorted(clash), "twins": twins, "gone": gone,
            "numbers": sorted({n for x in found for n in x["ids"]}), "none": none, "moved": moved, "hidden": sorted(set(hidden)),
            "homes": len(re.findall(r"(?:[A-Z]:\\Users\\|/Users/|/home/)\w", "\n".join(blocks)))}
