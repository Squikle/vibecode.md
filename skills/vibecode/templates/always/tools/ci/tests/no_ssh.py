"""No gate test reaches another machine: `hosts.carrier` builds a real `ssh`, and a test that forgets to stand it in
(`hosts.carrier = lambda host: [SH, "-c"]`) would run it. Imported by each root test file (`test_gate.py`,
`test_hosts.py`, `test_lock.py`, `test_push_lts.py`; the rest import `test_gate`), it fails closed:

- an audit hook refuses (PermissionError) a process that runs ssh, scp, sftp or rsync, as is or as a command of
  `sh -c`, `bash -c`, `cmd /c` or `pwsh -c`; a program under the temp folder is a test's own stand-in;
- git's own ssh (a push or fetch to `host:path` or `ssh://`) runs no audit event in this process, and Git for Windows
  finds its ssh past any PATH shim, so the environment sets `protocol.ssh.allow=never` and `GIT_SSH_COMMAND=false`.

Its tests: `test_no_ssh.py`. Stdlib only."""
import os
import re
import shlex
import sys
import tempfile
from pathlib import Path

REMOTE = {"ssh", "scp", "sftp", "rsync"}
WRAPS = {"sh": ("-c",), "bash": ("-c",), "cmd": ("/c", "/k"), "pwsh": ("-c", "-command"),
         "powershell": ("-c", "-command")}
SEGMENT = re.compile(r"&&|\|\||[;|&\n]")
NO_GIT_SSH = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "protocol.ssh.allow", "GIT_CONFIG_VALUE_0": "never",
              "GIT_SSH_COMMAND": "false"}
TEMP = Path(tempfile.gettempdir()).resolve()


def words(cmd) -> list[str]:
    """`cmd` as words: an argv list as is, a command line (Windows' one string, `os.system`'s) split, quotes off."""
    if not isinstance(cmd, (str, bytes)):
        return [os.fsdecode(a) for a in cmd or ()]
    try:
        return shlex.split(os.fsdecode(cmd), posix=True)
    except ValueError:
        return os.fsdecode(cmd).split()


def stem(word: str) -> str:
    """`C:\\Windows\\System32\\OpenSSH\\ssh.exe`, `/usr/bin/ssh`, `ssh.cmd` -> `ssh`, on either OS."""
    name = re.split(r"[\\/]", word)[-1].lower()
    return name.rsplit(".", 1)[0] if name.endswith((".exe", ".cmd", ".bat", ".com")) else name


def stand_in(word: str) -> bool:  # absolute only: a relative one resolves by the working folder, in a test the temp one
    return os.path.isabs(word) and Path(word).resolve().is_relative_to(TEMP)


def reach(argv: list[str]) -> str | None:
    """The command line when it reaches another machine; else None."""
    if not argv:
        return None
    first = stem(argv[0])
    if first in REMOTE and not stand_in(argv[0]):
        return " ".join(argv)
    if first in WRAPS and len(argv) > 2 and argv[1].lower() in WRAPS[first]:
        for part in SEGMENT.split(" ".join(argv[2:])):
            if (inner := words(part)) and reach(inner):
                return " ".join(argv)
    return None


def hook(event: str, args: tuple) -> None:
    if event == "subprocess.Popen":
        argv = words(args[1]) if args[1] else words([args[0]])
        argv = [os.fsdecode(args[0])] + argv[1:] if args[0] and argv else argv
    elif event == "os.system":
        argv = ["sh", "-c", os.fsdecode(args[0])]
    else:
        return
    if why := reach(argv):
        raise PermissionError(f"no_ssh: a test reached for another machine: {why}")


os.environ.update(NO_GIT_SSH)
if not getattr(sys, "_no_ssh_hook", False):  # one hook per process, however many files import this
    sys.addaudithook(hook)
    sys._no_ssh_hook = True
