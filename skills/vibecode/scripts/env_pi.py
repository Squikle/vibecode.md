"""`deploy.py --env pi`: a project set up for the Pi coding agent (`pi`) as well as OpenCode.

Every OpenCode file comes as before; the answers' "ENV": "pi" (kept in the record, so an upgrade renders them too)
turns on the template group `pi` (`.pi/AGENTS.md`, `.pi/extensions/`, `docs/workflow/pi.md`), and `deploy_pi` then
runs `roles.py gen` in the target, which writes `.pi/prompts/` and `.pi/settings.json` from the registry
(tools/work/roles_pi.py). Where each OpenCode file is in pi, and what pi cannot do: docs/workflow/pi.md.
"""
import pathlib
import re
import subprocess
import sys

SETUP = (".pi/prompts/vibecode.md", ".pi/extensions/vibecode-setup/")  # kit_install.pi_setup's files


def setup_on(target: pathlib.Path) -> bool:
    """The `vibecode` CLI's pi setup chat runs this deploy (kit_install.pi_setup's files are there)."""
    return any((target / s).exists() for s in SETUP)


def exclude_setup(target: pathlib.Path) -> str:
    """The pi setup's own files into git's exclude file once a repository is there, so the first commit and
    `git status` leave them out: the setup deletes them when it hands off (skills/vibecode/pi-setup/index.ts)."""
    if not setup_on(target):
        return ""
    r = subprocess.run(["git", "-C", str(target), "rev-parse", "--show-toplevel", "--git-path", "info/exclude"],
                       capture_output=True, text=True)
    if r.returncode:
        return f"not excluded (no repository: {(r.stderr or r.stdout).strip()[-120:]})"
    top, path = r.stdout.strip().splitlines()[:2]
    exclude = pathlib.Path(path) if pathlib.Path(path).is_absolute() else target / path
    rel = pathlib.Path(target).resolve().relative_to(pathlib.Path(top).resolve()).as_posix()
    want = ["/" + (f"{rel}/" if rel != "." else "") + s for s in SETUP]
    have = exclude.read_text(encoding="utf-8").splitlines() if exclude.is_file() else []
    new = [w for w in want if w not in have]
    if new:
        exclude.parent.mkdir(parents=True, exist_ok=True)
        exclude.write_text("\n".join(have + new) + "\n", encoding="utf-8", newline="\n")
    return "the setup's own files are in git's exclude file: " + ", ".join(want)


def deploy_pi(target: pathlib.Path) -> tuple:
    """`roles.py gen` in the target once the group `pi` is there: ({path: text} it wrote under `.pi/`, its one line)."""
    r = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(target / "tools/work/roles.py"), "gen"],
                       cwd=target, capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        return {}, f"roles.py gen failed ({(r.stderr or r.stdout).strip()[-200:]}): run it in {target}"
    wrote = sorted({p for p in re.findall(r"^wrote (\S+)$", r.stdout, re.M) if p.startswith(".pi/")})
    hop = "/coordinator"  # pi's owner chat is the coordinator's, solo too (vibecode_cli.hop)
    return ({p: (target / p).read_text(encoding="utf-8") for p in wrote},
            f"{len(wrote)} files under .pi/ (roles.py gen: a prompt per OpenCode command, the model); start pi here:"
            f" `pi \"{hop}\"` (trust the folder once, or `--approve`); what pi lacks: docs/workflow/pi.md")
