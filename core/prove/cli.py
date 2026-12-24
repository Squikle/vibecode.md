"""`kit prove <id>`: is each new test red without the change? Which checks did it take out, and where else stands the text it took out?"""
import argparse
import os
import sys
import time
from pathlib import Path

import common
from branch import shared
from pack import change
from prove import copies, found, runs

ALL_S = 20 * 60  # no test begins after that
SHOWN = 12  # rows of one kind in what it prints
MOST = 80  # rows of one kind in prove.json
HELP = """Runs each new or changed test on the code before the change and on the code after it, in two copies of its own in the temp
folder: red before, green after is what a test should be. It is a proof only where a check in the test itself failed; one that was red by another
error is named apart, with its reason. Also names the checks that the change took out, and other places that still hold a text it took out. It judges the commit at the branch's tip and stops nothing: a test of something that was
right before is green on both, and may be fine. Result: .work/<id>/prove.json, which `kit pack` shows.
Exit 0: it was looked at, whatever was found. 1: refused. 3: another one works on this batch."""


def main(argv):
    ap = argparse.ArgumentParser(prog="kit prove", description=HELP, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    ap.add_argument("id")
    batch = ap.parse_args(argv[1:]).id
    for name in [x for x in os.environ if x.upper().startswith("GIT_")]:
        del os.environ[name]
    b, base, head = change.of(batch)
    with copies.held(batch) as two:
        rec = look(b, base, head, two)
        common.write(shared.folder(batch) / "prove.json", rec)  # before the copies go: nothing that happens to them takes it away
    print("\n".join(said(batch, rec)))
    for folder in two.stuck:
        print(f"a copy cannot be deleted, a program holds a file in it: {folder}. The next kit prove {batch} tries again")
    return 0


def look(b, base, head, two):
    rows = change.hunks(change.diff(base, head))
    ids, unread = found.tests(base, head)
    same, bad = found.twins(rows, head, common.read(shared.folder(b["id"]) / "brief.md") or "")
    gone = found.removed(rows)
    return {"head": head, "base": base, "at": shared.now(), "tests": ran(b, base, head, ids, two) if ids else [], "removed": gone[:MOST], "same": same[:MOST],
            "more": {"removed": max(len(gone) - MOST, 0), "same": max(len(same) - MOST, 0)},
            "unread": unread + bad}


def ran(b, base, head, ids, two):
    end, files, out = time.monotonic() + ALL_S, {}, []
    for one in ids:
        files.setdefault(one.split("::", 1)[0], []).append(one.split("::", 1)[1])
    two.make(base, head, list(change.files(base, head)))
    runner = runs.Runner(two, b["tree"] and Path(b["tree"]))
    for n, (file, names) in enumerate(files.items(), 1):
        if time.monotonic() > end:
            before = after = dict.fromkeys(names, f"not run: {ALL_S // 60} min were over")
        else:
            print(f"kit prove: {file} ({n} of {len(files)})", file=sys.stderr, flush=True)
            before, after = runner.of(two.old, file, names), runner.of(two.new, file, names)
        out += [{"test": f"{file}::{name}", "before": before[name], "after": after[name]} for name in names]
    return out


def sorts(tests):
    """The tests by what they say: green on both, not green now, not run on a side, red then green by a check of their own, and that by
    something else, which lacks a proof."""
    out = {"both": [], "lacks": [], "red": [], "unrun": [], "good": []}
    for t in tests:
        if "not run" in (t["before"][:7], t["after"][:7]):
            out["unrun"].append(t)
        elif t["after"] != "green":
            out["red"].append(t)
        else:
            out["both" if t["before"] == "green" else "good" if runs.CHECK.match(t["before"], len("red: ")) else "lacks"].append(t)
    return out


def said(batch, rec):
    kinds = sorts(rec["tests"])
    more = rec["more"]
    lacks, unread = (f"{len(rows)} {what}" if rows else "" for rows, what in ((kinds["lacks"], "red before with no proof, "), (rec["unread"], "not looked at")))
    yield (f"PROVE {batch} {rec['head'][:8]}: {len(rec['tests'])} new or changed tests: {len(kinds['good'])} red before and green now, {lacks}"
           f"{len(kinds['both'])} green on both, {len(kinds['red'])} not green now, {len(kinds['unrun'])} not run | checks taken out: {len(rec['removed']) + more['removed']} | "
           f"other places with a text it took out: {len(rec['same']) + more['same']}{' | ' * bool(unread)}{unread} -> .work/{batch}/prove.json")
    yield from _rows("red before by its own check, green now. A proof, unless that check only saw a failed start, a caught error or a timeout:",
                     [f"{t['test']}: {t['before']}" for t in kinds["good"]])
    yield from _rows("green on both, so it does not show the change:", [t["test"] for t in kinds["both"]])
    yield from _rows("red before by an error, not by a check in the test itself, so no proof; see why:", [f"{t['test']}: {t['before']}" for t in kinds["lacks"]])
    yield from _rows("not green now:", [f"{t['test']}: {t['after']}" for t in kinds["red"]])
    yield from _rows("not run:", [f"{t['test']}: {t['after'] if t['after'].startswith('not run') else t['before'] + ' (on the old code)'}" for t in kinds["unrun"]])
    yield from _rows("a check taken out:", [f"{x['file']}:{x['line']} (before): {x['text'][:160]}" for x in rec["removed"]], more["removed"])
    yield from _rows("the same text elsewhere:", [f"{x['file']}:{x['line']}: {x['text'][:160]} (as {x['was']})" for x in rec["same"]], more["same"])
    yield from _rows("not looked at:", rec["unread"])


def _rows(title, rows, more=0):
    if rows:
        yield title
        yield from (f"  {x}" for x in rows[:SHOWN])
    if left := max(len(rows) - SHOWN, 0) + more:
        yield f"  and {left} more"
