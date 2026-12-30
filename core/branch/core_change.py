"""A change of vibecode's core goes in by the owner's yes alone. The core's is what takes away, loosens or replaces something that vibecode
ships; what only adds something about the project's own subject is the project's. Where vibecode itself is built, it is each rule (`HERE_FORM`). The reviewer of a job on vibecode itself says which it is,
in the line `Core:`, and code sees the plainest ones by itself. Only the merge waits. Its commit is the record, which
`deploy/changed.py` reads for `kit status`."""
import argparse
import contextlib
import hashlib
import io
import json
import re
import sys
from datetime import datetime

import common
from branch import records, shared
from deploy import changed, look
from find import mask

WARNING = ("this changes what vibecode ships. That was tested and polished with much human attention; a new change can lose some of it, and a "
           "model can drift into its own conclusions, so the same quality is no longer promised.")
UNREAD = "nobody has reviewed it"
WAITING = "Waiting for your yes: "  # and the order that lets the jobs in: the last line of each message behind the question, until they answer
OUR_LINE = re.compile(r"\s+".join(map(re.escape, WAITING.split())), re.I)
MARKS = re.compile(r"[\s\"'\u201c\u201d\u2018\u2019\u00ab\u00bb>*_`.!\\]*")  # of a quote or of bold type, around a line sent back: they say nothing, a thumb down does
FIRST_SOMETHING = re.compile(r"\b(?:after|once|when|before|first)\b", re.I)  # `owner.NO` lacks these: "let it in" and "after the backup" below it
FORM = ('add "Core: no", or "Core: <rule of ours> -> <what holds now>; may cost: <what>". The core\'s is what takes away, loosens or replaces something '
        "vibecode ships (a rule, a check, a review, a guard, a role or its model). What only adds something about this project's own subject is the "
        "project's: no. So is what puts back what vibecode ships. In doubt it is the core's")
HERE_FORM = ('add "Core: no", or "Core: <what held> -> <what holds now>; may cost: <what>". Here, where vibecode is built, the core\'s is a rule, a duty, a '
             "role, its model or a value that is added, removed or changed, and a check, a review or a guard that asks for less. A mend that brings back what "
             "was agreed, tests, speed, a clearer message and docs that only describe are: no. So is a feature that the owner ordered, but not a rule that "
             "came along with it unordered. In doubt it is the core's")
RULES = re.compile(r"(?:core|skills|machine|commands|\.opencode)/|update\.md$|(?:.*/)?(?:agents|claude)\.md$")  # there these tell agents what to do
HERE = re.compile(r"core/roles/(?:briefs/.*|(?:values|audit)\.md|(?:roles|models)\.json)|core/design/(?:how|mistakes)\.md")  # code sees these there, whatever the review says
LOCK = re.compile(  # and what this lock itself runs on, what says things to every role, each guard: its name with any ending, or as a folder, which Python takes before the file
    r"core/(?:common|kit|branch/(?:asked|asks|cli|core_change|mend|merge|merge_gate|ready|records|review|shared|state)|deploy/(?:changed|look|stub)|engine/(?:opencode|said|turns)"
    r"|find/mask|owed/answers|pulls/look|roles/(?:goal|login_files|owner|roles|spawn|start)|view/words)(?:\.[\w.-]+)?(?:/.*)?|core/guard/(?!tests/|[^/]*\.md$).+")
JUDGES = "reviewer", "plan-review", "security", "auditor"  # weaker, they miss more, and nobody sees it
RUNS = " (a program: our guards may not see what it writes or starts)"
UNKNOWN = " (not found on this computer: maybe a program, and our guards may not see what it writes or starts)"
SETTINGS = ".kit/kit.json"
OURS = "move us to the new vibecode, with our models"  # all that they had comes along: each model and each effort (`_named`)
EFFORTS = "none", "minimal", "low", "medium", "high", "xhigh", "max"


def on_vibecode() -> bool:
    """Is it a job on vibecode: on the hidden folder of a project, or in the repository where vibecode is built?"""
    return bool(common.OF) or look.is_kit(common.main_checkout())


def _form() -> str:
    return FORM if common.OF else HERE_FORM


def told(rows: list[str], file: str) -> str:
    """`no`, or what a review says of the core. `rows`: its lines `Core:`."""
    real = [x for x in rows if x.lower().rstrip(". ") != "no"]
    if not rows:
        common.refuse(f'no line "Core:" in {file}, and this job is on vibecode itself', _form())
    if odd := next((x for x in real if not re.search(r"\S\s*(?:->|→)\s*\S.*\bmay cost: *\S", x, re.I)), None):
        common.refuse(f'the line "Core: {odd[:120]}" does not say what held, what holds now and what that may cost', _form())
    return " | ".join(mask.mask(x) for x in real) or "no"


def says(b: dict, asked: str | None = None) -> str:
    """What this job changes of the core, for the owner to read; "" when that is nothing. `asked`: words of theirs, maybe from before
    there was a job. Then without what those are enough for: a model and an effort that they ordered (`_named`). A weaker judge is none of
    these, for they hear first what it may cost."""
    if not on_vibecode():
        return ""
    base, head = b["ready"]["base"], b["ready"]["head"]
    return _says(base, head, b["review"], asked)


def _says(base: str, head: str, review: dict | None, asked: str | None = None) -> str:
    paths = shared.told("diff", "--name-only", "--no-renames", "-z", base, head).split("\0")[:-1]
    if not common.OF:
        return _here(paths, head, review, base)
    made = tuple(common.engine().OWN["generated"])  # the gate holds them to what `kit roles gen` writes
    kits = [x for x in paths if _the_kits(x, base, head)]
    odd = look.foreign(common.main_checkout(), head, kits) if kits else []
    if kits and not odd and all(x in kits or x.startswith(made) for x in paths):
        return ""  # an update, whole: it is what ships
    # OpenCode takes roles from these too, from `mode/` before the one that the kit wrote under the same name
    odd += [x for x in paths if re.match(r"\.opencode/(?:agents?|modes?)(?:/|$)", x, re.I) and not x.startswith(made) and x not in odd]
    return " | ".join([*_by(review), *([f"files of the kit itself: {shared.names(odd)}"] if odd else []), *_settings(base, head, asked)])


def _by(review: dict | None) -> list[str]:
    """What its review says."""
    if review and review.get("core") is None:
        common.refuse(f'review {review["n"]} has no line "Core:"', f"its reviewer reviews it again: {_form()}")
    return [review["core"]] if review and review["core"] != "no" else []


def _here(paths: list[str], head: str, review: dict | None, base: str | None = None) -> str:
    """Where vibecode itself is built. No text that tells agents what to do goes in without a review, nor other parts of `core/`."""
    known = {x.casefold() for x in shared.told("ls-tree", "--name-only", "-z", base or head, "core/").split("\0")}
    # one that is new right in `core/` runs in place of Python's own, for that folder is the first it looks in: `core/hashlib.py`
    new = lambda x: x.startswith("core/") and "/".join(x.split("/")[:2]) not in known
    seen = [x for x in paths if HERE.fullmatch(low := x.casefold()) or LOCK.fullmatch(low) or base and new(low) or re.search(r"~\d", x)]  # a disk may take `Values.md` and `VALUES~1.MD` for it
    if not review and any(RULES.match(x.casefold()) for x in paths):
        common.refuse("no review says whether this changes vibecode's core", f"let it be reviewed; in the review {_form()}")
    # with a mark of the text itself: a yes is for that one, not for what the same files say after one commit more
    mark = hashlib.sha256(shared.told("ls-tree", head, "--", *seen).encode()).hexdigest()[:8] if seen else ""
    engine = _engine(*(_read(x, common.main_checkout()) for x in (base, head))) if base and SETTINGS in paths else []
    if odd := [x for x in paths if x != SETTINGS and x.casefold() in (SETTINGS, ".kit")]:  # a link, or a name that a disk takes for them
        engine.append(f"{shared.names(odd)} may stand in for {SETTINGS}, so nobody can see what it changes")
    return " | ".join([*_by(review), *engine, *([f"what the roles are told and run on, and the lock on it, in {shared.names(seen)} (this text: {mark})"] if seen else [])])


def refuse_written(judged: str, made: str) -> None:
    """The project's `before_merge` writes into a merge when this lock and the review have looked already. So what is judged goes in by a job alone."""
    if not on_vibecode():
        return
    paths = shared.told("diff", "--name-only", "--no-renames", "-z", judged, made).split("\0")[:-1]
    if odd := [x for x in paths if RULES.match(low := x.casefold()) or low == ".kit" or low.startswith(".kit/") or _the_kits(x, judged, made)]:
        common.refuse(f"before_merge writes {shared.names(odd)}, and neither a review nor the owner has seen that", "take it out of `.kit/profile.py`: a change there is a job of its own")


def _the_kits(path: str, *commits) -> bool:
    """A file of the kit, or one that a disk may take for one of its files or settings: `Tools/Kit/`, `KIT~1`."""
    low = path.casefold()
    if low.startswith(look.KIT) or re.search(r"~\d", path) or low.startswith((".kit/", "agents.md")) and not path.startswith((".kit/", "AGENTS.md")) \
            or low == ".kit" or low == SETTINGS and path != SETTINGS:  # `.kit` as a file is a link: what it leads to would be the settings
        return True
    return path.startswith(common.engine().OWN["guarded"][0]) and any(_text(x, path).startswith(look.MARK.decode()) for x in commits)


def _settings(base: str, head: str, asked: str | None) -> list[str]:
    """What `.kit/kit.json` loosens of what ships, and each other model or effort: that is the owner's money. Back to what ships is none of it,
    unless the owner had chosen otherwise (`his`)."""
    from roles import roles
    was, now = (_read(x) for x in (base, head))
    if now is None:
        return _engine(was, now)
    if was == now:
        return []
    was = was or {}
    kit, known, out = roles._kit("roles"), roles._kit("models"), _engine(was, now)
    for name in kit:
        for key in ("deny", "may_spawn"):
            old = _in(was, "roles", name).get(key) or []
            if new := [x["shell"] if isinstance(x, dict) else x for x in _in(now, "roles", name).get(key) or [] if x not in old]:
                out.append(f"{name}: `{key}` + {', '.join(map(str, new))}")
    if new := [str(x) for x in now.get("let_in") or [] if x not in (was.get("let_in") or [])]:
        out.append(f"`let_in` + {', '.join(map(_what, new))}")
    rows = {}
    for name in (x for x in kit if "model" in kit[x]):
        ships, old, new = (_runs(x, name, kit[name], known) for x in ({}, was, now))
        for who in {**old, **new}:
            first, had, runs = (x.get(who, x[name]) for x in (ships, old, new))
            for key, more in (("id", runs["rank"] > had["rank"]), ("effort", _more(had["effort"], runs["effort"]))):
                show = "model" if key == "id" and runs["model"] != had["model"] else key
                if runs[key] == had[key] or runs[key] == first[key] and not had["his"] or asked and (more or name not in JUDGES) and _named(asked, {name, who}, runs[show]):
                    continue
                rows.setdefault(f"{'model' if key == 'id' else key} {had[show]} -> {runs[show]}", []).append(who)
    return out + [f"{', '.join(who)}: {what}" for what, who in rows.items()]


def _named(asked: str, who: set, runs: str) -> bool:
    """Is all that they wrote the order to run this role on this model or effort, or `OURS`? No other sentence is read, whatever it names: "what do our models cost?" """
    from roles import owner
    if re.fullmatch(rf"(?:(?:yes|ok),? )?{OURS.replace(', ', ',? ').replace('our', '(?:our|my)')}[.!]?", owner.flat(asked), re.I):
        return True
    return owner.ordered(asked, who, runs)


def _engine(was: dict | None, now: dict | None) -> list[str]:
    """Another engine says what the chats hold, and so each yes of the owner: `fake` reads them from a file that an agent can write."""
    if now is None:
        return [f"{SETTINGS} is a link or cannot be read, so nobody can see what it changes"]  # one with a broken text is red in the gate before this
    old, new = ((x or {}).get("engine", common.DEFAULTS["engine"]) for x in (was, now))
    return [f"`engine`: {old} -> {new}, which decides what counts as the owner's words"] * (old != new)


def _what(name: str) -> str:
    """A plug-in and a tool server run; a skill and a rule file are texts."""
    name, has = mask.host(name) or name, common.engine().left_out()
    if any(name in has.get(kind, ()) for kind in ("plug-ins", "tool servers")):
        return name + RUNS
    return name if name == "rules" or name in has.get("skills", ()) else name + UNKNOWN


def _text(commit: str, path: str) -> str:
    """In vibecode's own repository; "" when it is not there."""
    return shared.git("show", f"{commit}:{path}", cwd=common.home()).stdout


def _read(commit: str, there=None) -> dict | None:
    """The project's settings there, as `common.read` takes them from the disk. None: a link, or what cannot be read."""
    there = there or common.home()
    if not (row := shared.told("ls-tree", commit, "--", SETTINGS, cwd=there)):
        return {}
    try:
        said = None if row.startswith("12") else json.loads(shared.told("show", f"{commit}:{SETTINGS}", cwd=there).removeprefix("\ufeff"))
    except ValueError:
        return None
    return said if isinstance(said, dict) else None


def _in(rows, *keys) -> dict:
    for key in keys:
        rows = rows.get(key) if isinstance(rows, dict) else None
    return rows if isinstance(rows, dict) else {}


def _runs(own: dict, name: str, kit: dict, known: dict) -> dict:
    """{the role, and each kind of it: the model and the effort it runs on}. The rank is the kit's (`rank`), whatever the project says."""
    role = {**kit, **_in(own, "roles", name)}
    out = {}
    for who, one in {name: role, **{f"{name}-{kind}": {**role, **x} for kind, x in _in(role, "kinds").items() if isinstance(x, dict)}}.items():
        model = {**known.get(one["model"], {}), **_in(own, "models", one["model"])}
        out[who] = {"model": one["model"], "id": model.get("id"), "rank": rank(one["model"], model.get("id"), known), "effort": one["effort"], "his": "his" in one}
    return out


def rank(name: str, id_: str | None, known: dict) -> int:
    """How strong a model is, by the kit's own list `known`: by what runs, also from another provider (`bedrock/us.anthropic.claude-opus-5-6-v1:0`); else by
    the kit's name for it, for `kit owner model` puts another maker's model there. A name and a model that it does not know: 0."""
    flat = lambda x: re.sub(r"[._]", "-", (x or "").casefold()).rsplit("/", 1)[-1]
    for called, one in known.items():
        # nothing around it but what providers add: a small model is often named after the strong one that taught it
        if re.fullmatch(rf"(?:(?:[a-z]+-)?anthropic-)?(?:claude-)?(?:{re.escape(flat(one['id']))}|{re.escape(flat(called))})(?:[-@]\d{{8}})?(?:-v\d+(?::\d+)?)?", flat(id_)):
            return one["rank"]
    return known.get(name, {}).get("rank") or 0


def weaker(had: dict, runs: dict) -> bool:
    return had["rank"] > runs["rank"] or _more(runs["effort"], had["effort"])


def judges(top) -> list[tuple[str, dict, dict]]:
    """(role or kind, what ships, what it runs on) of each that judges and runs weaker here than vibecode ships it, whoever wrote that."""
    from roles import roles
    own, kit, known = common.read(top / SETTINGS), roles._kit("roles"), roles._kit("models")
    out = []
    for name in JUDGES:
        ships = _runs({}, name, kit[name], known)
        out += [(who, x, runs) for who, runs in _runs(_in(own), name, kit[name], known).items() if weaker(x := ships.get(who, ships[name]), runs)]
    return out


def _more(old: str, new: str) -> bool:
    return old in EFFORTS and new in EFFORTS and EFFORTS.index(new) > EFFORTS.index(old)


def arguments(p: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """Those of `kit merge`, which this lock reads before it."""
    p.add_argument("--head", metavar="SHA", help="default: the ready one")
    p.add_argument("--unreviewed", metavar="WHY", help="with no review that says ready: with --words, or to take back one whole merge that does harm; never for fixed files")
    p.add_argument("--words", metavar="THEIRS", help="the owner's yes to a change of vibecode's core or to a job that nobody reviewed, letter by letter; the refusal of a merge says when")
    p.add_argument("--since", metavar="NEWEST", help="with --words: the owner's newest message in that chat, word for word, when they wrote more after that yes, and none of it says no, puts it off or asks for something first")
    p.add_argument("--unread", metavar="WORDS", help="the chats cannot be read: who confirms, and what: that the owner typed nothing to the builder, or that what they typed was handed in anew")
    return p


def first(argv: list[str]) -> int:
    """`kit.py` asks this in a process of its own before it loads `kit merge`: that loads files which a review alone lets in, and in Python each
    of them can put its own answer in this one's place. Here only files of `LOCK` run. `kit merge` asks once more, at the commit it makes."""
    p = argparse.ArgumentParser(prog="kit merge", allow_abbrev=False)
    p.add_argument("id")
    a = arguments(p).parse_args(argv)
    try:
        return _first(a)
    except common.Refused as e:
        if e.code != 3:
            raise
        print(f"NOT NOW {a.id}: {e.why}")
        return 3


def _first(a) -> int:
    with contextlib.redirect_stdout(io.StringIO()):  # what is said of a merge, `kit merge` says
        shared.whose(a.id)
        shared.refuse_elsewhere()  # before all else, as `kit merge` does: git runs in the main checkout
        b = shared.need(a.id)
        if not on_vibecode() or b["below"] in ("merged", "closed", "queued") or not (head := shared.tip(b)):
            return 0
        joined = shared.git("merge-tree", "--write-tree", "refs/heads/main", head)  # not `compose`: for a clash that loads a file outside the lock
        if not joined.returncode and joined.stdout.strip() == shared.told("rev-parse", "refs/heads/main^{tree}").strip():
            return 0  # it came in by hand or on the server, and is only written down now
        if not b["ready"] or b["ready"]["head"] != head:
            common.refuse(f"{a.id} stands at {head[:12]}, and that was not handed in", f"kit ready {a.id}")
        if what := says(b):
            if not a.unreviewed and (b["review"] or {}).get("verdict") != "ready":
                common.refuse(f"{a.id} changes vibecode's core, and no review says that {head[:12]} is ready", "let it be reviewed first")
            allowed(a, b, what)
    return 0


def allowed(a, b: dict, what: str) -> str:
    """The line for the merge commit, once the owner has said yes to `what`; else a refusal, which stands in the coordinator's chat."""
    if not what:
        if a.words and not a.unreviewed:
            print(f"--words was not needed: {a.id} changes nothing of vibecode's core", file=sys.stderr)
        return ""
    if not (a.words or "").strip():
        common.refuse(f"{a.id} changes vibecode's core: {what}. Put that to the owner, with each other job that waits for their yes, each by its id in backticks (`{a.id}`: their yes is looked up by it), and this once, word for word: \"{WARNING}\" {behind(a.id)}",
                      f'their yes: kit merge {a.id} --words "<their words>"{", or the words in which they asked for it, when all they wrote is `put the <role> on <model or effort>`" * (not says(b, OURS))}. All other work goes on')
    from roles import owner
    found, since = owner._said(a.words), _since(a.id, what)
    ordered = not says(b, found["text"])
    if not ordered and found["at"] < since:
        common.refuse(f"the owner wrote that at {found['at']}, before the review of {since} said what changes", f"put to them what it changes, and ask: {what}")
    meant(found, a, since, WARNING, ordered)
    print(owner._whole(found).strip())
    words = " ".join(mask.mask(a.words, line=False).split())
    if not common.OF:  # where vibecode is built that commit is public, and nobody wrote to a chat for all to read
        common.write(shared.folder(a.id) / "yes.json", {"id": a.id, **records.stamp(), "said": found["at"], "words": words, "core": what})
        words = f"their yes of {found['at'][:10]}, kept with the job"
    return changed.record(what, words, a.id)


def _names(text: str, batch: str, theirs=False) -> bool:
    """`theirs`: in the owner's own message the bare word will do. In an agent's a short one stands in many a sentence."""
    return f"`{batch}`" in text or (theirs or "-" in batch) and bool(_bare(batch).search(text))


def _bare(*ids: str) -> re.Pattern:
    """One of these ids as a word of its own: `a` is not in `a-b` nor in `a.b`."""
    return re.compile(rf"(?<![\w.-])(?:{'|'.join(map(re.escape, ids))})(?![\w-]|\.\w)", re.I)


def behind(batch: str) -> str:
    """What an agent is told that asks them, or whose question they have not answered yet."""
    return f"Ask nothing else in it. Until they answer, say in each message you write there, in plain words, what each such job changes and what their yes and their no do, and end it with this line, only each id in backticks, all such jobs in it: {WAITING}let `{batch}` in"


def waiting(text: str, batch: str) -> bool:
    """Does this message of an agent end with `WAITING` and this job, and ask nothing else? Then a "yes" to it is one to the job. The line of
    an older kit, with the names alone, counts too."""
    last = (text.strip().splitlines() or [""])[-1].strip("*_> ")
    return last.startswith(WAITING.strip()) and f"`{batch}`" in last and not re.search("[?\uff1f\u061f]", text)


def _go(text: str) -> str:
    """What they sent, as it is held against a second copy of it: spaces and one `\\` at the end are no part of it. A `?` is."""
    return " ".join(re.sub(r"\\\s*\Z", "", text).split())


def _order(text: str, batch: str, jobs: list, real_jobs: list | None = None) -> str:
    """"in": all that they wrote is `let <job> in`, or `merge <job>`; "yes": it is `yes to <job>`; of several jobs too. No other sentence is read, whatever
    stands in it: "take login off the menu" and "don't let login in" name it too, and in "yes to login, later" the last word is no job.
    `real_jobs`: the ids of all jobs, given only when a review has let this one through. Then it may also be the first line of what they wrote, with a remark
    below it. Not when that line is a quote, for our own text holds such lines, nor when a word below may put it off or is about a job."""
    if real_jobs is None:
        return _whole_order(text, batch, jobs)
    if what := _whole_order(_go(text), batch, jobs):
        return what
    from roles import owner
    first, *more = text.strip().splitlines() or [""]
    below, ids = "\n".join(more), {x.casefold() for x in real_jobs}
    plain = re.sub(r"`([^`]*)`", lambda m: m[1] if m[1].casefold() in ids else m[0], first)
    takes_back = not owner.agrees(f"yes {below}") or FIRST_SOMETHING.search(below)  # with a yes before it, only what speaks against one makes it none
    if not below.strip() or takes_back or _bare(*real_jobs).search(below) or re.search("[`\"'>]", plain):
        return ""
    return _whole_order(plain, batch, real_jobs)


def _whole_order(text: str, batch: str, jobs: list) -> str:
    yes, some = "(?:yes|ok|okay|sure)", r"(?:both )?([\w.-]+(?:(?:,? and |, )[\w.-]+)*)"
    said = re.sub(r"[`\"']|[.! ]+$", "", " ".join(text.split()))
    for what, form in (("in", rf"(?:{yes}[,.!]? )?(?:please,? )?(?:let {some} in|take {some} in|merge {some})(?:,? please)?"), ("yes", rf"{yes}(?:,| to)? {some}|{some}:? {yes}")):
        if one := re.fullmatch(form, said, re.I):
            named = {x.casefold() for x in re.split(r",? and |, ", next(filter(None, one.groups())), flags=re.I)}
            return what if batch.casefold() in named <= {x.casefold() for x in (batch, *jobs)} else ""
    return ""


def _says_yes(words: str, batch: str, jobs: list) -> bool:
    """`owner.agrees`, with the yes in words of their own: a job may be called `approved-list`, and our own last line (`behind`) holds a yes too. Sent
    back with nothing else, also as a quote, that line counts; else the yes has to stand in what they wrote around it."""
    from roles import owner
    ids = _bare(batch, *jobs)
    name, sent = f"`?{ids.pattern}`?", owner.flat(words)
    around = re.sub(rf"{OUR_LINE.pattern} (?:let )?{name}(?:(?:,? and |, ){name})*(?: in\b)?", " ", sent, flags=re.I)
    if around != sent and MARKS.fullmatch(around):
        return owner.agrees(words)
    own = ids.sub(" ", OUR_LINE.sub(" ", around))
    return owner.agrees(words) and bool(owner.YES.search(re.sub(r"\A\W+", "", own)))


def meant(found: dict, a, since: str, line: str, ordered=False) -> None:
    """Refuses words of the owner that are not about this job. No code can tell what a sentence is about, so none is read: theirs count for what they answer, the one
    message right before them (`owner.asked`). That one is from after `since`, and names the job, with this `line`, or it ends with the job that still waits
    (`waiting`) and an earlier one was such; of several jobs named there theirs may name some alone. Else all they write is an order for this job (`_order`):
    `let <job> in` after any such message, `yes to <job>` when the last one that names the job was such. `ordered`: they named by themselves all that it
    changes, and need no message.
    What they wrote later may take it back: where it names the job, or stands in that chat unread. Right behind the question it has to be a yes (`_says_yes`).
    Of a job that a review has let through three more forms count: the order above a remark (`_order`), the same words sent twice, and the bare name right behind
    the line that asks for it."""
    from roles import owner
    words, wrote = found["text"], f"the owner's words of {found['at']}"
    write = f'Write "let {a.id} in", and it goes in'
    copy = lambda text: not a.unreviewed and _go(text) == _go(words)
    later = [t for t in common.engine().owner_texts() if t["at"] >= found["at"] and (t["at"], t["text"]) != (found["at"], words) and not copy(t["text"])]
    if newer := next((t for t in later if _names(t["text"], a.id, True)), None):
        common.refuse(f"the owner wrote about `{a.id}` once more, {newer['at']}", f"quote that one; if it is no clear yes, ask them, and: {write}")
    before, after = owner.around(found)
    before = [m for m in before if not (m["who"] == "owner" and m["at"] == found["at"] and copy(m["text"]))]
    after = [m for m in after if not (m["who"] == "owner" and copy(m["text"]))]
    asked = owner.asked(found, before)
    told = lambda m: m["who"] == "agent" and m["at"] >= since and _names(m["text"], a.id) and owner.flat(line) in owner.flat(m["text"])
    folders = [x for x in shared.folder(a.id).parent.iterdir() if x.is_dir()]
    jobs = [x.name for x in folders if x.name != a.id]
    knew, order = any(map(told, before)), _order(words, a.id, jobs, None if a.unreviewed else [a.id, *(x.name for x in folders if (x / "batch.json").is_file())])
    last = next((m for m in reversed(before) if m["who"] == "agent" and _names(m["text"], a.id)), asked)
    if not (ordered or told(asked) or knew and (waiting(asked["text"], a.id) or order == "in" or order == "yes" and (told(last) or waiting(last["text"], a.id)))):
        common.refuse(f"nothing says that {wrote} are about `{a.id}`: the message right before them does not name it, with the line that belongs to it",
                      f"tell them that this did not let `{a.id}` in. Put every job that waits for their yes into one message, each by its name (`{a.id}`)"
                      + f' with what it changes, and this once, word for word: "{line}"' * (not knew) + f'. And tell them: {write}. {behind(a.id)}')
    if not ordered and not _names(words, a.id, True) and (named := [x for x in jobs if _names(words, x, True) and _names(asked["text"], x)]):
        common.refuse(f"{wrote} are about others of the jobs you asked for: they name {', '.join(f'`{x}`' for x in named)} and not `{a.id}`", f"ask them about `{a.id}` by itself")
    bare = not a.unreviewed and waiting(asked["text"], a.id) and _go(words).casefold() in (a.id.casefold(), f"`{a.id}`".casefold()) \
        and not owner.NO.fullmatch(a.id)  # of a job `cancel` nobody can tell whether they name it or say no
    if not (ordered or order or bare or _says_yes(words, a.id, jobs)):
        common.refuse(f"{wrote} are no clear yes to that message", f"tell them that this did not let `{a.id}` in, and: {write}")
    settled(after, a.since, "this job")


def settled(after: list[dict], since: str | None, what: str) -> None:
    """Refuses a yes behind which they wrote more, until somebody has read that and quotes the newest (`since`)."""
    from engine import said as quotes
    from roles import owner
    after = [m for m in after if m["who"] == "owner" or m.get("unsure")]
    if after and not quotes.find(since or "", after[-1:], now=datetime.fromisoformat(after[-1]["at"])):  # in a day a short one still counts: it is the newest
        print("".join(map(owner._whole, after)), file=sys.stderr)
        common.refuse(f"the owner wrote {len(after)} more message{'s' * (len(after) > 1)} after that, and one may take it back",
                      f'read them, they stand above. Does none of them say no to {what}, put it off or ask for something first: the same line and --since "<their newest message, word for word>". Else do that, and ask them again')


def _since(batch: str, what: str) -> str:
    """When it first stood in a review as it is now: a round more that changes nothing of it needs no second yes. The newest one counts in
    any case: else words from before each review would do."""
    at = ""
    for x in reversed(records.verdicts(batch)):
        if at and (not x.get("base") or x.get("core") is None or _says(x["base"], x["head"], x) != what):
            break
        at = records.here(x)
    return at or records.here(shared.need(batch)["ready"])  # a job that nobody reviews: since it was handed in
