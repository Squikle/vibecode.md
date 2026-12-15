"""`flow.py sid <prefix>`: the full session id a prefix names, never a guess (a coordinator once sent 3 follow-ups in
one day to ids it made up from 12-character prefixes).

python3 -I -X utf8 tools/work/flow.py sid <prefix>
    <prefix>: the id's start, `ses_` optional. Ids are read whole (`ses_` + 12 hex + 14 letters or digits, `ID`) from
    `<main tree>/.work/watch/expect.json` (keys and values), then the coordinator's log `<main tree>/.work/
    coordinator-log.md` (`ready.LEDGER_FILE`); a cut id in either is never a match. Exit 0: the one id, alone on its
    line; 1: no match; 2: ambiguous (each match on its line, with where it was read first) or usage.
"""
from __future__ import annotations

import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))  # `python3 -I` leaves it off
import ready  # noqa: E402  (`LEDGER_FILE`)
import role_data  # noqa: E402

ID = re.compile(r"\bses_[0-9a-f]{12}[0-9A-Za-z]{14}\b")
SOURCES = ("watch/expect.json", ready.LEDGER_FILE)
USAGE = "usage: flow.py sid <prefix>  (at least 4 characters after `ses_`)"


def known(work: Path) -> dict[str, str]:
    """Each full id in the SOURCES, in their order, to the first source naming it."""
    out: dict[str, str] = {}
    for rel in SOURCES:
        try:
            text = (work / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for sid in ID.findall(text):
            out.setdefault(sid, rel)
    return out


def main(argv: list[str], work: Path | None = None) -> int:
    prefix = argv[0] if len(argv) == 1 else ""
    prefix = prefix if prefix.startswith("ses_") else f"ses_{prefix}"
    if len(prefix) < 8:
        print(USAGE, file=sys.stderr)
        return 2
    work = work or role_data.main_work(ROOT)
    hits = {sid: rel for sid, rel in known(work).items() if sid.startswith(prefix)}
    if not hits:
        print(f"flow sid: no session id starts {prefix} in {', '.join(str(work / r) for r in SOURCES)}",
              file=sys.stderr)
        return 1
    if len(hits) > 1:
        print(f"flow sid: {prefix} is ambiguous, {len(hits)} ids:", file=sys.stderr)
        print("\n".join(f"{sid}  ({rel})" for sid, rel in hits.items()))
        return 2
    print(next(iter(hits)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
