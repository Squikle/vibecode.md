#!/usr/bin/env python3
"""The coordinator's live state for its compaction. `tools/work/core_keep.py push` runs it and gives its block, with
`docs/workflow/coordinator-core.md`, to each env's shim (OpenCode: one user message to the summarizer, verbatim).

Three parts, each read on its own: the beat (`coord-beat.py --parent <session>`: gates, locks, children, queue), the
log's last 20 lines (`.work/coordinator-log.md`), and the session's open pins (the news plug-in's `items.json`: kind
`blocks`, `waits on you` or `bug`, not checked in `checks.json`). A part it cannot read becomes one `state not read: ` line and the
rest still prints; it always exits 0.

    python3 -I -X utf8 tools/work/core_state.py --session <ses_id> --work <main tree>/.work
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse
import json
import os
import pathlib
import subprocess
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NEWS = pathlib.Path(os.environ.get("NEWS_DATA") or pathlib.Path.home() / ".local" / "share" / "news")
PIN_KINDS = ("blocks", "waits on you", "bug")
LOG_LINES = 20
PINS_MAX = 15
BEAT_S = 8  # the plugin waits 12 s for all of this


def beat(session, work):
    done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(HERE / "coord-beat.py"), "--parent", session,
                           "--work", str(work)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=BEAT_S)
    if done.returncode:
        raise RuntimeError(f"exit {done.returncode}: {(done.stderr.strip().splitlines() or ['no output'])[-1][:160]}")
    return done.stdout.strip().splitlines()


def log(work, n=LOG_LINES):
    return (pathlib.Path(work) / "coordinator-log.md").read_text(encoding="utf-8").splitlines()[-n:]


def is_open(item, checks):
    """The news plug-in's rule (`news-core.js` `isOpen`): checked only while its kind and text still match."""
    c = checks.get(item["tag"])
    return not c or c.get("kind") != item.get("kind") or c.get("text") != item.get("text")


def pins(session, news=NEWS, n=PINS_MAX):
    news = pathlib.Path(news)
    items = json.loads((news / "items.json").read_text(encoding="utf-8"))["items"]
    p = news / "checks.json"
    checks = json.loads(p.read_text(encoding="utf-8")).get("checks", {}) if p.exists() else {}
    mine = [i for i in items.values() if isinstance(i, dict) and i.get("sessionID") == session
            and i.get("kind") in PIN_KINDS and is_open(i, checks)]
    mine.sort(key=lambda i: (PIN_KINDS.index(i["kind"]), -i.get("updated", 0)))
    return [f"\U0001F4CC [{i['tag']}] {i['kind']}: {i.get('text', '')}" for i in mine[:n]]


def block(session, work, news=NEWS, read_beat=beat):
    out = [f"## Live state at {time.strftime('%Y-%m-%d %H:%M')} (core-keep)"]
    parts = (("beat `coord-beat.py`", lambda: read_beat(session, work)),
             (f"log `{pathlib.Path(work) / 'coordinator-log.md'}`, last {LOG_LINES} lines", lambda: log(work)),
             ("open pins", lambda: pins(session, news)))
    for title, read in parts:
        try:
            lines = read() or ["(none)"]
        except Exception as e:  # one part's failure never hides the others
            out.append(f"state not read: {title.split(' `')[0]}: {type(e).__name__}: {e}"[:300])
            continue
        out += [f"### {title}", *lines]
    return "\n".join(out)


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    a.add_argument("--session", required=True)
    a.add_argument("--work", default=str(ROOT / ".work"))
    a.add_argument("--news", default=str(NEWS))
    args = a.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(block(args.session, args.work, args.news))
    return 0


if __name__ == "__main__":
    sys.exit(main())
