"""`kit gate take-over`: this computer's own settings from the older place, `.work/ci/machine.json`, into git's own folder
(`gate_core.PLACE`), where no pull, merge or checkout writes. Run once by hand: it shows the whole file and where the code
would go, and moves it with `--yes`, which the guard leaves to the owner. The gate never does it by itself. A file that came
with the project's files stays where it is: whoever wrote it would say where the code is sent."""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

import gate_core as core

BY_HAND = f"the owner reads it, and writes what is theirs into {core.PLACE} by hand; then they delete it"
SENDS = (*core.THIS_COMPUTERS, "lts")  # `lts`: `kit follow` pushes `main` there
LOGIN = re.compile(r'(://)[^"\s/]*@')  # what stands before the `@` may hold a password
NEWLINE, IDENT = re.compile(rb"\r?\n"), re.compile(rb"\$Id: [^$\n]*\$")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="kit gate take-over", description=__doc__.split(":")[1].strip(), allow_abbrev=False)
    ap.add_argument("--yes", action="store_true", help="move it; without this it is only shown")
    a = ap.parse_args(argv)
    top, new = core.main_tree(), core.machine_file()
    old = top / core.BEFORE
    if not old.exists():
        print(f"TAKE-OVER: nothing to take over: there is no {core.BEFORE}")
        return 0
    try:
        text = old.read_bytes().decode("utf-8")
    except UnicodeDecodeError:  # with other letters in their place a path in it is lost
        text = ""
    said = core.an_object(text)
    there = new.exists() and (said is None or core.an_object(new.read_text(encoding="utf-8", errors="replace")) != said)  # the same: a run was cut before its end
    why = (f"{core.PLACE} is there already, with other settings" if there else "it is no JSON object in UTF-8" if said is None
           else f"it came with the project's files ({how})" if (how := came(old, top)) else "")
    if why:
        print(f"TAKE-OVER REFUSED: {core.BEFORE} stays: {why}; fix: {BY_HAND}")
        return 1
    shown = lambda what, **more: LOGIN.sub(r"\1...@", json.dumps(what, ensure_ascii=True, **more))
    where = {k: said[k] for k in SENDS if said.get(k)}
    print(f"{core.BEFORE} holds, whole:\n{shown(said, indent=1)}\nit names {'these places for the code: ' + shown(where) if where else 'no place for the code'}; its commands are above")
    if not a.yes:
        print("TAKE-OVER: nothing is changed; if all of it is the owner's, its commands too, they say in their own `build` chat: run python -I -X utf8 tools/kit/kit.py gate take-over --yes (python3 on macOS and Linux)")
        return 0
    new.parent.mkdir(exist_ok=True)
    core.write(new, text)  # as it was written, so nothing of it is lost
    old.unlink()
    print(f"TAKE-OVER OK: {core.BEFORE} is now {new.as_posix()}")
    return 0


def came(path: Path, top: Path) -> str:
    """How git knows this file, "" when it does not: it is in the index; its content is an object of git's, as that of
    each file a checkout wrote is, one of a merge that broke off too; or a commit had its path, or had a link or a
    repository where its folder belongs. What git cannot say: a commit fetched without a branch, thrown away since."""
    names = {core.BEFORE.casefold(), ".work/ci", ".work"}
    here = lambda out: any(p.casefold() in names for p in core.paths(out))
    if here(core.git("ls-files", "-z", "--", ":(top,icase).work", cwd=top)):
        return "git tracks it"
    data = path.read_bytes()
    plain = IDENT.sub(b"$Id$", data)  # the ways a checkout changes a text
    forms = {f for d in (data, plain) for f in (d, NEWLINE.sub(b"\n", d), NEWLINE.sub(b"\r\n", d))}
    ids = {h(b"blob %d\0" % len(f) + f).hexdigest() for f in forms for h in (hashlib.sha1, hashlib.sha256)}
    ids.add(core.git("hash-object", "--", str(path), cwd=top))  # by the filters that `.gitattributes` names
    asked = subprocess.run(["git", "cat-file", "--batch-check"], cwd=top, input="\n".join(ids) + "\n", text=True,
                           capture_output=True, timeout=core.GIT_S, creationflags=core.NO_WINDOW)
    if asked.returncode or " blob " in asked.stdout:
        return "git holds its content"
    fetched = core.run(["git", "rev-parse", "--verify", "--quiet", "FETCH_HEAD"], cwd=top).stdout.split()
    if here(core.git("log", "--all", "--reflog", *fetched, "--full-history", "-m", "--format=", "--name-only", "-z", "--",
                     ":(top,icase).work", cwd=top)):
        return "a commit has it"
    return ""
