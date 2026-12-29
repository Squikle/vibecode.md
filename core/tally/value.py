"""Is a role worth what it costs? A week's runs and money, what it wrote, and a measure with a line to hold it against
(`worth.json`, over it the project's `.kit/worth.json`). It advises; nothing is switched off by it."""
import collections
import json
import re
import statistics
import time

import common
from tally import reviews
from tally.merges import merges
from tally.prices import Prices
from tally.read import a_merge, chats, database, money, notes, placed, spend, table, total, unseen, when

LEAST = {"[spec-gap] of the causes": 15, "musts for each review that asks for changes": 5, "rounds until a yes": 5, "$ a merge": 5, "$ a run": 3}
COMMIT = re.compile(r"\bgit\s+(?:-C\s+\S+\s+)?commit\b")
FOUND = re.compile(r"^\s*(?:\d+[.)]|[-*]|\|)\s.*?(\b(blocker|must[- ]fix|major|minor|nit)\b|\[(fidelity|missing|conflict|arch|testable|order|spec-gap|"
                   r"no-test|timing|at-limit|drift|other)\])", re.I)


def value(now, back=0):
    """`back`: so many weeks before this one, which began on Monday."""
    t = time.localtime(now)
    since, until = (int(time.mktime((t.tm_year, t.tm_mon, t.tm_mday - t.tm_wday - 7 * back + 7 * n, 0, 0, 0, 0, 0, -1)) * 1000) for n in (0, 1))
    lines = {**common.read(common.HERE / "tally/worth.json"), **(common.read(common.home() / ".kit/worth.json") or {})}
    prices = Prices()
    with database() as db:
        there = chats(db, since, until)
        by = spend(db, there, prices, since, until)
        wrote = {role: _wrote(db, [s for s, c in there.items() if c["role"] == role], since, until) for role in {c["role"] for c in there.values()}}
        whose, gap = placed(db, there, until), unseen(db, {sid: by[sid] for sid in there}, since, until)
        part = spend(db, there, prices, since, until, key=lambda r: (there[r.sid]["role"], whose(r)))
    every_merge = merges()
    landed = [m for m in every_merge if m["id"] and since <= m["at"] * 1000 < until]
    seen = _measured(every_merge, since, until)
    rows, every = [], total(by.values())
    for role in dict.fromkeys([*lines, *sorted(wrote)]):
        mine = {s: by[s] for s, c in there.items() if c["role"] == role}
        one, line = total(mine.values()), lines.get(role) or {}
        least, most, words = a_merge({x: part[role, x] for x in ("own", "other", "unclear")}, len(landed))
        edge = (line.get("good") or {}).get("$ a merge", {}).get("most", 0)
        told, verdict = _judge(line, one, len(mine), {**seen, "$ a merge": (most if most and (least <= edge) == (most <= edge) else None, len(landed), words)})
        rows.append((role, len(mine), money(one, 0), _of(one, line.get("week")), told,
                     wrote.get(role, "-"), f"**{verdict}**"))
    print(f"{when(since)} to {'now' if until > now * 1000 else when(until)}: {len(landed)} merges\n")
    print(table(("Role", "Runs", "$", "Of its week", "Measured", "Wrote", "Verdict"), rows))
    print("\n`unknown`: too little to judge by, or no line for it. `trim`: fewer runs or a cheaper model. `may go`: over its week and under its line; the owner decides.")
    print("\n".join(notes(every, prices, gap)))
    return 0


def _of(one, week):
    known = f"{'>= ' * bool(one.missing)}{one.usd / week:.0%}" if week and (one.usd or not one.missing) else "unknown"
    return f"{known} of ${week}" if week else "-"


def _measured(done, since, until):
    """{what: (value, of how many)}. A review counts in the week in which its job was merged, else in its own."""
    at = {m["id"]: m["at"] * 1000 for m in done}
    every = [{**r, "at": at.get(r["job"], r["at"])} for r in reviews.reviews()]
    some = [r for r in every if since <= r["at"] < until]
    tags = [tag for r in some for _, tag in r["tags"] if tag != "smell"]
    no = [sum(w in reviews.SEVERE for w in r["weights"]) for r in some if r["yes"] is False]
    ends = [n for yes, n in reviews.rounds(every).values() if yes and since <= yes < until]
    return {"[spec-gap] of the causes": (tags.count("spec-gap") / len(tags) if tags else None, len(tags)),
            "musts for each review that asks for changes": (sum(no) / len(no) if no else None, len(no)),
            "rounds until a yes": (statistics.mean(ends) if ends else None, len(ends))}


def _judge(line, one, runs, seen):
    """(what was measured, the verdict)"""
    seen = {**seen, "$ a run": (one.usd / runs if runs else None, runs, money(one, 2, runs))}
    lost, week = one.missing / max(one.steps + one.shrinks - one.missing, 1), line.get("week") or 0
    clear = lost <= 0.1 and (one.usd > week) == (one.usd * (1 + lost) > week)  # as if the missing ones cost the usual
    known, good, told = bool(runs and line.get("good")) and clear, True, []
    for what, want in (line.get("good") or {}).items():
        have, n, *words = seen.get(what, (None, 0, "nothing measures it"))
        edge = want.get("most", want.get("least"))
        thin = f"only {n}" if n < LEAST.get(what, 1) else ""
        if not thin and have is not None and what.startswith("[spec-gap]") and 0 < have < 1 and abs(have - edge) < (have * (1 - have) / n) ** 0.5:
            thin = "too near the line"
        if what.startswith("$") and have is not None and have <= edge < have * (1 + lost):
            thin = "too near the line for what is missing"
        known &= not thin and have is not None
        good &= have is not None and (have <= edge if "most" in want else have >= edge)
        told.append(f"{what}: {words[0] if words else '-' if have is None else f'{have:.2f}'}, line {edge:g}, {thin or f'of {n}'}")
    told += ["over one request in ten is missing" if lost > 0.1 else "its $ are too near its week for what is missing"] * bool(told and not clear)
    over = 0 < week < one.usd
    verdict = "unknown" if not known else ("trim" if over else "keep") if good else "may go" if over else "trim"
    return "; ".join(told) or "no line for it", verdict


def _wrote(db, sids, since, until):
    n, files = collections.Counter(), set()
    for sid in sids:
        for r in db.execute("select json_extract(data, '$.name') name, json_extract(data, '$.state.input') input from session_part where session_id = ? and "
                            "type = 'tool' and time_created >= ? and time_created < ? and json_extract(data, '$.state.status') = 'completed' and "
                            "json_extract(data, '$.name') in ('edit', 'write', 'patch', 'shell', 'bash')", (sid, since, until)):
            into = json.loads(r["input"] or "{}")
            if r["name"] in ("shell", "bash"):
                n["commits"] += bool(COMMIT.search(into.get("command") or ""))
                continue
            files.add(into.get("path") or into.get("filePath"))
            n["findings"] += sum(bool(FOUND.match(x)) for x in str(into.get("content") or into.get("newString") or into.get("patch") or "").splitlines())
    return f"{len(files)} files, {n['findings']} findings, {n['commits']} commits"
