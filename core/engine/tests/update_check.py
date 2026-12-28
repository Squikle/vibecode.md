"""Does the kit still work with another OpenCode? Ask before you update: `python -I -X utf8 <this file> newest`, or a version
like `2.6.7`; without one: the installed one. About 7 minutes, no cost. That OpenCode goes into a temporary folder; the
installed one, its server and its chats are not touched. The checks: `by_hand.py`, `by_hand_one.py`, and the window's where it is there.
Exit 0: safe. 1: something breaks, the last lines say what. 2: it could not be tried."""
import os
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE)]
import common  # noqa: E402
from engine import opencode as engine  # noqa: E402
from scratch import bare, room  # noqa: E402

PARTS = {"the kit": [sys.executable, "-I", "-X", "utf8", HERE / "by_hand.py"],
         "the queue": [sys.executable, "-I", "-X", "utf8", HERE / "by_hand_one.py"],
         "the window": ["node", HERE.parents[2] / "window" / "check.mjs"]}


def fetch(version, folder):
    if not re.fullmatch(r"newest|\d+\.\d+\.\d+[\w.-]*", version, re.A):
        common.refuse(f"no version {version!r}", "newest, or one like 2.6.7", 2)
    npm = shutil.which("npm") or common.refuse("no `npm` on the path", "install Node", 2)
    done = common.run([npm, "install", "-g", "--cache", folder / "cache", f"@opencode/cli@{version.replace('newest', 'latest')}"], 600)
    os.environ["PATH"] = os.pathsep.join([str(folder if common.WIN else folder / "bin"), os.environ["PATH"]])
    if done.returncode or folder not in Path(engine._exe()[0]).parents:  # else the installed one would be tried in its place
        common.refuse(f"OpenCode {version} could not be fetched: {done.stderr.strip()[-300:]}", "is it there, and the network?", 2)


def judge(name, args):
    """(how many checks hold, what breaks). A check that falls in the middle, or that checks nothing, holds nothing."""
    shutil.which(args[0]) or common.refuse(f"no `{args[0]}` on the path, {name} needs it", "install it", 2)
    done = common.run(args, 900)
    if done.returncode == 2:
        common.refuse(f"{name}: {(done.stderr.strip() or 'it said nothing').splitlines()[-1]}", "then try again", 2)
    print(f"== {name}\n{done.stdout.strip()}", flush=True)
    good = re.findall("^ok ", done.stdout, re.M)
    bad = [f"{name}: {row.strip()}" for row in re.findall("^RED(.*)", done.stdout, re.M)]
    if done.returncode and (done.stderr.strip() or not bad) or not good:
        why = (done.stderr.strip() or "it said nothing").splitlines()[-1]
        at = re.findall(r'File ".*?([^/\\\\]+)", (line \d+), in .*\n +(.+)', done.stderr)[-1:]  # the line it fell on
        bad.append(f"{name}: its check stopped there, the rest is not known: {why[:300]} {' '.join(sum(at, ()))[:200]}".strip())
    return len(good), bad


def main(version=None):
    bare()
    with room() as folder:
        # `npm install -g` fills this folder, also when that OpenCode updates itself by it
        os.environ.update({"NPM_CONFIG_PREFIX": str(folder), **{f"XDG_{x}_HOME": str(folder / x) for x in ("DATA", "CONFIG", "STATE", "CACHE")}})
        if version:
            fetch(version, folder)
        said = common.run([*engine._exe(), "--version"], 60).stdout.split() or common.refuse("`opencode --version` says nothing", "try it by hand", 2)
        name = f"OpenCode {said[-1].lstrip('v')}"
        there = {part: args for part, args in PARTS.items() if args[-1].is_file()}
        print(f"{name}, {' and '.join(there)}: about 7 minutes", flush=True)
        good, bad = zip(*(judge(*part) for part in there.items()))
    good, bad = sum(good), sum(bad, [])
    print(f"\nDO NOT UPDATE to {name}: {good} checks hold, and this breaks:" if bad else
          f"\n{name}: SAFE TO UPDATE, as far as {good} checks see ({' and '.join(there)}).", *bad, sep="\n- ")
    return bool(bad)


if __name__ == "__main__":
    try:
        sys.exit(main(*sys.argv[1:2]))
    except common.Refused as e:
        print(f"NOT TRIED: {e}", file=sys.stderr)
        sys.exit(2)
