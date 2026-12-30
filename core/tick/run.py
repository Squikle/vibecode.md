"""One tick: each live rule looks at the records and names what is due; every act is done once, by its key.

A rule is a file `rules/<rule>.py` with `RULE` and `look(batches, engine, now) -> [{"key", "what", "act"}]`; `batches` is
`facts.Batches`. A key is `<rule>:<batch>:<mark>`, with a fourth word when a rule has more to say at one mark. An act:
("kit", *args) a command; ("send", session, text); ("tell", text) to the coordinator; ("stop", state, why, text) stops
the key's batch and tells, or with None for the text only stops; None: a line for the owner's page, gone when the rule stops naming it;
("report", text, *args) a command whose lines go to the coordinator behind the text, none: nothing. An item may have
`with`: the keys that its act settles too, also anew, once it is done; until then `riding` names them, and the rule leaves them out; `first`: what is written down
before the act; it gets a stack for the locks it holds until the act is over, and says False when it came too late: then nothing is done.
"""
import contextlib
import hashlib
import importlib
import io
import os
import re
import time
from pathlib import Path

import common
from branch import backup, state
from find.mask import mask
from follow import push as follow
from tick import facts, limit
from view import ask, words

ORDER = ("breaker", "route", "merge", "ship", "regate", "close", "moved", "open", "start", "ask", "idle", "silent", "habits", "watch")
PASSES = 5
ROUNDS = 2
TRIES = 2
ACT_S = 300
APART_S = 3 * ACT_S  # a report that began so long ago and has no end broke off: it may have waited for another one
KEEP_S = {"silent": 7 * 86400, "error": 60 * 60, "close:-": 2 * 86400, "ask": 8 * 86400, "moved": 7 * 86400, "habits": 2 * 86400}  # an error not seen for an hour is a new one
LOG_BYTES = 1_000_000
LINES, WIDE = 12, 400  # of a report to the coordinator
INSIDE = ("status", "view")  # every tick runs both: no new process, which costs more than their work
WAKES = ("spawn", "start", "drop")  # commands that need the coding tool
AGAIN = "error:-:again:"  # the message that says all errors again
HISTORY = ("red", "changes", "owner")  # a stop for what has happened: after a resume the same gate, review or press stops no more


def riding(acts, rule):
    """The keys that stand in a message of this rule which is still on its way. One that was given up holds nothing back."""
    return {other for key, act in acts.items() if key.startswith(f"{rule}:") and not act["done"] and act["tries"] < TRIES for other in act.get("with", ())}


def once():
    again = _kit("again")
    common.write(again, "")  # before the try: written after a failed one, it could land behind the last look below
    code = 0
    for _ in range(ROUNDS):
        try:
            with common.lock("tick", wait=0):
                code = _tick(again)
        except common.Held:
            print("TICK busy: the running one looks once more")
            return 0
        if not again.exists():
            break
    else:  # asked once more while the last round ended: a fresh tick goes on, else it waits for the timer
        _again()
    return code


def _tick(again):
    with contextlib.suppress(Exception):  # from what day on the owner's words count; `kit words` says what is wrong with that file
        words.begin()
    last = _record()["last_ok"]
    tick = Tick(gap=not last or time.time() - facts.seconds(last) > facts.GAP_S)
    code, line = inside("status")
    if code:
        what, _, place = line.partition(": ") if line.startswith("KIT ") else (f"exit {code}", "", "")
        tick.error(f"status {what} {place}", line)
        tick.away = line if "guard not loaded" in line else None
    try:
        if why := limited():
            tick.errors["untold:limit"] = why
    except Exception as e:  # the number comes from another program: whatever is wrong with it, all other rules go on
        tick.error(f"limit {type(e).__name__}", f"the usage limit cannot be read: {_words(e)}")
    ok, b = True, None
    for _ in range(PASSES):
        if again.exists():  # something changed: what was seen so far is old
            again.unlink(missing_ok=True)
            b = None
        try:
            b, did = tick.one_pass(b)
        except Exception as e:  # a record or git cannot be read
            ok, b, did = False, None, False
            tick.error(f"look {type(e).__name__}", _words(e))
        if not did and not again.exists():
            break
    try:
        if Path.cwd() == common.home():  # a timer of v3.0.0 starts the tick here
            common.engine().timer(there=True)
        ask.settings()
    except Exception as e:
        tick.error(f"settings {type(e).__name__}", f"the settings around the project were not looked at: {_words(e)}")
    for place, why in follow.due():
        tick.error(f"follow {place}", why)
    if why := backup.due():
        tick.error("backup", why)
    tick.tell_errors()
    change(lambda r: r.update(last_error="; ".join(tick.errors.values()) or None, **({"last_ok": facts.iso()} if ok else {})))
    code, line = inside("view")
    if code:
        tick.error(f"view exit {code}", f"kit view: {line}")
        tick.tell_errors()
        change(lambda r: r.update(last_error="; ".join(tick.errors.values())))
    print("\n".join(tick.lines) or "TICK nothing")
    return 0 if ok else 2


class Tick:
    def __init__(self, gap=False):
        self.gap, self.away = gap, None
        self.tried, self.lines, self.errors = set(), [], {}

    def look(self):
        b = facts.look(_record(), time.time(), self.gap)
        for what, why in b.trouble.items():
            self.error(what, why)
        if why := b.trouble.get("roles", "").partition(": ")[2][-400:]:  # `kit status` reads the table too, and says the same
            self.errors = {key: text for key, text in self.errors.items() if key == "error:-:roles" or why not in text}
        b.away = b.away or self.away
        return b

    def full_look(self):
        b = facts.fill(self.look())
        change(lambda r: tidy(r, b))
        record = _record()
        b.acts, b.stopped = record["acts"], record["stopped"]
        return b

    def one_pass(self, b=None):
        """Every live rule once: (the last look, whether anything was done). After a rule that did something the next
        one looks at fresh records, and so does the next pass."""
        b, did = self.full_look() if b is None else b, False
        for rule in names():
            if mode(rule) != "live":
                continue
            try:
                items = importlib.import_module(f"tick.rules.{rule}").look(b, b.engine, b.now)
                acted = [self.act(b, item) for item in items]
            except Exception as e:
                self.error(f"rule {rule} {type(e).__name__}", f"rule {rule}: {_words(e)}")
                continue
            if not b.away:
                due = {item["key"] for item in items}
                gone = [k for k, act in b.acts.items() if k.startswith(f"{rule}:") and k not in due
                        and (act["not_now"] or k.endswith(":page"))]
                if gone:  # a line of the page that no longer holds, a wait for an act that is no longer due
                    change(lambda r: [r["acts"].pop(k, None) for k in gone])
            if any(acted):
                did, b = True, self.full_look()
        return b, did

    def act(self, b, item):
        """True when it was done. Saved before and after, so a killed tick does it later; failed twice: the breaker."""
        with contextlib.ExitStack() as held:
            return self._act(b, item, held)

    def _act(self, b, item, held):
        key, act = item["key"], item["act"]
        old, kind = b.acts.get(key), act[0] if act else "page"
        if kind == "page" and old and old["what"] != item["what"]:
            change(lambda r: r["acts"][key].update(what=item["what"]))
        if key in self.tried or old and old["done"]:
            return False
        if old and old["tries"] >= TRIES:
            if name_of(key) == "-" and kind in ("kit", "send", "report"):  # no batch to stop: the page says it
                self.errors[f"untold:{key}"] = f"{item['what']} failed twice: {old['what']}"
            if kind in ("tell", "stop") and not key.startswith("error:"):  # no breaker for these: the page says it
                self.errors[f"untold:{key}"] = f"the coordinator's session took no message, so read it here: {old['what']}"
            return False
        waits = b.away and (kind in ("send", "tell", "report") or kind == "kit" and act[1] in WAKES)
        mute = kind == "stop" and act[3] is None
        nobody = kind in ("tell", "stop") and not mute and key.startswith(("breaker:", "planning:")) and not b.away and facts.coordinator(b) is None
        if waits or nobody and kind == "tell":  # the page has it; the rule names it at each tick until a coordinator is there
            return False
        self.tried.add(key)
        if "first" in item and not item["first"](held):
            return False
        name, mark = key.split(":")[1:3]
        state = next((x["state"] for x in b if x["id"] == name), None)

        def begin(r):
            saved = r["acts"].setdefault(key, {"at": facts.iso(), "done": False, "tries": 0, "not_now": None,
                                               **({"with": list(item["with"])} if item.get("with") else {})})
            saved.update(what=act[3] if kind == "stop" and not mute else item["what"], state=state, done=mute)
            if not mute and kind in ("send", "tell", "stop"):  # a tick killed after the sending sends the same words, so they come once
                saved.setdefault("text", act[-1])
            if kind == "stop":
                saved["why"] = act[2]
                r["stopped"][name] = {"mark": mark, "state": act[1], "why": act[2], "at": facts.iso()}
            return dict(saved)
        saved = change(begin)
        if kind == "stop" and (b.away or nobody or mute):
            return nobody or mute  # the batch has changed all the same
        try:
            code, line = self.do(b, act, f"{key}@{saved['at']}", saved.get("text"))
        except Exception as e:
            code, line = 1, _words(e)

        def end(r):
            now = r["acts"].get(key)
            if now is None:  # a resume took it away meanwhile
                return
            if code == 3:
                now.update(not_now=now["not_now"] or facts.iso(), what=line)
            elif code:
                now.update(tries=now["tries"] + 1, what=now["what"] if kind in ("tell", "stop") else line)
            else:
                now.update(at=facts.iso(), done=True, tries=now["tries"] + 1, not_now=None)
                now.pop("text", None)
                for other in now.pop("with", ()):  # they stand in the same message: told only now that it is out
                    r["acts"][other] = {"at": facts.iso(), "done": True, "tries": 0, "not_now": None, "what": f"with {key}"}
        change(end)
        word = {0: "", 3: "not now: "}.get(code, "failed: ")
        self.lines.append(f"{key} {word}{line if code else item['what']}")
        _log(self.lines[-1])
        if code == 0 and key.startswith("route:"):          # it has new work, so it waits for no answer any more
            ask.went_on(act[1])
        return code == 0 and kind != "page"

    def do(self, b, act, stamp, text):
        """(exit code, a line). The engine sends one stamp once: a key that comes back after a stop has another time."""
        if act is None:
            return 0, ""
        if act[0] == "kit":
            code, line = kit([*act[1:], *(["--key", stamp] if act[1] == "spawn" else [])])
            return 3 if line.startswith("QUEUED ") else code, line  # another batch took the slot since the look
        if act[0] == "report":
            if not (done := _apart(act[2:])):
                return 3, "it is being counted"
            code, said = done
            if code or not any(x.startswith("- ") for x in said):  # else it has only counted
                _result(act[2:]).unlink(missing_ok=True)
                return code, (said or [f"exit {code}"])[-1]
            text = "\n".join([act[1], *(x if len(x) <= WIDE else x[:WIDE - 3] + "..." for x in said[:LINES])])
        sid = act[1] if act[0] == "send" else facts.coordinator(b)
        if sid is None:  # no coordinator is open: the page says it
            return 0, ""
        with contextlib.redirect_stderr(io.StringIO()) as said:  # nobody reads what a tick prints there
            there = b.engine.send(sid, text, stamp, later=not _main_broke(stamp) and b.engine.holds(sid), by=stamp.split(":")[0])
        if why := said.getvalue().strip():
            self.error("later", why)
        if not there:
            return 1, f"session {sid} is gone"
        if act[0] == "report":  # only now: the command says a finding once
            _result(act[2:]).unlink(missing_ok=True)
        return 0, ""

    def tell_errors(self):
        """Each kind and place at once, whatever its words, and all that still stand every `REPEAT_S` in one message, until each is over or marked.
        Not by the rule `watch`: that may be the one that broke. Only while the rule that speaks to the coordinator is live."""
        if mode("breaker") != "live" or not self.errors:
            return
        b = self.look()
        if b.away == b.trouble.get("roles"):  # the coordinator's session is there and needs no table
            b.away = self.away
        due = {key: text for key, text in self.errors.items() if key.startswith("error:")}
        told, quiet = {key: act for key in due if (act := b.acts.get(key)) and (act["done"] or act["tries"] >= TRIES)}, _quiet(b.now)
        for key, text in due.items():
            self.act(b, {"key": key, "what": text, "act": ("tell", f"The kit has a problem: [{sign(key)}] {text}\n{facts.QUIET}")})
        still = [key for key, act in told.items() if not quiet(key, act)]
        late, heard = any(b.now - facts.seconds(told[key].get("told") or facts.iso()) >= facts.REPEAT_S for key in still), ()
        if late:
            lines = "\n".join(f"- [{sign(key)}] {' '.join(due[key].split())}" for key in still)
            if self.act(b, {"key": f"{AGAIN}{int(b.now // facts.REPEAT_S)}", "what": f"{len(still)} told again", "act": ("tell", f"The kit still has a problem:\n{lines}\n{facts.QUIET}")}):
                heard = still

        def seen(r):
            now = facts.iso()
            for act, key in [(r["acts"][key], key) for key in due if key in r["acts"]]:
                act.update(at=now, began=act.get("began") or now, told=now if key in heard else act.get("told") or now)  # `at`: when it was seen last
        change(seen)

    def error(self, where, text):
        """`where`: the place and the kind, with nothing in it that changes from tick to tick."""
        self.errors.setdefault(f"error:-:{where.strip()}", mask(text, line=False))


def sign(key):
    """The key of an error as somebody can type it, for `kit watch quiet`."""
    where = key.split(":", 2)[2]
    return f"kit-{re.sub(r'[^a-z0-9]+', '-', where.lower())[:24].strip('-')}-{hashlib.sha256(where.encode()).hexdigest()[:4]}"


def problems():
    """The errors that stand, by those keys."""
    return {sign(key) for key in _record()["acts"] if key.startswith("error:") and not key.startswith(AGAIN)}


def _quiet(now):
    """Is an error marked as seen to? A mark is for the one that stood then: it holds until its date, and not for one that came back after an hour."""
    try:
        from watch import noted  # not on top: the tick goes on without it
        said = noted.read()
    except Exception:
        return lambda key, act: False
    return lambda key, act: bool((one := noted.hushed(said, sign(key), now)) and noted.stamp(facts.seconds(act.get("began") or act["at"])) <= str(one.get("at") or "9"))


def tidy(record, b):
    """Ends what no longer holds: a stop whose batch moved on, the keys of a closed batch, a row of red gates."""
    acts, stopped = record["acts"], record["stopped"]
    by_id = {x["id"]: x for x in b}
    for name in [n for n in stopped if n != "main"]:
        if name not in by_id or by_id[name]["state"] != "stopped":
            forget(record, name, stopped.pop(name)["mark"])
    for key in list(acts):
        rule, name, *rest = key.split(":")
        x = by_id.get(name)
        if x and (x["state"] == "closed"
                  or rule == "route" and rest[1] == "red" and (x["result"] or {}).get("verdict") in facts.PASS):
            del acts[key]
        elif x and rule == "breaker" and rest[-1] == "record" and x["below"] != "stopped":  # the file is good again
            del acts[key]
        elif x and rule == "breaker" and rest[-1] == "owner" and _goes_on(b, x, acts[key]):
            if not acts.pop(key).get("resumed"):
                stopped.pop(name, None)
        elif rule == "error" and b.gap:  # no tick saw it while the machine slept: the next one judges it
            continue
        elif (keep := KEEP_S.get(rule) or KEEP_S.get(f"{rule}:{name}")) and b.now - facts.seconds(acts[key]["at"]) > keep:
            del acts[key]
        elif name == "main" and not b.main["stop"] and rule in ("ship", "regate") \
                and (rest[0] not in (b.main_head, b.main["head"], b.main["covered"], b.main["red"])
                     or rule == "regate" and not b.main["lost"] and not b.main["running"]):  # it has its result
            del acts[key]
    waits = facts.held(b)
    for key in [k for k in acts if k.startswith("breaker:") and ":not-now" in k and k not in waits]:
        del acts[key]
    trouble = {f"breaker:main:{mark}:{kind}": (kind, mark, why) for kind, mark, why, _ in facts.main_trouble(b)}
    for key in [k for k in acts if k.startswith("breaker:main:") and k not in trouble and k not in waits]:
        if not b.main["stop"]:  # else nobody knows whether it still holds
            forget(record, "main", key.split(":")[2])
    told = [k for k in trouble if k in acts and not acts[k].get("resumed")]
    if told:
        kind, mark, why = trouble[told[0]]
        stopped["main"] = {"mark": mark, "state": kind.split(":")[0], "why": why, "at": acts[told[0]]["at"]}
    else:
        stopped.pop("main", None)


def _goes_on(b, x, act):
    """The owner's stop is over: they wrote in that session, or it ran again after a resume. One that is not listed, as
    after a day, is still stopped."""
    session = facts.owing(b, x)
    return bool(session) and (not session["stopped"] or act.get("resumed") and facts.owner_stopped(b, x))


def forget(record, name, mark, keep=()):
    """The keys of a batch at a mark, so that the same state coming back is told again. A start that failed is tried
    afresh."""
    for key in [k for k in record["acts"] if k.split(":")[1:3] == [name, mark]]:
        if key.startswith("breaker:") and key.split(":")[3] in keep:
            record["acts"][key].update(at=facts.iso(), done=True, resumed=True)
        else:
            del record["acts"][key]
    if (start := record["acts"].get(f"open:{name}:-")) and not start["done"]:
        start["tries"] = 0


def resume(name):
    def end(record):
        stop = record["stopped"].pop(name, None)
        if stop:
            forget(record, name, stop["mark"], HISTORY)
            if name != "main":  # the owner may have pressed stop while it stood already: that is settled with it
                record["acts"].setdefault(f"breaker:{name}:{stop['mark']}:owner", {"tries": 0, "not_now": None, "what": "resumed"}).update(
                    at=facts.iso(), done=True, resumed=True)
        return stop
    if not change(end):
        common.refuse(f"{name} is not stopped", f"kit batch {name}")
    for role in {role for role, _ in state.OWES.values()} if name != "main" else ():     # what it asked before the stop holds it back no more
        ask.went_on(common.engine().session_id(role, name))
    print(f"RESUMED {name}")
    _again()
    return 0


def set_mode(rule, value):
    if value not in ("off", "live") or rule not in ("all", *names()):
        common.refuse(f"no rule or mode {rule} {value}", f"kit tick mode <all|{'|'.join(names())}> off|live", 2)

    def put(record):
        record["mode"] = {"all": value} if rule == "all" else {**record["mode"], rule: value}
        if value == "off":  # nobody would take its lines off the page
            for key in [k for k in record["acts"] if k.endswith(":page") and rule in ("all", k.split(":")[0])]:
                del record["acts"][key]
    change(put)
    print(f"MODE {rule} {value}")
    _again()
    return 0


def mode(rule):
    modes = _record()["mode"]
    return modes.get(rule, modes.get("all", "off"))


def names():
    """The files of `rules/`; one the order does not name comes last."""
    found = sorted(p.stem for p in (Path(__file__).parent / "rules").glob("*.py"))
    return sorted(found, key=lambda n: ORDER.index(n) if n in ORDER else len(ORDER))


def kit(args):
    """(exit code, its refusal or last line) of a `kit` command. `KIT_TICK`: it starts no tick of its own."""
    code, lines = _ran(args)
    said = [x for x in lines if x.startswith(("gate:", "NOT NOW", "KIT ", "QUEUED ")) and not x.startswith(("KIT clock", "KIT the "))]  # those fail nothing
    return code, mask((said or lines or [f"exit {code}"])[-1], line=False)  # it may be what git or a hook of the project said


def _ran(args):
    """(exit code, its lines)."""
    if args[0] in INSIDE:
        code, text = _inside(args)
    else:
        done = common.run([*common.kit_cmd(), *args], ACT_S, cwd=common.home(), env={**os.environ, "KIT_TICK": "1"})
        code, text = done.returncode, f"{done.stdout}\n{done.stderr}"
    return code, [x.strip() for x in text.splitlines() if x.strip()]


def _apart(args):
    """(exit code, lines) of a command that takes long, or None: it is at work. It runs beside the ticks, for half a minute in
    here would hold up every other act, and the tick after its end finds what it said."""
    path = _result(args)
    if found := common.read(path):
        if "code" in found:
            return found["code"], found["lines"]
        if 0 <= time.time() - facts.seconds(found["began"]) < APART_S:
            return None
        path.unlink(missing_ok=True)
        return 1, ["it broke off"]
    common.write(path, {"began": facts.iso()})
    common.detach([*common.kit_cmd(), "tick", "apart", *args], cwd=common.home())
    return None


def apart(*args):
    """`kit tick apart <command>`, for `_apart` alone. One at a time: each reads a week of chats."""
    with common.lock("apart", ACT_S):
        code, lines = _ran(args)
    common.write(_result(args), {"began": facts.iso(), "code": code, "lines": lines})
    _again()
    return 0


def _result(args):
    return _kit(f"apart-{hashlib.sha256(' '.join(args).encode()).hexdigest()[:8]}.json")


def limited():
    """What the page says of the usage limit, or None. That there is no number it says for a day, and again only when there
    was one in between."""
    now, key = time.time(), "limit:-:unknown"
    asked, why, known = limit.ask(now), limit.stops(now), limit.known(now)
    if known or asked:  # a first answer takes a moment
        if known and key in _record()["acts"]:
            change(lambda r: r["acts"].pop(key, None))
        return why if known else None
    since = change(lambda r: r["acts"].setdefault(key, {"at": facts.iso(), "done": True, "tries": 0, "not_now": None, "what": limit.UNKNOWN}))
    return limit.UNKNOWN if now - facts.seconds(since["at"]) < limit.ONCE_S else None


def inside(word):
    """`kit status` or `kit view`. Its "not now" is no trouble, unless it says so for a quarter of an hour."""
    (code, line), key, now = kit([word]), f"wait:-:{word}", facts.iso()
    if code != 3:
        if key in _record()["acts"]:
            change(lambda r: r["acts"].pop(key, None))
        return code, line
    since = change(lambda r: r["acts"].setdefault(key, {"at": now, "done": False, "tries": 0, "not_now": now, "what": line}))
    return code if time.time() - facts.seconds(since["not_now"]) >= facts.HELD_S else 0, line


def _inside(args):
    """The same in this process. Whatever goes wrong in there is its answer, never the end of the tick."""
    here, out = os.getcwd(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = importlib.import_module("kit").main(list(args)) or 0
    except (Exception, SystemExit) as e:
        code = 2
        out.write(f"\n{_words(e)}")
    finally:
        os.chdir(here)
    return code, out.getvalue()


def change(fn):
    """Reads state.json, changes it and writes it back under a lock of its own, so `mode` and `resume` wait for no act."""
    with common.lock("state"):
        record = _record()
        out = fn(record)
        common.write(_kit("state.json"), record)
    return out


def _record():
    return {"last_ok": None, "last_error": None, "mode": {}, "acts": {}, "stopped": {},
            **(common.read(_kit("state.json")) or {})}


def _kit(name):
    return common.work() / "kit" / name


def _again():
    if not os.environ.get("KIT_TICK"):
        common.detach([*common.kit_cmd(), "tick", "once"], cwd=common.home())


def _main_broke(key):
    """The one news of ours that goes into the middle of a turn. By the key that the rule `breaker` gives it (`facts.main_trouble`): no words of an agent stand in there."""
    return bool(re.match(r"breaker:main:\w+:red:", key))


def name_of(key):
    return key.split(":")[1]


def _words(e):
    return str(e) if isinstance(e, common.Refused) else f"{type(e).__name__}: {e}"


def _log(line):
    path = _kit("tick.log")
    if path.is_file() and path.stat().st_size > LOG_BYTES:
        common.write(path, path.read_text(encoding="utf-8")[-LOG_BYTES // 2:].split("\n", 1)[-1])
    with open(path, "a", encoding="utf-8", newline="") as log:
        log.write(f"{facts.iso()} {line}\n")
