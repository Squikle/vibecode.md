"""Other machines a gate runs parts on (`REFERENCE.md`, "Hosts"): `hosts` in `.git/vibecode/machine.json`, each
`{"name", "ssh", "folder", "os"}`; a part in `ci.json` with `"host": "<name>"` runs there. Per run the sha's tree goes
over ssh (`git archive`, nothing to fetch or push), the part's `cmd` runs in `<folder>/runs/<sha8>-<part>`, and its
JUnit comes back into the export, read like a local part's. The host side is `HOST`, a sh script sent each time:
nothing is installed there. A missing or unreachable host refuses with its fix: a host's part never runs here instead.

    kit gate hosts    each host reached (`HOST <name> ok ...`), or its refusal and fix; exit 1 on one

An old single `remote` reads as a host too (its `repo` is the folder) for `kit gate hosts`; its parts keep today's push
and worktree. Why (the source project): a second machine ran a share of the suite, and a part that silently ran on the
first one instead hid that the second one had broken."""
import io
import re
import shlex
import subprocess
import tarfile
from pathlib import Path, PurePosixPath

import gate_core as core

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")  # a part's name and a path's: no space, no slash
SSH = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._@:-]*")  # an ssh target: never a leading `-` (an option)
LOOK_S = 60  # `look`, `fetch` and `clean`: a host that answers takes seconds
FIX = ("`ssh {ssh} true` must work with no prompt (its key in the ssh agent, the host in ~/.ssh/config), or drop "
       "the host's parts with --no-remote")
WHERE = "the owner, or their `build` chat when they ask there, adds it to `hosts` in " + core.PLACE + ": {\"name\": \"<name>\", \"ssh\": \"<ssh target>\", \"folder\": " \
        "\"<folder under its home>\", \"os\": \"linux|darwin|..\"}"


# The gate's side on a host, sent as `sh -c` with each call: nothing is installed there. Any POSIX sh with tar, find
# and df (Linux, macOS, the BSDs). Every run lives in <folder>/runs/<run>; nothing else of the host's is touched.
#   look  <folder>                one line per fact: os=, system=, free_kb=, missing= (a tool the gate needs)
#   begin <folder> <run>          the sha's tree, a tar on stdin, into <folder>/runs/<run>; runs over a day old go first
#   fetch <folder> <run> <glob>   a tar of the run's files matching <glob> (its JUnit) on stdout
#   clean <folder> <run>          the run's folder removed
HOST = '''set -eu
verb=${1:-} folder=${2:-} run=${3:-}
case $folder in
  ''|/|.|..|~*|*/..|../*|*/../*|*' '*) echo "gate-host: refused folder '$folder'" >&2; exit 2 ;;
esac
if [ "$verb" != look ]; then
  case $run in
    ''|.*|*/*|*' '*) echo "gate-host: refused run '$run'" >&2; exit 2 ;;
  esac
fi
here=$folder/runs/$run
case $verb in
  look)
    mkdir -p "$folder"
    echo "os=$(uname -s)"
    echo "system=$(uname -srmn)"
    echo "free_kb=$(df -Pk "$folder" | awk 'NR == 2 { print $4 }')"
    for tool in tar find df; do
      command -v "$tool" >/dev/null 2>&1 || echo "missing=$tool"
    done ;;
  begin)
    mkdir -p "$folder/runs"
    find "$folder/runs" -mindepth 1 -maxdepth 1 -mtime +0 -exec rm -rf {} + 2>/dev/null || true
    rm -rf "$here"
    mkdir "$here"
    tar -xf - -C "$here" ;;
  fetch)
    cd "$here"
    found=""
    for f in ${4:-}; do
      [ -f "$f" ] && found="$found $f"
    done
    [ -n "$found" ] || { echo "gate-host: no file matches ${4:-}" >&2; exit 3; }
    # shellcheck disable=SC2086 # each name is one word: the glob's own matches
    tar -cf - $found ;;
  clean)
    rm -rf "$here" ;;
  *)
    echo "gate-host: usage: look|begin|fetch|clean <folder> [<run>] [<glob>]" >&2; exit 2 ;;
esac
'''


class Refused(Exception):
    """A host the gate cannot use: its message says why and the fix."""


def checked(h: dict, seen: set[str]) -> dict:
    """A host entry with `os` lowercased; refuses one the gate would misuse: no or a duplicate name, an ssh target that
    could be read as an option, a folder outside its own (empty, `/`, `..`, `~`: relative to the home or absolute)."""
    name, ssh, folder = h.get("name"), str(h.get("ssh") or ""), str(h.get("folder") or "")
    parts = PurePosixPath(folder).parts
    why = ("no name" if not isinstance(name, str) else f"name {name!r} twice" if name in seen
           else f"name {name!r}" if not NAME.fullmatch(name) else f"ssh {ssh!r}" if not SSH.fullmatch(ssh)
           else f"folder {folder!r}" if not parts or parts == ("/",) or ".." in parts or folder.startswith("~")
           or " " in folder else "no os" if not h.get("os") else "")
    if why:
        raise Refused(f"hosts: a host with {why}: {WHERE}")
    seen.add(name)
    return {**h, "os": str(h["os"]).lower()}


def hosts(config: dict) -> list[dict]:
    """The config's hosts in its order; an old `remote` (`ssh`, `repo`) as one more, named by its `name`."""
    given = list(config.get("hosts") or [])
    r = config.get("remote")
    if r and not any(h.get("name") == r.get("name") for h in given):
        given.append({"name": r.get("name") or "remote", "ssh": r.get("ssh"), "folder": r.get("repo") or ".",
                      "os": r.get("os") or "?", "old": True})
    seen: set[str] = set()
    return [checked(h, seen) for h in given]


def named(config: dict, name: str) -> dict:
    found = next((h for h in hosts(config) if h["name"] == name), None)
    if not found:
        have = ", ".join(h["name"] for h in hosts(config)) or "none"
        raise Refused(f"host {name!r} is not in hosts (hosts: {have}): {WHERE.replace('<name>', name)}")
    return found


def has(part: dict, config: dict) -> bool:
    """Whether this machine's config names each other machine that the part runs on."""
    try:
        for name in [*(part.get("split") or []), *([part["host"]] if part.get("host") else [])]:
            named(config, name)
    except Refused:
        return False
    return not part.get("remote") or bool(config.get("remote"))


def resolve(parts: list[dict], config: dict, skipped: list[dict]) -> None:
    """The plan's parts with a `host`: off with `--no-remote` (a `skipped` line), else marked `remote` so every rule
    of a remote part holds (no stop cap, no base check); a host the config lacks refuses the plan."""
    for p in [p for p in parts if p.get("host")]:
        if config.get("no_remote"):
            parts.remove(p)
            skipped.append({"name": p["name"], "off": True, "reason": "--no-remote"})
            continue
        try:
            named(config, p["host"])
        except Refused as e:
            raise SystemExit(f"part {p['name']}: {e}; or run with --no-remote") from None
        p["remote"] = True


def run_of(sha: str, part: dict) -> str:
    """Its folder on the host. `run`: an `--only` run beside the whole gate of one sha has its own (`gate.do_run`)."""
    return f"{sha[:8]}-{part['name']}{part.get('run', '')}"


def carrier(host: dict) -> list[str]:
    """The argv that runs one shell command on the host: ssh, bounded by `core.SSH_OPTS` (the tests' own: a local
    `sh -c`)."""
    return ["ssh", *core.SSH_OPTS, host["ssh"]]


def ssh(host: dict, verb: str, *args: str) -> list[str]:
    """The argv that runs `HOST <verb> <folder> <args>` on the host, as `sh -c`."""
    words = ["sh", "-c", HOST, "gate-host", verb, host["folder"], *args]
    return [*carrier(host), " ".join(shlex.quote(w) for w in words)]


def remote_cmd(host: dict, sha: str, part: dict, cmd: str) -> list[str]:
    """The part's command on the host, in its run's folder (`core.command`)."""
    here = f"{host['folder']}/runs/{run_of(sha, part)}"
    return [*carrier(host), f"cd {shlex.quote(here)} && {{ {cmd}; }}"]


def said(host: dict, rc: int, err: bytes | str) -> str:
    text = core.hide(err.decode("utf-8", "replace") if isinstance(err, bytes) else err or "").strip().splitlines()
    last = text[-1][:150] if text else f"exit {rc}"
    if rc == 255:  # ssh's own failure: no connection, no key, the host's name unknown
        return f"host {host['name']} unreachable ({host['ssh']}): {last}; fix: {FIX.format(ssh=host['ssh'])}"
    return f"host {host['name']}: {last}"


def send(host: dict, sha: str, part: dict, cwd: str) -> str:
    """The sha's tree into the run's folder on the host; "" when it landed, else why (`said`)."""
    tar = subprocess.Popen(["git", "archive", "--format=tar", sha], cwd=cwd, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL)
    try:
        got = subprocess.run(ssh(host, "begin", run_of(sha, part)), stdin=tar.stdout, capture_output=True,
                             timeout=core.GIT_NET_S)
    except subprocess.TimeoutExpired:
        tar.kill()
        return f"host {host['name']}: sending the tree took over {core.GIT_NET_S // 60} min"
    finally:
        tar.stdout.close()
        tar.wait()
    if got.returncode != 0:
        return said(host, got.returncode, got.stderr)
    return "" if tar.returncode == 0 else f"git archive {sha[:8]} failed here (exit {tar.returncode})"


def unpack(data: bytes, tree: Path) -> list[str]:
    """The files of a fetched tar written under `tree`: regular files only, never a path out of it."""
    out = []
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        for m in tar.getmembers():
            rel = PurePosixPath(m.name)
            if not m.isfile() or rel.is_absolute() or ".." in rel.parts:
                continue
            dest = tree.joinpath(*rel.parts)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(tar.extractfile(m).read())
            out.append(rel.as_posix())
    return out


def landed(tree: Path, sha: str, part: dict) -> Path:
    """Where a host part's JUnit lands in the export: its own folder, so a local part of the same `junit` path
    running beside it never reads or removes it."""
    return tree / ".work" / "hosts" / run_of(sha, part)


def fetch(host: dict, sha: str, part: dict, tree: Path) -> str:
    """The run's JUnit (`junit`, a sh glob there) under `landed`, at its own paths; "" when it came, else why."""
    try:
        got = subprocess.run(ssh(host, "fetch", run_of(sha, part), part["junit"]), capture_output=True, timeout=LOOK_S)
    except subprocess.TimeoutExpired:
        return f"host {host['name']}: fetching {part['junit']} took over {LOOK_S} s"
    if got.returncode != 0:
        return said(host, got.returncode, got.stderr)
    try:
        came = unpack(got.stdout, landed(tree, sha, part))
        return "" if came else f"host {host['name']}: no file of {part['junit']} came back"
    except (tarfile.TarError, OSError) as e:
        return f"host {host['name']}: its JUnit tar: {e}"


def after(host: dict, sha: str, part: dict, tree: Path, rc: int) -> str:
    """After one run of the part on the host: "" when its JUnit came back (or it has none), else why (unreachable:
    ssh's exit 255, or the fetch's own failure)."""
    if rc == 255:
        return said(host, rc, "the run's ssh failed")
    return fetch(host, sha, part, tree) if part.get("junit") else ""


def clean(host: dict, sha: str, part: dict) -> None:
    """The run's folder removed on the host; a failure is left to `begin`'s sweep (runs over a day old)."""
    try:
        subprocess.run(ssh(host, "clean", run_of(sha, part)), capture_output=True, timeout=LOOK_S)
    except subprocess.TimeoutExpired:
        pass


def system(host: dict) -> str:
    """The host's own name, system, release and processor, as it says them now: an entry in `hosts` may lead to another
    machine since yesterday. "" when it does not say."""
    try:
        got = subprocess.run(ssh(host, "look"), capture_output=True, text=True, errors="replace", timeout=LOOK_S)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    said = [line.partition("=")[2].strip() for line in got.stdout.splitlines() if line.startswith("system=")]
    return said[0] if said and got.returncode == 0 else ""


def look(host: dict, run=subprocess.run) -> str:
    """`HOST <name> ok ...` when the host answers with what the gate needs and the `os` its entry says, else its
    refusal with the fix."""
    head = f"HOST {host['name']} {host['ssh']}:{host['folder']}"
    try:
        got = run(ssh(host, "look"), capture_output=True, text=True, errors="replace", timeout=LOOK_S)
    except subprocess.TimeoutExpired:
        return f"{head} UNREACHABLE: no answer in {LOOK_S} s; fix: {FIX.format(ssh=host['ssh'])}"
    if got.returncode != 0:
        word = "UNREACHABLE" if got.returncode == 255 else "REFUSED"
        return f"{head} {word}: {said(host, got.returncode, got.stderr)}"
    pairs = [line.split("=", 1) for line in got.stdout.splitlines() if "=" in line]
    facts, seen = dict(pairs), dict(pairs).get("os", "?").lower()
    if missing := [v for k, v in pairs if k == "missing"]:
        return f"{head} REFUSED: no {', '.join(missing)} there; fix: ask the owner to install it on the host; do it yourself only where `kit status` says that you may set that machine up"
    if host["os"] not in ("?", seen):
        return f"{head} REFUSED: its entry says os {host['os']!r}, the host says {seen!r}; fix: its `os` in hosts"
    free = int(facts.get("free_kb") or 0) // (1024 * 1024)
    return f"{head} ok ({seen}, {free} GB free)"


def check(config: dict, run=subprocess.run) -> tuple[list[str], int]:
    """`kit gate hosts`: each host's `look`, and each `ci.json` part whose host is missing; exit 1 on any refusal."""
    try:
        listed = hosts(config)
    except Refused as e:
        return [f"HOSTS REFUSED: {e}"], 1
    names = {h["name"] for h in listed}
    lines = [f"PART {p['name']} REFUSED: host {p['host']!r} is not in hosts; fix: "
             f"{WHERE.replace('<name>', p['host'])}" for p in config.get("parts", []) if p.get("host")
             and p["host"] not in names]
    lines += [look(h, run) for h in listed]
    if not lines:
        return [f"HOSTS none: no part runs on another machine (`hosts` in {core.PLACE}, `host` on a part)"], 0
    return lines, int(any(" ok " not in f"{line} " for line in lines))
