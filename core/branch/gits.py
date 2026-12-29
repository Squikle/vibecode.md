"""Whether a lock file is held or left behind. A git that is killed leaves its `.lock` files, and nothing in them says so.

Their age does not either: a git may be slow, and a clock may jump. So it is asked who lives. Only the git that made a lock
holds it, so once every git that lived when the lock was already there has ended, nobody does.

A git in a container, in WSL or on another machine is on no list. So the caller names the locks that the kit's own git
made, by what they hold or by what stands beside them. Any other one goes only once it has stood unchanged for `OLD_S`."""
import os
import re
import sys
import time

import common
from branch import half

OLD_S = 600  # over before the coordinator is told of a merge that waits (`tick/facts.py`, `HELD_S`)
LOOK_S = 300  # so much one look counts at most: a clock may jump, and a machine may sleep
LOCK = re.compile(r"(worktrees/[^/]+/)?(index|HEAD|ORIG_HEAD|packed-refs)\.lock|packed-refs\.new|refs/.+\.lock")
WAIT_S = 5  # so long a call waits, from its first look on, for them to end by themselves
PAUSE_S = 1  # between two looks: a program with a git of its own inside holds a lock for less
STANDS = re.compile(r'^("[^"]*"|\S+)( -c \S+| --no-\S+)* +(fsmonitor--daemon|credential-cache--daemon|cat-file|daemon)\b')
SHELL = re.compile(r"-?(\S*/)?(ba|z|da|k|fi|c|tc)?sh(\s|$)")  # it holds no lock itself, whatever its line says: a git it started has a row of its own
ROWS = ("Get-CimInstance Win32_Process -Filter \"Name='git.exe' OR Name='git-receive-pack.exe'\" -ErrorAction Stop | "
        "ForEach-Object { \"$($_.ProcessId) - $($_.CommandLine -replace '\\s+', ' ')\" }")


def past(locks, marks=(), where="", others=(), blind=False) -> bool:
    """Ends once no git lives whose command line holds one of `marks`, and none of the files `locks()` is there. Those that
    are left behind it removes, in that order, and those of `others` that are old. False: there was nothing to wait for or
    to remove. `blind`: also where nobody can be asked who lives."""
    found, seen, waited, end, old = {}, set(), False, None, _old(others)
    while True:
        here = {x: mark for x in locks() if (mark := which(x))}  # before the look at who lives
        here |= {x: mark for x, mark in old.items() if which(x) == mark}
        if not here and not marks:
            return waited
        lives = living(here, blind=blind)
        end = end or time.monotonic() + WAIT_S  # not before: the first list of a machine that has just started takes long
        ours = {pid for pid, line in lives.items() if any(x in line for x in marks)}
        if not here and not ours:
            return waited
        if ours or here != found:
            found, seen = here, set(lives)
        else:
            seen &= set(lives)
            if not seen:
                break
        if time.monotonic() >= end and (ours or seen or waited):  # with nobody seen there is a second look
            _refuse(where, here, ours, seen)
        waited = True
        time.sleep(PAUSE_S)
    for x, mark in found.items():
        try:
            if which(x) == mark:
                x.unlink(missing_ok=True)
                if x in old:
                    print(f"kit: removed {_name(x)}: it had stood there for {OLD_S // 60} minutes", file=sys.stderr)
                    if mark[2] and x == half.own_git() / "index.lock":  # that commit still lands, and leaves the index old
                        print("kit: if a commit was open there: once it has ended, and before the next one, run "
                              f'git -C "{common.main_checkout().as_posix()}" reset -q', file=sys.stderr)
        except OSError as e:
            common.refuse(f"a killed git left {x}, and it cannot be removed: {e.strerror}", "end what holds it if you started it, else tell the owner", 3)
    return True


def _old(locks) -> dict:
    """{lock: which file it is} of those that were the very same at each look for `OLD_S`. The looks are noted."""
    here = {x: mark for x in locks if (mark := which(x))}
    if not here:
        return {}
    file, now, out = common.work() / "kit" / "locks.json", time.time(), {}
    note = {x: was for x, was in (common.read(file) or {}).items() if os.path.lexists(x)}
    for x, mark in here.items():
        was = note.get(str(x))
        s = was["s"] + min(max(now - was["at"], 0), LOOK_S) if was and was["mark"] == list(mark) else 0
        note[str(x)] = {"mark": mark, "s": s, "at": now}
        if s >= OLD_S:
            out[x] = mark
    common.write(file, note)
    return out


def _name(lock) -> str:
    return os.path.relpath(lock, half.shares()).replace(os.sep, "/")


def way(locks) -> str:
    """What helps when they stay. That is a look at them too."""
    _old(locks)
    ask = (", first ask the owner whether a commit message is open in the main checkout, also in a container or in WSL: the next commit "
           "would undo that one. If none is") if any(x.name == "index.lock" for x in locks) else ""
    return f"If that lasts over {OLD_S // 60} minutes{ask}: the coordinator runs kit drop --lock {' '.join(map(_name, locks))}"


def unlock(names: list[str]) -> None:
    """`kit drop --lock`, under `lock("merge")`: the coordinator's way past a lock that stands for good."""
    if odd := [x for x in names if not LOCK.fullmatch(x) or re.search(r"\.\.|[\\:\s]", x)]:  # git has none such
        common.refuse(f"{', '.join(odd)}: no lock of git's", "the names as kit merge says them")
    locks = [half.shares() / x for x in names]
    if not any(map(which, locks)):
        print(f"kit: {', '.join(names)}: not there any more", file=sys.stderr)
    past(list, where=common.main_checkout(), others=locks, blind=True)
    if left := [_name(x) for x in locks if which(x)]:
        common.refuse(f"{', '.join(left)}: not looked at for {OLD_S // 60} minutes yet, or changed since, so a git may be at work",
                      "run this again later", 3)


def living(locks=(), blind=False) -> dict[int, str]:
    """{process id: command line} of each git that may hold a lock. To get no answer is a refusal, not a "none"."""
    try:
        done = common.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ROWS] if common.WIN else
                          ["ps", "-A", "-ww", "-o", "pid=,stat=,args="], 60)
        why = (done.stderr.strip().splitlines() or [f"exit {done.returncode}"])[0] if done.returncode else ""
    except OSError as e:  # there is no `ps`
        why = e.strerror or str(e)
    if why and blind:
        return {}
    if why:
        common.refuse(f"the running programs cannot be listed ({why}), so nobody knows whether a git is at work"
                      + (f". {way(locks)}" if locks else ""), "run this again", 3)
    rows = (x.split(None, 2) for x in done.stdout.splitlines())
    return {int(x[0]): x[2] if len(x) > 2 else "" for x in rows if len(x) > 1 and x[0].isdigit() and _git(x)}


def _git(row: list[str]) -> bool:
    line = row[2] if len(row) > 2 else ""
    if STANDS.match(line):  # it reads, or serves others, for as long as an editor is open
        return False
    return common.WIN or row[1][0] != "Z" and not SHELL.match(line) and bool(re.search(r"(^|[/(\[])git(-receive-pack)?([)\]\s]|$)", line))


def which(path):
    """Which file it is; None: there is none."""
    try:
        found = os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as e:
        common.refuse(f"{path} cannot be read: {e.strerror}", "end what holds it if you started it, else tell the owner", 3)
    return found.st_ino, found.st_mtime_ns, found.st_size


def _refuse(where, here, ours, seen) -> None:
    pids = sorted(ours or seen)
    some = f"process {', '.join(map(str, pids[:5]))}" + (f" and {len(pids) - 5} more" if len(pids) > 5 else "")
    if ours:
        common.refuse(f"a cut-off merge into {where} may still finish: its git is at work ({some}). It goes on by itself once "
                      f"that has ended. If it hangs: {'; '.join(f'kill {x}' for x in pids)}", "run this again then", 3)
    if not seen:
        common.refuse(f"a git is at work in {where}: its locks there are new at each look", "run this again", 3)
    common.refuse(f"a git is at work in {where}, or a killed one left {len(here)} lock{'s' * (len(here) > 1)} there: a git that "
                  f"may hold them still runs ({some}). It goes on by itself once that has ended. If it hangs, and is nobody's own work: "
                  f"{'; '.join(f'kill {x}' for x in pids[:5])}", "run this again then", 3)
