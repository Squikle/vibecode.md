"""The kit into OpenCode's config folder: `deploy.py --install` (this skill and its command) and `--global` (the opt-in
plugins and scripts). deploy.py's docstring has both usages; deploy.py dispatches here before any deploy.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import importlib.util, json, os, pathlib, re, shutil, subprocess

base = pathlib.Path(__file__).resolve().parent.parent / "templates"
FIRST_VERSION = "2.1.0"  # the first version with a VERSION file: an installed copy without one is older
MIN_OPENCODE = "2.4.1"  # the first with `opencode api` and experimental.automation.create; README Install names it
UPDATE_OPENCODE = "curl -fsSL https://opencode.ai/v2/install | bash"  # OpenCode's README, its installer


def tools_module(name: str):
    """A module of the tools a deploy writes (templates/always/tools/work), loaded from this kit."""
    spec = importlib.util.spec_from_file_location(name, base / "always" / "tools" / "work" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def too_old(exe: str):
    """None when `exe --version` is MIN_OPENCODE or later (its first three numbers: `v2.4.1`, `2.5.0-beta.1`), else
    the line that stops: the version found or `unreadable`, the minimum, the update command. The deployed
    `tools/jobs/jobs.py` holds a copy (it cannot import this); scripts/tests/test_opencode_min.py keeps them equal."""
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                             timeout=30)
        found = re.search(r"(\d+)\.(\d+)\.(\d+)", out.stdout) if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        found = None
    if found and tuple(map(int, found.groups())) >= tuple(map(int, MIN_OPENCODE.split("."))):
        return None
    return (f"found OpenCode {found.group(0) if found else 'unreadable'}, the kit needs {MIN_OPENCODE} or later;"
            f" update it: {UPDATE_OPENCODE}")


def config_home() -> pathlib.Path:
    return pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or pathlib.Path.home() / ".config") / "opencode"


def real_home() -> pathlib.Path:
    """The account's own profile folder, from the OS, never from HOME or USERPROFILE (a test sets those)."""
    if os.name == "nt":
        import ctypes
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x28, None, 0, buf) == 0:  # CSIDL_PROFILE
            return pathlib.Path(buf.value)
        return pathlib.Path.home()
    import pwd
    return pathlib.Path(pwd.getpwuid(os.getuid()).pw_dir)


def in_real_config(home: pathlib.Path) -> bool:
    """True when `home` is under the account's own `.config`: lesson 677 (2026-12-09), a reviewer's isolated run set
    only XDG_DATA_HOME, and `--global` wrote `tui-plugins/ctxpick` into the owner's real config."""
    real = os.path.normcase(str((real_home() / ".config").resolve()))
    return os.path.normcase(str(home.resolve())).startswith(real + os.sep) or os.path.normcase(str(home.resolve())) == real


def version_of(skill: pathlib.Path) -> str:
    v = skill / "VERSION"
    return v.read_text(encoding="utf-8").strip() if v.is_file() else f"before {FIRST_VERSION}"


ENVS = ("opencode", "claude", "pi")  # deploy.py's
PI_SETUP = base.parent / "pi-setup"  # the setup chat in pi: its prompt and extension (pi-setup/index.ts says how)


def pi_setup(folder: pathlib.Path) -> list:
    """The setup chat in pi, in a `folder` with no kit: `.pi/prompts/vibecode.md` (the skill's path filled) and
    `.pi/extensions/vibecode-setup/` (index.ts and the kit's claude-sub.ts). Returns the files written."""
    if (folder / "tools/work/kit.json").is_file() or (folder / "tools/work/roles.json").is_file():
        return []
    ext = folder / ".pi" / "extensions" / "vibecode-setup"
    out = {folder / ".pi" / "prompts" / "vibecode.md":
           (PI_SETUP / "vibecode.md").read_text(encoding="utf-8").replace("{{SKILL}}", base.parent.as_posix()),
           ext / "index.ts": (PI_SETUP / "index.ts").read_text(encoding="utf-8"),
           ext / "claude-sub.ts": (base / "pi" / "dot-pi" / "extensions" / "claude-sub.ts").read_text(encoding="utf-8")}
    for path, text in out.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    return [p.relative_to(folder).as_posix() for p in out]


def install(args: list) -> int:
    """Copies this skill and its command into the OpenCode config folder; makes the project folder, empty. `--env pi`:
    no OpenCode copy; the project folder gets the setup chat in pi (pi_setup). `--env claude`: as OpenCode."""
    upgrade = "--upgrade" in args
    env = args[args.index("--env") + 1] if "--env" in args and args.index("--env") + 1 < len(args) else ""
    rest = [x for x in args if x != "--upgrade"]
    rest = [x for i, x in enumerate(rest) if x != "--env" and (i == 0 or rest[i - 1] != "--env")]
    if len(rest) > 1 or any(x.startswith("-") for x in rest) or ("--env" in args and env not in ENVS):
        print("usage: deploy.py --install [--upgrade] [<project folder>] [--env opencode|claude|pi]", file=sys.stderr)
        return 2
    if env == "pi":
        if not rest:
            print("usage: deploy.py --install <project folder> --env pi", file=sys.stderr)
            return 2
        p = pathlib.Path(rest[0]).expanduser().resolve()
        p.mkdir(parents=True, exist_ok=True)
        wrote = pi_setup(p)
        print(f"pi setup in {p.as_posix()}: " + (", ".join(wrote) if wrote else "none, the kit is there"))
        return 0
    oc_cli = tools_module("oc_cli")  # refused when of another major line than the server
    exe = oc_cli.which()  # none: the README's block names it missing before this runs
    line = exe and too_old(exe)
    if line:
        print(f"install: {line}", file=sys.stderr)
        return 1
    kit, home = base.parent, config_home()
    skill, cmd = home / "skills" / "vibecode", home / "commands" / "vibecode.md"
    new, old = version_of(kit), version_of(skill) if skill.exists() else None
    print(f"OpenCode config folder: {home.as_posix()}")
    if upgrade and kit.resolve() == skill.resolve():  # rmtree below would delete the source it copies from
        print("this is the installed copy itself: run it from a clone (the README's block), nothing changed",
              file=sys.stderr)
        return 2
    if (skill.exists() or cmd.exists()) and not upgrade:
        print(f"a copy is there already: installed {old or 'a command alone'}, this one {new}; nothing changed"
              " (ask the owner, then rerun with --upgrade to replace it)")
    else:
        if skill.exists():
            shutil.rmtree(skill)  # whole: a file the new version dropped would still be deployed
        shutil.copytree(kit, skill, ignore=shutil.ignore_patterns("__pycache__"))
        cmd.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(kit.parents[1] / "commands" / "vibecode.md", cmd)
        print(f"replaced the skill ({old}) with {new} in {skill.as_posix()}" if old
              else f"copied the skill ({new}) to {skill.as_posix()}")
        print(f"copied the command to {cmd.as_posix()}")
    if rest:
        p = pathlib.Path(rest[0]).expanduser().resolve()
        if p.exists():
            held = p.is_dir() and any(p.iterdir())
            print(f"the project folder {p.as_posix()} is there already: left as it is"
                  + ("; it holds files, so /vibecode asks before deploying around them" if held else ""))
        else:
            p.mkdir(parents=True)
            print(f"made the project folder {p.as_posix()}: empty until /vibecode")
    return 0


def install_global(args: list) -> int:
    if any(x not in ("--force", "--real-home") for x in args) or len(set(args)) != len(args):
        print("usage: deploy.py --global [--force] [--real-home]", file=sys.stderr)
        return 2
    force, kit, home = "--force" in args, base / "opencode-global", config_home()
    if in_real_config(home) and "--real-home" not in args:
        print(f"refused: {home.as_posix()} is your account's own OpenCode config; a test or a trial sets"
              " XDG_CONFIG_HOME (or HOME and USERPROFILE) to a scratch folder. Installing for real: add --real-home",
              file=sys.stderr)
        return 2
    done, kept, tui = [], [], []
    for sub in ("agents", "plugins", "tui-plugins", "scripts"):
        for src in sorted((kit / sub).iterdir()) if (kit / sub).is_dir() else []:
            dst = home / sub / src.name
            if sub == "tui-plugins":
                tui.append(dst.as_posix())
            if dst.exists() and not force:
                kept.append(f"{sub}/{src.name}")
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.is_dir():
                shutil.copytree(src, dst, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
            else:
                shutil.copy2(src, dst)
            done.append(f"{sub}/{src.name}")
    print(f"OpenCode config folder: {home}")
    print(f"copied {len(done)}: {', '.join(done) or '-'}")
    if kept:
        print(f"kept (already there; --force overwrites) {len(kept)}: {', '.join(kept)}")
    if tui:
        print("\nTUI plugins: add to \"plugins\" in " + (home / "cli.json").as_posix() + " (deploy never edits it):")
        print("  \"plugins\": [" + ", ".join(json.dumps(t) for t in tui) + "]")
        print("then restart the TUI. ctxpick's CLI (bin/) needs node >= 23.6.")
    if (kit / "agents" / "coordinator.md").is_file():
        print("\ncoordinator: an agent in every folder (Tab); default_agent is left as it is.")
        print("  A project's own .opencode/agents/coordinator.md replaces it there.")
    print("\nprompt-polish: set POLISH_MODEL and ONLY_PROVIDERS at the top of plugins/prompt-polish/index.js.")
    print("rtk (not vendored): install rtk, then `rtk init -g --opencode`.")
    if (kit / "plugins" / "pacer").is_dir():
        print("pacer: no cli.json line (its TUI files load from beside index.js); restart OpenCode, then the TUI.")
        print("  Everything is off until `/pacer`. Needs python (python3 off Windows; $PACER_PYTHON overrides).")
        print("  How it works: " + (kit / "pacer.md").as_posix())
    if (kit / "plugins" / "news").is_dir():
        print("todo (news): no cli.json line; restart OpenCode, then the TUI. `/todo` opens the list of 📌 lines.")
        print("  How it works: " + (kit / "README.md").as_posix() + " (section: todo)")
    if (kit / "scripts" / "metrics").is_dir():
        print("metrics: a no-model shell automation every 10 min runs scripts/metrics/metrics.py (0 tokens).")
        print("  How it works: " + (kit / "README.md").as_posix() + " (section: metrics)")
    print("\nMerge by hand into " + (home / "opencode.jsonc").as_posix() + " (deploy never edits it):\n")
    print((kit / "opencode.snippet.jsonc").read_text(encoding="utf-8"))
    return 0
