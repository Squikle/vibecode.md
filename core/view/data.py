"""`.work/kit/now.json`: what the page knows, for a program that shows it. Its fields are a promise, each one stands in README.md."""
from datetime import datetime

import common
from find.mask import mask
from view import now as page

FORM = 1                                                    # one more when a field goes or means something else; a new field changes nothing
CODE = {"id", "batch", "key", "red"}                        # ids of the kit and of git, never words of anybody's
JOB = ("id", "title", "goal", "state", "since", "who", "why", "testing", "reviewing", "held", "expected", "merged_at", "after_error", "unreviewed", "untested")
QUESTION = ("n", "batch", "title", "ask", "pick", "others", "stands", "at", "until", "answer", "why")
MAIN = ("red", "running", "lost", "ship_error", "stop", "behind", "ready", "unshipped")


def write(f):
    """At every look, also with nothing new: `at` says how old the file is, whatever kept a later one from being written."""
    common.write(common.work() / "kit" / "now.json", _plain(data(f)))


def _main(m):
    """What nobody knows is None, never "all is well": without its record nobody knows what the last test said."""
    dark = MAIN if not m.get("known", True) else ("red", "lost", "ship_error", "ready") if m["unread"] else ()
    return {**{k: None if k in dark else m.get(k) for k in MAIN}, "stop": m["unread"] or m["stop"]}


def data(f):
    def job(b):
        kind, at, why = b.get("life") or (None, None, None)
        words = {"wait": page.in_line(b, f) if b["state"] in ("queued", "mergeable") and not page.to_send(b, f) else None,
                 "try": b.get("try"), "walked": "".join(page.walked(b, f["names"]))}
        return {**{k: b.get(k) for k in JOB}, **{k: page.unmarked(text) if text else None for k, text in words.items()}, "life": kind and {"kind": kind, "at": at, "why": why[1] if isinstance(why, tuple) else why}}
    return {"form": FORM, "at": f["now"], "jobs": [job(b) for b in f["batches"]],
            "questions": [{k: a.get(k) for k in QUESTION} for a in (*f["asks"], *f["went_on"], *f["lost"])],
            "waits": [{"key": key, "text": page.unmarked(text)} for key, _, text in page.waits(f)],
            "main": _main(f["main"]),
            "at_work": [{k: x[k] for k in ("role", "topic", "since")} for x in f["at_hand"]] if f["at_hand_known"] else None,
            "trouble": f["trouble"], "whole": not f["partial"]}


def _plain(x, key=None):
    """As JSON has it. Every text goes through the mask for keys, but for the kit's own ids."""
    if isinstance(x, dict):
        return {k: _plain(v, k) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    if isinstance(x, datetime):
        return x.isoformat(timespec="seconds")
    return x if x is None or isinstance(x, (bool, int, float)) or key in CODE else mask(str(x))
