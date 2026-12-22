"""One tick: each live rule looks at the records and names what is due; every act is done once, by its key.

A rule is a file `rules/<rule>.py` with `RULE` and `look(batches, engine, now) -> [{"key", "what", "act"}]`; `batches` is
`facts.Batches`. A key is `<rule>:<batch>:<mark>`, with a fourth word when a rule has more to say at one mark. An act:
("kit", *args) a command; ("send", session, text); ("tell", text) to the coordinator; ("stop", state, why, text) stops
the key's batch and tells; None: a line for the owner's page, gone when the rule stops naming it. An item may have
`with`: the keys that its act settles too.
"""
import contextlib
import importlib
import io
import os
import time
from pathlib import Path

import common
from tick import facts

ORDER = ("breaker", "route", "ask", "merge", "ship", "regate", "close", "open", "start", "idle", "silent")
PASSES = 5
ROUNDS = 2
TRIES = 2
ACT_S = 300
GAP_S = 15 * 60
KEEP_S = {"silent": 7 * 86400, "error": 60 * 60, "close:-": 2 * 86400}  # an error not seen for an hour is a new one
LOG_BYTES = 1_000_000
INSIDE = ("status", "view")  # every tick runs both: no new process, which costs more than their work
WAKES = ("spawn", "start", "drop")  # commands that need the coding tool
HISTORY = ("red", "changes")  # a stop for what has happened: after a resume it does not stop again at that mark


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
    return code


def _tick(again):
    last = _record()["last_ok"]
    tick = Tick(gap=not last or time.time() - facts.seconds(last) > GAP_S)
    code, line = inside("status")
    if code:
        what, _, place = line.partition(": ") if line.startswith("KIT ") else (f"exit {code}", "", "")
        tick.error(f"status {what} {place}", line)
        tick.away = line if "guard not loaded" in line else None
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
        key, act = item["key"], item["act"]
        old, kind = b.acts.get(key), act[0] if act else "page"
        if kind == "page" and old and old["what"] != item["what"]:
            change(lambda r: r["acts"][key].update(what=item["what"]))
        if key in self.tried or old and old["done"]:
            return False
        if old and old["tries"] >= TRIES:
            if kind in ("tell", "stop") and not key.startswith("error:"):  # no breaker for these: the page says it
                self.errors[f"untold:{key}"] = f"the coordinator's session took no message, so read it here: {old['what']}"
            return False
        waits = b.away and (kind in ("send", "tell") or kind == "kit" and act[1] in WAKES)
        if waits:
            return False
        self.tried.add(key)
        name, mark = key.split(":")[1:3]
        state = next((x["state"] for x in b if x["id"] == name), None)

        def begin(r):
            for other in () if key in r["acts"] else item.get("with", ()):
                r["acts"][other] = {"at": facts.iso(), "done": True, "tries": 0, "not_now": None, "what": f"with {key}"}
            saved = r["acts"].setdefault(key, {"at": facts.iso(), "done": False, "tries": 0, "not_now": None})
            saved.update(what=act[3] if kind == "stop" else item["what"], state=state)
            if kind in ("send", "tell", "stop"):  # a tick killed after the sending sends the same words, so they come once
                saved.setdefault("text", act[-1])
            if kind == "stop":
                saved["why"] = act[2]
                r["stopped"][name] = {"mark": mark, "state": act[1], "why": act[2], "at": facts.iso()}
            return dict(saved)
        saved = change(begin)
        if kind == "stop" and b.away:
            return False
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
        change(end)
        word = {0: "", 3: "not now: "}.get(code, "failed: ")
        self.lines.append(f"{key} {word}{line if code else item['what']}")
        _log(self.lines[-1])
        return code == 0 and kind != "page"

    def do(self, b, act, stamp, text):
        """(exit code, a line). The engine sends one stamp once: a key that comes back after a stop has another time."""
        if act is None:
            return 0, ""
        if act[0] == "kit":
            code, line = kit([*act[1:], *(["--key", stamp] if act[1] == "spawn" else [])])
            return 3 if line.startswith("QUEUED ") else code, line  # another batch took the slot since the look
        sid = act[1] if act[0] == "send" else facts.coordinator(b)
        if sid is None:  # no coordinator is open: the page says it
            return 0, ""
        return (0, "") if b.engine.send(sid, text, stamp) else (1, f"session {sid} is gone")

    def tell_errors(self):
        """Each kind and place once, whatever its words, and again when it comes back after an hour. Only while the rule
        that speaks to the coordinator is live."""
        if mode("breaker") != "live" or not self.errors:
            return
        b = self.look()
        if b.away == b.trouble.get("roles"):  # the coordinator's session is there and needs no table
            b.away = self.away
        due = {key: text for key, text in self.errors.items() if key.startswith("error:")}
        for key, text in due.items():
            self.act(b, {"key": key, "what": text, "act": ("tell", f"The kit has a problem: {text}")})
        change(lambda r: [r["acts"][key].update(at=facts.iso()) for key in due if key in r["acts"]])  # seen just now

    def error(self, where, text):
        """`where`: the place and the kind, with nothing in it that changes from tick to tick."""
        self.errors.setdefault(f"error:-:{where.strip()}", text)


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
                  or rule == "route" and rest[-1] == "red" and (x["result"] or {}).get("verdict") in facts.PASS):
            del acts[key]
        elif x and rule == "breaker" and rest[-1] == "record" and x["below"] != "stopped":  # the file is good again
            del acts[key]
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
        stopped["main"] = {"mark": mark, "state": kind, "why": why, "at": acts[told[0]]["at"]}
    else:
        stopped.pop("main", None)


def forget(record, name, mark, keep=()):
    """The keys of a batch at a mark, so that the same state coming back is told again. A start that failed is tried
    afresh."""
    for key in [k for k in record["acts"] if k.split(":")[1:3] == [name, mark]]:
        if key.startswith("breaker:") and key.split(":")[3] in keep:
            record["acts"][key].update(done=True, resumed=True)
        else:
            del record["acts"][key]
    if (start := record["acts"].get(f"open:{name}:-")) and not start["done"]:
        start["tries"] = 0


def resume(name):
    def end(record):
        stop = record["stopped"].pop(name, None)
        if stop:
            forget(record, name, stop["mark"], HISTORY)
        return stop
    if not change(end):
        common.refuse(f"{name} is not stopped", f"kit batch {name}")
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
    if args[0] in INSIDE:
        code, text = _inside(args)
    else:
        done = common.run([*common.kit_cmd(), *args], ACT_S, cwd=common.main_checkout(), env={**os.environ, "KIT_TICK": "1"})
        code, text = done.returncode, f"{done.stdout}\n{done.stderr}"
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    said = [x for x in lines if x.startswith(("gate:", "NOT NOW", "KIT ", "QUEUED "))]
    return code, (said or lines or [f"exit {code}"])[-1]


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
        common.detach([*common.kit_cmd(), "tick", "once"], cwd=common.main_checkout())


def _words(e):
    return str(e) if isinstance(e, common.Refused) else f"{type(e).__name__}: {e}"


def _log(line):
    path = _kit("tick.log")
    if path.is_file() and path.stat().st_size > LOG_BYTES:
        common.write(path, path.read_text(encoding="utf-8")[-LOG_BYTES // 2:].split("\n", 1)[-1])
    with open(path, "a", encoding="utf-8", newline="") as log:
        log.write(f"{facts.iso()} {line}\n")
