"""`kit vault`: the project's docs as linked notes in Obsidian. No model reads or writes them."""
import argparse
from pathlib import Path

import common
from vault import app, build
from vault.keep import resolve, saved

HOW = "kit vault build [--if-changed | --later], open, status, check <id>, or resolve <note>"
HELP = f"""kit vault: the project's docs as linked notes in Obsidian: one for each batch, feature, decision, question and merge,
with tables over them. Made from `main` by code; `kit merge` starts it. What you write in a note stays there.

  {HOW}

  build          brings the notes up to `main`. --if-changed: only when something is new. --later: at once back, it runs by itself
  open           the vault in Obsidian
  status         how old it is, and what needs you
  check <id>     would the docs still read well after this batch's merge? Exit 1 names what would not
  resolve <note> you have merged the waiting version into the note by hand"""
SHOWN = 8                                    # lines of one kind; the record has them all


class Args(argparse.ArgumentParser):
    def error(self, message):
        common.refuse(message, HOW, 2)


def main(argv):
    args = Args(prog="kit vault", add_help=False, allow_abbrev=False)
    args.add_argument("act", nargs="?", choices=("build", "open", "status", "check", "resolve"))
    args.add_argument("what", nargs="?")
    for flag in ("--if-changed", "--later", "--wait"):
        args.add_argument(flag, action="store_true")
    args.add_argument("-h", "--help", action="store_true")
    got = args.parse_args(argv[1:])
    if got.help or not got.act:
        print(HELP)
        return 0 if got.help else 2
    if bool(got.what) != (got.act in ("check", "resolve")) or got.act != "build" and (got.if_changed or got.later):
        common.refuse(f"`{got.act}` takes {'one name' if got.act in ('check', 'resolve') else 'no such word'}", HOW, 2)
    if got.act == "build":
        return _build(got)
    return {"open": _open, "status": _status}[got.act]() if not got.what else {"check": _check, "resolve": _resolve}[got.act](got.what)


def _build(got):
    if got.later:
        build.later()
        print("vault: it is being built, nobody waits; `kit vault status` says how it went")
        return 0
    said = build.build(got.if_changed, build.WAIT_S if got.wait else 0)
    if said is None:
        print("vault: nothing new")
        return 0
    print(f"vault: {said['notes']} notes of {said['rev']} in {said['seconds']} s: {said['written']} written, {said['merged']} with your edits "
          f"merged, {said['deleted']} gone")
    return _owed(said)


def _owed(said):
    """What needs somebody, in few lines. 1 when a note or a doc does."""
    vault = Path(said["vault"])
    for kind, names in (("both the owner and the docs changed", [x for x in said["conflicts"] if x not in said["gone"]]),
                        ("its doc is gone, the owner's words are in it; on their word `kit vault resolve <note>` makes it theirs", said["gone"]),
                        ("saved while a build wrote the note, kept as a note of its own until the owner moves or deletes it", saved(vault)),
                        ("held by a program, comes with the next build", said["held"]),
                        ("a path too long for this system, it does not get the docs: tell the owner, a shorter name helps, or a vault higher up", said["long"]),
                        ("a row that no note can be made of", said["misses"]), ("a link that names nothing", said["dangling"])):
        if names:
            print(f"  {len(names)} x {kind}:")
            print("\n".join(f"    {x}" + (f" ({', '.join(said['clashes'][x])})" if x in said["clashes"] else "") for x in names[:SHOWN]))
            if len(names) > SHOWN:
                print(f"    and {len(names) - SHOWN} more: .work/kit/{build.RECORD}")
    if both := [x for x in said["conflicts"] if x not in said["gone"]]:
        print(f"  The owner's notes stay as they are. The new version of each: {vault / '.vaultify/conflicts'}/<note>\n"
              f"  Once the owner has its new lines in the note too: kit vault resolve {both[0]}")
    if failed := [x for x in said["history"] if x.startswith("error")]:
        print(f"  The vault's own history failed, so this build cannot be taken back: {failed[0]}")
    if said["settings_wait"]:
        print("  Obsidian has the vault open: the look of dates and tables comes with the first build after it was closed")
    return 1 if said["conflicts"] or said["misses"] else 0


def _status():
    said = build.record()
    if not said:
        print("vault: not built yet; kit vault build")
        return 1
    if said.get("error"):
        print(f"vault: the build of {said['at']} broke off: {said['error']}")
        return 1
    behind = common.git("rev-list", "--count", f"{said['rev']}..main", cwd=common.home())
    print(f"vault: {said['vault']}\n  {said['notes']} notes of {said['rev']}, {said['at'].replace('T', ' ')}"
          + (f"; `main` is {behind} commits further" if behind != "0" else ", as `main` is"))
    return _owed(said)


def _open():
    said = build.record()
    if not said.get("hub"):
        common.refuse("there is no vault yet", "kit vault build")
    vault = Path(said["vault"])
    if not app.show(vault, said["hub"]):
        print(f"Obsidian does not know this folder yet. In Obsidian: Open folder as vault, {vault}\nFrom then on `kit vault open` does it.")
        return 1
    print(f"vault: {vault / said['hub']} is open")
    return 0


def _check(name):
    found, torn = build.check(name)
    for path in torn:
        print(f"not judged, it conflicts with `main`: {path}")
    print("\n".join(f"vault: {x}" for x in found) or f"vault: the docs of {name} read well")
    return 1 if found else 0


def _resolve(name):
    vault = build.place()
    path = Path(name)
    if path.is_absolute():
        path = path.resolve()
        path = path.relative_to(vault) if path.is_relative_to(vault) else Path("..")
    rel = path.as_posix().removeprefix(".vaultify/conflicts/")
    with common.lock("vault"):
        said = build.record()
        if ".." in Path(rel).parts or rel not in said.get("conflicts", ()) or not resolve(vault, rel):
            common.refuse(f"{name} is no note that waits for you", "kit vault status names them", 2)
        said["conflicts"].remove(rel)
        common.write(common.work() / "kit" / build.RECORD, {**said, "gone": [x for x in said["gone"] if x != rel], "key": None})
    print(f"vault: {rel} is yours as it stands; {len(said['conflicts'])} left")
    return 0
