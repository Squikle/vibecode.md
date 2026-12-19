"""Did the coordinator's newest compaction keep the checkpoint (core-keep's `core-keep: checkpoint end` line and the
checkpoint's lines, copied verbatim)? Reads `opencode.db` read-only.
Usage: python3 -I -X utf8 tools/work/compaction_proof.py [--session ses_..] [--db ..] [--work ..]"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)
import argparse
import json
import pathlib
import sqlite3
import subprocess

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))  # `python3 -I` leaves it off
from mine import opencode_db  # noqa: E402
import role_data  # noqa: E402  (pi's sessions beside opencode's: `connect`)

END = "core-keep: checkpoint end"


def proof(data: dict, now: str) -> str:
    """One line: status, output tokens, the end line, the share of the checkpoint's lines copied verbatim."""
    summary, lines = data.get("summary") or "", [x.strip() for x in now.splitlines() if x.strip()]
    have = {x.strip() for x in summary.splitlines()}
    got = sum(x in have for x in lines)
    return (f"{data.get('status')} | tokens.output {(data.get('tokens') or {}).get('output')} | end line "
            f"{'yes' if END in summary else 'NO'} | checkpoint lines {got}/{len(lines)}"
            f" ({100 * got // max(1, len(lines))}%) | error {(data.get('error') or {}).get('message', '-')}")


def main(argv=None) -> int:
    git = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True,
                         text=True, cwd=pathlib.Path(__file__).parent)  # the repo's own, wherever it is run from
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--work", default=str(pathlib.Path(git.stdout.strip()).parent / ".work"))
    a.add_argument("--db", default=str(opencode_db()))
    a.add_argument("--session")
    o = a.parse_args(argv)
    work = pathlib.Path(o.work)
    ses = o.session or (work / "watch" / "coordinator-id").read_text(encoding="utf-8").strip()
    row = role_data.connect(o.db).execute(
        "select data from session_message where session_id=? and type='compaction' order by time_created desc limit 1",
        (ses,)).fetchone()
    print(f"{ses}: " + (proof(json.loads(row[0]), (work / "coordinator-now.md").read_text(encoding="utf-8"))
                        if row else "no compaction yet"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
