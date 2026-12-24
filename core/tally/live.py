"""Who is at work now. Made to be asked every few seconds: it reads only what a chat added since the last time."""
import json
import sqlite3
import threading
import time

import common
from tally.prices import Prices
from tally.read import Sum, database, money, requests

SILENT_S = 120  # a chat with no sign of life for so long may have been cut off by a restart: the coding tool is asked
ASK_S = 60  # and then at most so often

_kept, _place, _late = {}, {}, {}


def live(wait=0):
    """[{"role", "topic", "since", "context", "limit", "usd", "cached"}] of each chat of this project with a turn that runs, the
    longest first. `usd`, `cached`: of the whole chat, `cached` in tokens read from the cache. None: not known. Also `id`; `money`, the
    words for the $, with what is missing; `least`, the $ that are known, and `unpriced`, the models without a price; `trust`, those whose price
    is taken on trust; `seen`, its last
    sign of life; `sure`: false when it is silent and the coding tool has not said since whether it runs; `asked`, when that last
    answered. The coding tool is asked in the background: `wait`, how many seconds an answer may take."""
    engine, prices, out = common.engine(), Prices(ask=wait > 0), []
    limit = common.owner("context") or common.CONTEXT
    if not hasattr(engine, "database"):  # another coding tool: that is not "nobody"
        return None
    with database() as db:
        rows = db.execute("select id, parent_id, directory, title, agent, metadata, time_busy from session_v2 where time_busy > "
                          "coalesce(time_idle, 0) order by time_busy").fetchall()
        for r in rows:
            if not _ours(db, r["directory"], r["parent_id"]):
                continue
            seen, sure, asked = engine._last(db, r["id"]) or r["time_busy"], True, None
            if time.time() - seen / 1000 >= SILENT_S:
                busy, asked = _later("busy", lambda: {s["id"] for s in engine.sessions(0) if s["busy"]}, wait)
                sure = busy is not None and asked * 1000 > seen and time.time() - asked < 5 * ASK_S
                if sure and r["id"] not in busy:
                    continue
            spent, last, trust = _spent(db, r["id"], prices)
            none = not spent.steps + spent.shrinks  # its first request still runs
            kit = json.loads(r["metadata"] or "{}").get("kit") or {}
            out.append({"role": kit.get("role") or r["agent"], "topic": kit.get("batch") or r["title"], "since": engine._iso(r["time_busy"]),
                        "context": last, "limit": limit, "usd": None if spent.missing or none else round(spent.usd, 4),
                        "cached": None if none else spent["read"],
                        "id": r["id"], "money": "unknown" if none else money(spent), "least": round(spent.usd, 4), "unpriced": sorted(spent.unpriced), "trust": sorted(trust),
                        "seen": engine._iso(seen), "sure": sure, "asked": asked and engine._iso(asked * 1000)})
    if prices.old:
        _later("names", prices.look, 0)
    for gone in _kept.keys() - {x["id"] for x in out}:
        del _kept[gone]
    return out


def _later(name, ask, wait):
    """(the last answer, when it was asked for), or (None, None). Asked again in the background, at most every `ASK_S`."""
    said = _late.setdefault(name, {"at": None, "answer": (None, None), "runs": None})
    if not (said["runs"] and said["runs"].is_alive()) and (said["at"] is None or time.monotonic() - said["at"] > ASK_S):
        def run(at=time.time()):
            try:
                said["answer"] = ask(), at
            except (common.Refused, OSError, sqlite3.Error):
                pass  # no answer: the one before stands, with its age
        said["at"], said["runs"] = time.monotonic(), threading.Thread(target=run, daemon=True)
        said["runs"].start()
    said["runs"].join(wait)
    return said["answer"]


def _spent(db, sid, prices):
    """(Sum, tokens the last step read, prices on trust) of the whole chat. A request that still runs has no tokens
    yet: it is read again."""
    spent, last, trust, after, asked = _kept.get(sid) or (Sum(), None, set(), -1, None)
    if spent.unpriced and asked != prices.known["asked"]:  # a name may have its price now
        spent, last, trust, after = Sum(), None, set(), -1
    prices.trust.clear()
    rows = list(requests(db, sid=sid, after=after))
    for i, r in enumerate(rows):
        if r.tokens is None and i == len(rows) - 1:
            break
        spent.add(r, prices)
        after = r.seq
        if r.tokens:  # after a compaction the chat is small again, how small shows its next step
            last = r.tokens[0] + r.tokens[2] + r.tokens[3] if r.step else None
    trust = trust.union(*prices.trust.values())
    _kept[sid] = spent, last, trust, after, prices.known["asked"]
    return spent, last, trust


def _ours(db, folder, parent, depth=0):
    """As `engine.chats` has it, for one chat: a child in no repository belongs to its parent."""
    main = common.engine()._ours() if hasattr(common.engine(), "_ours") else common.home()
    at = common.home(), folder
    if at not in _place:
        _place[at] = common.engine()._place(folder, main)
    if _place[at] != "none" or not parent or depth > 50:
        return _place[at] == "own"
    up = db.execute("select directory, parent_id from session_v2 where id = ?", (parent,)).fetchone()
    return bool(up) and _ours(db, up[0], up[1], depth + 1)
