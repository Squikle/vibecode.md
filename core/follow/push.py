"""What is merged here goes to the branch `lts` of each place that this machine names, so a second computer has it with no
one asking. Forward only, by a plain push of that one branch: what git refuses is told and not mended. Each new `main` is
tried once, and again each hour while a place has not got it; at once is `kit follow run`."""
import os
import re
import time
from pathlib import Path

import common
from find.mask import mask

RECORD = ".work/kit/follow.json"
PUSH_S = 600
AGAIN_S = 60 * 60  # a computer that was asleep
BEHIND_S = 15 * 60  # a place that fails for longer is told
# No terminal, no window: an empty `GIT_ASKPASS` also stands before `core.askPass` and `SSH_ASKPASS`.
ENV = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "GIT_ASKPASS": "", "SSH_ASKPASS_REQUIRE": "never", "LC_ALL": "C"}
SSH = "ssh -o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=30 -o ServerAliveCountMax=4"
KNOWN = (  # git's words, what they mean, and what to do
    (r"\((fetch first|non-fast-forward)\)", "it has commits that main lacks", "Bring them into main as a batch"),
    (r"Working directory has|Could not update working tree", "files there are changed and not committed",
     "The owner commits or undoes them there"),
    (r"checked out\)", "it is open there and takes no push", "The owner runs there: git config receive.denyCurrentBranch updateInstead"),
)


def setting():
    """The file with this machine's own settings, in git's own folder, where no pull or merge writes; the gate reads the same.
    Where it lies is said here and nowhere else in this part."""
    return Path(common.git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=common.work().parent)) / "vibecode/machine.json"


def fix():
    return f'the owner asks their own `build` chat to run git remote add <name> <path or URL of the repository there> and then to add "lts": {{"to": ["<name>"]}} to {setting().as_posix()}'


def places():
    """The places of this machine's setting; none: this is off. Each is a git remote, never a path or a URL:
    a pull brings neither this file nor a remote, but it can bring a folder that a path names."""
    said = common.read(setting()) or {}
    given = said.get("lts") if isinstance(said, dict) else said
    if not given:
        return []
    to = given.get("to") if isinstance(given, dict) else None
    if not isinstance(to, list) or not to or not all(x in common.git("remote", cwd=common.main_checkout()).splitlines() for x in to):
        common.refuse("`to` of `lts` is no list of this project's git remotes", fix(), 2)  # not its words: a URL may hold a password
    if given.get("branch", "lts") != "lts":
        common.refuse("`lts` names a `branch` of its own", f"only `lts` is pushed: the owner, or their `build` chat when they ask there, takes `branch` out of {setting().as_posix()}", 2)
    return to


def kick():
    """Starts a run in the background when `main` is new to a place, or an hour after it did not get there."""
    if not (to := places()):
        return "off"
    tip, had, now = _main(), _state(), time.time()
    if all(was.get("tried") == tip and not (was.get("why") and now - was["at"] > AGAIN_S) for was in (had.get(x, {}) for x in to)):
        return "nothing new"
    common.detach([*common.kit_cmd(), "follow", "run"], cwd=common.home())
    return "started"


def run():
    """Pushes until `main` stands still. A second run waits a moment and gives up: the first sees the `main` it came for."""
    to, done = places() or common.refuse("no second place is named on this machine", fix(), 2), None
    with common.lock("follow"):
        while (tip := _main()) != done:
            had = _state()
            common.write(common.home() / RECORD, {x: _push(x, tip, had.get(x, {})) for x in to})
            done = tip


def due():
    """For the tick: starts what is owed, and gives (place, line) of what has failed for long. It never stops a tick."""
    try:
        kick()
        return late(time.time())
    except Exception as e:
        return [("setting", _clean(str(e)))]


def late(now):
    had = _state()
    return [(x, line(x, had[x])) for x in places()
            if had.get(x, {}).get("why") and now - had[x]["since"] > BEHIND_S]


def status():
    """One line for each place, and whether each has the newest."""
    tip, had, out = _main(), _state(), []
    for x in places():
        was = had.get(x, {})
        new = was.get("has") == tip
        out.append((new, line(x, was) if was.get("why") else f"{x}: has the newest, {tip[:8]}" if new else
                    f"{x}: has {(was.get('has') or 'nothing yet')[:12]}, main is {tip[:8]}. To send it: kit follow run"))
    return [text for _, text in out], all(new for new, _ in out)


def line(place, was):
    """The place comes last: `Now.md` cuts a line at 160 signs."""
    return f"another computer is behind: {was['why']}. {was['fix']}, then kit follow run. It is {place}"


def command(place, tip):
    return ["git", "push", "--porcelain", "--no-follow-tags", "--no-recurse-submodules", place, f"{tip}:refs/heads/lts"]


def dry():
    return [" ".join(command(x, _main())) for x in places()]


def _clean(text):
    """A text of git's or of a server's, for a message and the page: no login, no key and no control signs in it."""
    text = re.sub(r"(://|\b\w[^@\s/\\:]*:(?![/\\\s])).*@", r"\1...@", text)  # to the last `@`: a password may hold one, or a `/`
    return mask("".join(x if x.isprintable() else " " for x in text))


def _push(place, tip, was):
    here = common.main_checkout()
    env = {**os.environ, **ENV}
    if not (env.get("GIT_SSH_COMMAND") or env.get("GIT_SSH") or common.run(["git", "config", "core.sshCommand"], 60, cwd=here).stdout.strip()):
        env["GIT_SSH_COMMAND"] = SSH  # the owner's own way stays
    done, now = common.run(command(place, tip), PUSH_S, cwd=here, env=env), time.time()
    if not done.returncode:
        return {"has": tip, "tried": tip}
    said = [x.strip() for x in f"{done.stdout}\n{done.stderr}".splitlines() if x.strip()] or [f"exit {done.returncode}"]
    refused = next((x.split("\t")[-1] for x in said if x.startswith("!")), None)
    words = _clean(refused or next((x for x in said if x.startswith(("ssh:", "fatal:", "error:"))), said[-1]))
    why, fix = next(((why, fix) for known, why, fix in KNOWN if re.search(known, words)),
                    ('git says "' + words[:60].replace('"', "'") + '"', "See that it is on and takes a push"))
    return {"has": was.get("has"), "tried": tip, "at": now, "since": was.get("since") or now, "why": why, "fix": fix}


def _main():
    return common.git("rev-parse", "refs/heads/main", cwd=common.main_checkout())


def _state():
    return common.read(common.home() / RECORD) or {}
