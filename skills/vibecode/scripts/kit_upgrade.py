"""Render the templates for a project, and upgrade a deployed project to this kit (deploy.py upgrade | status).

Usage: python3 -I -X utf8 deploy.py upgrade <folder> [<answers.json>] [--take-kit] [--keep-mine] [--apply]
       python3 -I -X utf8 deploy.py status <folder> [<answers.json>]
- <folder>: the project's root (or its `.vibecode/<part>`), where deploy.py wrote the record tools/work/kit.json: the kit's
  version, the answers used and the sha256 of each file as deployed. The answers file is needed only with no record.
- Each template's class, by its deployed path, is in setups.json `classes`: `owned` files are the kit's; `state` files are
  the project's and are never opened. One the kit added after the deploy (not in the record) that the project lacks
  is ADDED, then the project's.
- An owned file untouched since deploy (its sha equals the record's) is replaced (UPDATED); one the kit dropped is removed
  (REMOVED); a new one is written (ADDED). An edited one stays: the kit's text goes to .work/kit-upgrade/<version>/<path>
  (EDITED). .gitignore and .gitattributes only get the kit's missing lines.
- Origin unknown (no record: 2.3.0 and older; or a file the record lacks, as after a redeploy over an old project): a
  differing owned file is DIFFERS and the kit's text is parked as above; --take-kit replaces the code ones (.opencode/,
  tools/) and moves the old file to .work/kit-upgrade/<version>/old/<path>; --keep-mine records the kit's text as
  deployed, so the file reads EDITED from then on. Neither: it stays DIFFERS, counted behind. A generated agent with no
  record, or changed since the deploy, is replaced too, the old one moved to old/ (old-2/ when old/ has one already).
- No flag: prints the plan and changes nothing; --apply writes it and the new record, then syncs the owner
  profile (tools/work/owner_profile.py sync).
- status: `KIT <project's version> (kit <this kit's>): N behind, N edited, N missing` and the names; exit 1 when
  behind or missing is over 0, or with no record. Behind: UPDATED, REMOVED, ADDED and DIFFERS; edited: EDITED, the
  kit's text parked to merge by hand.
- status and the plan add a `fix missing (CHANGELOG upgrade step N): <issue>: <files>` line per fix of the newest
  steps the project's files lack (kit_fixes.py); status and --apply then print this machine's check (this kit's
  tools/work/machine_check.py check --root <folder>): what on the machine steers the project's role sessions.
- Called from code: `main(argv) -> int` (argv as deploy.py's: `["upgrade", folder, "--apply"]`);
  `plan(target, answers=None) -> (rows, record, answers, files, warning)`, a row `(word, path, note)`;
  `apply(target, rows, record, answers, files, take_kit, keep=False)` writes the plan and the new record. A step that
  must follow an upgrade (the owner profile's sync) runs in `main()`, after `apply()` and the re-plan: a code caller
  of `apply()` alone calls `sync_profile(target)`.
"""
import hashlib, json, os, pathlib, re, shutil, subprocess, sys, tempfile

import kit_fixes

SKILL = pathlib.Path(__file__).resolve().parent.parent
BASE = SKILL / "templates"
RECORD = "tools/work/kit.json"
GROUPS = ("always", "team", "solo", "reviewers", "e2e", "remote", "claude", "pi")  # deploy order: the first group's file wins
READERS = ("vault_parse.py", "vault_text.py")  # the docs' readers kmap and cause.py share: kept with the vault off
LINES = (".gitignore", ".gitattributes")  # the kit's lines are appended, the file is never replaced
CODE = (".opencode/", "tools/")  # what --take-kit replaces on an install with no record; the other owned files are docs
CARD = ".opencode/skills/this-project/SKILL.md"  # a lite card grown by a full deploy sets the `card` flag
BLOCK = re.compile(r"<!-- if:(!?\w+) -->\r?\n?((?:(?!<!-- if:).)*?)<!-- endif -->\r?\n?", re.S)  # innermost first
WORDS = ("ADDED", "UPDATED", "REMOVED", "EDITED", "DIFFERS")
SINCE = "changed since the deploy"  # a generated file's note
GENERATED = (".opencode/agents/", "tools/work/helper.md", ".claude/agents/", ".claude/commands/", ".pi/prompts/",
             ".pi/settings.json")  # roles.py gen writes them whole from the registry: never EDITED
HEAD = (b"model:", b"agent:", b"subtask:")  # a command's head lines roles.py gen sets from the registry


def version() -> str:
    return (SKILL / "VERSION").read_text(encoding="utf-8").strip()


def classes() -> dict:
    return json.loads((SKILL / "setups.json").read_text(encoding="utf-8"))["classes"]


def class_of(path: str, cls: dict) -> str | None:
    """The class of a deployed path: the longest entry that names it (an entry ending in / is a folder); None: no class."""
    best = (0, None)
    for name in ("owned", "state"):
        for e in cls[name]:
            if (path == e or e.endswith("/") and path.startswith(e)) and len(e) > best[0]:
                best = (len(e), name)
    return best[1]


NOT_CODE = re.compile(r"(?i)(readme|licen[cs]e|unlicense|copying|notice|authors|contributors|changelog)([.-].*)?$"
                      r"|.*\.(md|txt|rst|pdf|docx?|odt|rtf|png|jpe?g|gif|svg)$")


def looks_existing(target: pathlib.Path) -> bool:
    """No `EXISTING` answer: code is there when the folder holds a top-level folder or a file that is not a dotfile, a
    document or a README, LICENSE and the like (a new repository's README and LICENSE are no code)."""
    return target.is_dir() and any(p.is_dir() or not NOT_CODE.match(p.name)
                                   for p in target.iterdir() if not p.name.startswith("."))


def answers_of(a: dict) -> dict:
    """The answers as deploy.py fills them: old role keys, the newer roles' fallbacks, the derived keys."""
    a = dict(a)
    # Older answer files name two roles by their old names (planner -> product lead, CTO -> architect) or lack the newer
    # roles: fall back to the old key, then to the reviewer's model (top, high) or the integrator's.
    for new, old in (("M_PRODUCT", "M_PLANNER"), ("M_ARCH", "M_CTO")):
        if not a.get(new) and a.get(old):
            a[new] = a[old]
    for k, fallback in (("M_PRODUCT", "M_REVIEW"), ("M_ARCH", "M_REVIEW"), ("M_ARCH_QUICK", "M_REVIEW"),
                        ("M_PLANREV", "M_REVIEW"), ("M_PREGROOM", "M_REVIEW"), ("M_DOCS", "M_INTEG")):
        if not a.get(k):
            a[k] = a.get(fallback) or a.get("M_ARCH") or a.get("M_BUILDER", "")
    a.setdefault("M_REVIEW_DELTA", a.get("M_INTEG") or a.get("M_REVIEW", ""))  # a delta review of docs or tools: the mid model
    a.setdefault("SKILL_BASE", SKILL.as_posix())  # the first-run note names the installed skill's folder
    a.setdefault("OWNER", "The owner")  # no answer left `{{OWNER}}` in AGENTS.md (kit-trial-fixes-2 4.2)
    # the gate's commands (set-up answers GATE_TYPES, GATE_UNIT) as JSON string bodies for tools/ci/ci.json; derived
    # each time from the raw answer the record keeps, so an upgrade renders them the same; no JUnit file: one test
    for k in ("GATE_TYPES", "GATE_UNIT"):
        a[k] = str(a.get(k, "")).strip()
        a[k + "_JSON"] = json.dumps(a[k])[1:-1]
    a["GATE_JUNIT"] = "" if a["GATE_UNIT"] else ".work/junit/unit*.xml"
    a["EXISTING"] = str(a.get("EXISTING", "")).strip().lower() not in ("", "false", "no", "0", "none")  # "false" too
    a.setdefault("REVIEW_STEP", {"all": "every batch", "risky": "batches marked `Review: yes` in their spec",
                                 "none": "no batch"}[a.get("REVIEWERS", "all")])
    return a


def flags_of(a: dict, card: bool) -> dict:
    scale, rev, tests = a.get("SCALE", "team"), a.get("REVIEWERS", "all"), a.get("TESTS", "e2e")
    return {
        "always": True,
        "team": scale in ("team", "fleet"),
        "fleet": scale == "fleet",
        "solo": scale == "solo",
        "reviewers": rev in ("all", "risky"),
        "reviewers_all": rev == "all",
        "reviewers_risky": rev == "risky",
        "e2e": tests in ("e2e", "perf") or bool(a.get("REMOTE")),  # a second machine keeps the if:e2e lines that print the lock command
        "perf": tests == "perf",
        "remote": bool(a.get("REMOTE")),
        "pi": a.get("ENV") == "pi",  # deploy.py --env pi: .pi/ beside .opencode/ (scripts/env_pi.py)
        "cap": a.get("USAGE") == "cap",
        "local": a.get("USAGE") == "local",
        "vault": a.get("VAULT", True) is not False,
        "card": card,
        "existing": bool(a.get("EXISTING")),
        "gate": bool(str(a.get("GATE_TYPES", "")).strip() and str(a.get("GATE_UNIT", "")).strip()),
        "claude": a.get("ENV") == "claude",  # deploy.py --env claude: CLAUDE.md and .claude/settings.json beside .opencode/
    }


def fill(text: str, a: dict, flags: dict) -> str:
    def on(flag: str) -> bool:
        return not flags.get(flag[1:], False) if flag.startswith("!") else flags.get(flag, False)
    while True:
        new = BLOCK.sub(lambda m: m.group(2) if on(m.group(1)) else "", text)
        if new == text:
            break
        text = new
    return re.sub(r"\{\{([A-Z_0-9]+)\}\}", lambda m: str(a.get(m.group(1), m.group(0))), text)


def deployed(group: str, rel: pathlib.PurePath) -> str:
    """A template's path in the project: dot-<x>/ is .<x>/ (so opencode never loads the templates as config), gitignore
    and gitattributes are the dotfiles."""
    parts = list(rel.parts)
    if parts[-1] in ("gitignore", "gitattributes"):
        parts[-1] = "." + parts[-1]
    if parts[0].startswith("dot-"):
        parts[0] = "." + parts[0][4:]
    return "/".join(parts)


def templates(group: str):
    root = BASE / group
    if root.exists():  # a local test run leaves .pyc
        yield from sorted(p.relative_to(root) for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts)


def render(a: dict, card: bool = False) -> dict:
    """Each file the kit deploys for these answers: {deployed path: text}; .gitignore and .gitattributes hold every
    group's lines."""
    flags, out = flags_of(a, card), {}
    for group in GROUPS:
        if not flags[group]:  # e2e has no file now: its flag keeps the if:e2e doc lines
            continue
        for rel in templates(group):
            if not flags["vault"] and rel.parts[:2] == ("tools", "vault") and rel.name not in READERS:
                continue
            path, text = deployed(group, rel), fill((BASE / group / rel).read_text(encoding="utf-8"), a, flags)
            if path.rsplit("/", 1)[-1] in LINES and path in out:
                out[path] += "\n" + text
            else:
                out.setdefault(path, text)
    if flags["claude"]:
        for path, text in claude_twins(out).items():
            out.setdefault(path, text)
    return out


# Claude Code 2.1.317 loads a folder's `CLAUDE.md` and what it imports (`@AGENTS.md`) when a session reads a file there;
# a bare `AGENTS.md` reached the probe's context too, by no hook of its machine: my guess, an account feature flag
# (`tengu_agents_md_mod` in ~/.claude/.claude.json), not a promise (measured 2026-12-17): each one gets this twin.
CLAUDE_TWIN = "<!-- Claude Code's pointer: this folder's rules are AGENTS.md, imported below; edit that file -->\n@AGENTS.md\n"


def claude_twins(rendered: dict) -> dict:
    """{`<folder>/CLAUDE.md`: CLAUDE_TWIN} for each folder's own `AGENTS.md` among render()'s: the one list both work
    tools' rules files come from. The root's `CLAUDE.md` is templates/claude's."""
    return {str(p.parent / "CLAUDE.md").replace("\\", "/"): CLAUDE_TWIN for p in nested_rules(rendered)}


def nested_rules(rendered: dict) -> dict:
    """The folders' own rules files among render()'s: {relative path: text}, the root AGENTS.md left out."""
    return {pathlib.Path(p): t for p, t in rendered.items() if p.endswith("/AGENTS.md")}


def sha(data: bytes, path: str = "") -> str:
    """A file's sha256 as the record keeps it: CRLF read as LF (a checkout's line ends), a command without the head lines
    `roles.py set` changes (a model set after the deploy is not an edit)."""
    data = data.replace(b"\r\n", b"\n")
    if path.startswith(".opencode/commands/") and data.startswith(b"---\n"):
        head, sep, body = data[4:].partition(b"\n---\n")
        if sep:
            data = b"---\n" + b"\n".join(l for l in head.split(b"\n") if not l.startswith(HEAD)) + sep + body
    return hashlib.sha256(data).hexdigest()


def added_role_files(reg: pathlib.Path, new: dict) -> list:
    """The project's own briefs and commands of the roles `roles.py add` made (a `from`), which the kit does not ship."""
    try:
        roles = json.loads(reg.read_text(encoding="utf-8"))["roles"]
    except (OSError, ValueError, KeyError):
        return []
    paths = [p for r in roles.values() if isinstance(r, dict) and "from" in r
             for p in r.get("briefs", []) + [f".opencode/commands/{c}.md" for c in r.get("commands", [])]]
    return [p for p in paths if p not in new and ".." not in pathlib.PurePosixPath(p).parts
            and not pathlib.PurePosixPath(p).is_absolute() and (reg.parents[2] / p).is_file()]


def generated(new: dict, target: pathlib.Path) -> tuple:
    """({path: text}, warning): what this kit's roles.py gen writes from the project's tools/work/roles.json (its agents,
    its commands' heads, opencode.json's `general`, helper.md), run on the rendered files in a scratch folder. The
    registry is read, never written."""
    reg = target / "tools" / "work" / "roles.json"
    if "tools/work/roles.py" not in new or not reg.is_file():
        return {}, ""
    with tempfile.TemporaryDirectory() as tmp:
        t = pathlib.Path(tmp)
        for path, text in new.items():
            (t / path).parent.mkdir(parents=True, exist_ok=True)
            (t / path).write_text(text, encoding="utf-8", newline="\n")
        shutil.copyfile(reg, t / "tools" / "work" / "roles.json")
        for path in added_role_files(reg, new):  # gen writes a role whose brief is there (roles.py present)
            (t / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(target / path, t / path)
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(t / "tools/work/roles.py"), "gen"], cwd=t,
                           capture_output=True, text=True, encoding="utf-8")
        if r.returncode:
            return {}, (f"WARN: this kit's roles.py gen failed on the project's tools/work/roles.json"
                        f" ({(r.stderr or r.stdout).strip()[-200:]}): its agents and commands are compared as templates")
        wrote = set(re.findall(r"^wrote (\S+)$", r.stdout, re.M)) | {p for p in new if p.startswith(GENERATED)}
        return {p: (t / p).read_text(encoding="utf-8") for p in wrote if (t / p).is_file()}, ""


def record_of(a: dict, written: dict, files: dict | None = None) -> dict:
    """The record deploy.py and upgrade write: the kit's version, the answers used, each file's sha as deployed."""
    files, a = dict(files or {}), {k: v for k, v in a.items() if k != "SKILL_BASE"}  # the machine's path: not tracked
    files.update({p: sha(t.encode("utf-8"), p) for p, t in written.items() if p.rsplit("/", 1)[-1] not in LINES})
    return {"_doc": "Written by the vibecode kit's deploy.py: `deploy.py status <this folder>` compares the project with"
                    " the kit, `deploy.py upgrade <this folder>` plans the upgrade. Edit `answers` (for example"
                    " \"VAULT\") and run the upgrade with --apply to switch an optional tool.",
            "version": version(), "answers": a, "files": dict(sorted(files.items()))}


def read_record(target: pathlib.Path) -> dict | None:
    """The record, or None when it is missing or unreadable (not JSON, or no `answers` object): no record."""
    try:
        rec = json.loads((target / RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return rec if isinstance(rec, dict) and isinstance(rec.get("answers"), dict) else None


def write_record(target: pathlib.Path, rec: dict) -> None:
    path = target / RECORD
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def has_card(target: pathlib.Path) -> bool:
    card = target / CARD
    return card.is_file() and "vibecode/scale" in card.read_text(encoding="utf-8", errors="replace")


def plan(target: pathlib.Path, answers: dict | None = None):
    """(rows, record, answers, the kit's files, a warning): a row is (word, path, note) per owned file, and per state
    file new to the project (none on disk, none in the record); no state file is read but the registry, by roles.py
    gen."""
    rec = read_record(target)
    a = answers_of(answers if answers is not None else rec["answers"])
    new, cls, files, rows = render(a, has_card(target)), classes(), (rec or {}).get("files", {}), []
    gen, warn = generated(new, target)
    new.update(gen)
    for path, text in sorted(new.items()):
        if class_of(path, cls) != "owned":
            if rec is not None and path not in files and not (target / path).exists():
                rows.append(("ADDED", path, "a new state file: the project's from then on"))
            continue
        dst = target / path
        if path.rsplit("/", 1)[-1] in LINES:
            have = dst.read_text(encoding="utf-8").splitlines() if dst.is_file() else []
            add = [l for l in dict.fromkeys(text.splitlines()) if l and l not in have]
            rows.append(("UPDATED", path, f"{len(add)} lines added") if add else ("SAME", path, ""))
        elif not dst.is_file():
            rows.append(("ADDED", path, "missing" if path in files else ""))
        elif (got := sha(dst.read_bytes(), path)) == sha(text.encode("utf-8"), path):
            rows.append(("SAME", path, ""))
        elif path in gen and path.startswith(GENERATED):
            rows.append(("UPDATED", path, "generated from tools/work/roles.json"
                         + (f", {SINCE}" if files.get(path, got) != got else "")))
        elif path not in files:  # no record, or none for this file: kept by a plain --apply, or a redeploy skipped it
            rows.append(("DIFFERS", path, "origin unknown"))
        else:
            rows.append(("UPDATED" if files.get(path) == got else "EDITED", path, ""))
    for path in sorted(set(files) - set(new)):
        dst = target / path
        if class_of(path, cls) != "owned" or not dst.is_file():
            continue
        rows.append(("REMOVED", path, "") if sha(dst.read_bytes(), path) == files[path] else ("EDITED", path, "dropped by the kit"))
    return rows, rec, a, new, warn


def counts(rows: list) -> tuple:
    behind = [p for w, p, n in rows if w in ("UPDATED", "REMOVED", "DIFFERS") or w == "ADDED" and n != "missing"]
    edited = [p for w, p, n in rows if w == "EDITED"]
    missing = [p for w, p, n in rows if n == "missing"]
    return behind, edited, missing


def status_line(rows: list, rec: dict | None) -> str:
    behind, edited, missing = counts(rows)
    unknown = [p for w, p, n in rows if w == "DIFFERS"]
    take = "upgrade --take-kit --apply takes the kit's code, " if any(p.startswith(CODE) for p in unknown) else ""
    return (f"KIT {rec['version'] if rec else 'none'} (kit {version()}): {len(behind)} behind, {len(edited)} edited,"
            f" {len(missing)} missing" + ("" if rec else "; no record tools/work/kit.json: run upgrade with the answers file")
            + (f"; {len(unknown)} of origin unknown: {take}upgrade --keep-mine --apply keeps yours" if unknown else ""))


def moved(word: str, path: str, note: str, rec: dict | None, take_kit: bool) -> bool:
    """Whether apply() moves the project's file to old/ before writing the kit's: a code file of origin unknown taken by
    --take-kit, or a generated one with no record or changed since it was deployed (by hand, or by `roles.py set`)."""
    return (word == "DIFFERS" and take_kit and path.startswith(CODE)
            or word == "UPDATED" and note.startswith("generated") and (rec is None or note.endswith(SINCE)))


def old_place(park: pathlib.Path, path: str) -> pathlib.Path:
    """Where the project's file goes before the kit's replaces it: old/, or the first old-<n>/ without one. An earlier
    copy is never written over: `.work/` is not in git, so it may be the only one."""
    n, dst = 1, park / "old" / path
    while os.path.lexists(dst):
        n += 1
        dst = park / f"old-{n}" / path
    return dst


def apply(target: pathlib.Path, rows: list, rec: dict | None, a: dict, new: dict, take_kit: bool,
          keep: bool = False) -> None:
    """Write the plan's rows and the new record. take_kit: replace code of origin unknown; keep: record the kit's text
    for each file of origin unknown, so it reads EDITED from then on. Neither: it stays out of the record (DIFFERS)."""
    park = target / ".work" / "kit-upgrade" / version()
    for word, path, note in rows:
        dst, text = target / path, new.get(path)
        if word == "UPDATED" and path.rsplit("/", 1)[-1] in LINES:
            have = dst.read_text(encoding="utf-8").splitlines() if dst.is_file() else []
            add = [l for l in dict.fromkeys(text.splitlines()) if l and l not in have]
            dst.write_text("\n".join(have + add) + "\n", encoding="utf-8", newline="\n")
        elif word in ("ADDED", "UPDATED") or word == "DIFFERS" and take_kit and path.startswith(CODE):
            if moved(word, path, note, rec, take_kit) and dst.is_file():
                old = old_place(park, path)
                old.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(dst), str(old))
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(text, encoding="utf-8", newline="\n")
        elif word == "REMOVED":
            dst.unlink()
        elif word in ("EDITED", "DIFFERS") and text is not None:
            (park / path).parent.mkdir(parents=True, exist_ok=True)
            (park / path).write_text(text, encoding="utf-8", newline="\n")
    cls = classes()
    kept = {p: s for p, s in (rec or {}).get("files", {}).items() if class_of(p, cls) != "owned"}  # state: as deploy wrote it
    kept.update({p: sha(new[p].encode("utf-8"), p) for w, p, n in rows if w == "ADDED" and class_of(p, cls) != "owned"})
    unknown = {p for w, p, n in rows if w == "DIFFERS" and not keep and not moved(w, p, n, rec, take_kit)}
    ours = {p: t for p, t in new.items() if class_of(p, cls) == "owned" and p not in unknown}
    write_record(target, record_of(a, ours, kept))


def sync_profile(target: pathlib.Path) -> str | None:
    """`tools/work/owner_profile.py sync` in the project: the owner's reply rules where this machine's global lacks them."""
    tool = target / "tools" / "work" / "owner_profile.py"
    if not tool.is_file():
        return None
    r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(tool), "sync"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return (r.stdout or r.stderr).strip()


def machine(target: pathlib.Path) -> str:
    """This kit's tools/work/machine_check.py check on the project (a deploy older than the check has no copy)."""
    r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(BASE / "always/tools/work/machine_check.py"), "check",
                        "--root", str(target)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return (r.stdout or r.stderr).strip() or f"WARN machine: the check printed nothing (exit {r.returncode})"


def main(argv: list) -> int:
    verb, rest = argv[0], argv[1:]
    opts = {x for x in rest if x.startswith("--")}
    pos = [x for x in rest if not x.startswith("--")]
    allowed = {"--apply", "--take-kit", "--keep-mine"} if verb == "upgrade" else set()
    if not 1 <= len(pos) <= 2 or opts - allowed:
        print("usage: deploy.py upgrade <folder> [<answers.json>] [--take-kit] [--keep-mine] [--apply]"
              " | deploy.py status <folder> [<answers.json>]", file=sys.stderr)
        return 2
    target = pathlib.Path(pos[0]).resolve()
    answers = json.loads(pathlib.Path(pos[1]).read_text(encoding="utf-8")) if len(pos) == 2 else None
    if read_record(target) is None and answers is None:
        if not (target / "tools" / "work").is_dir():
            print(f"no kit deploy at {target}: no tools/work/", file=sys.stderr)
            return 2
        print(f"KIT none (kit {version()}): no readable record tools/work/kit.json (none: deployed by 2.3.0 or older);"
              f" run: deploy.py upgrade {pos[0]} <answers.json>")
        return 2 if verb == "upgrade" else 1
    if answers and answers.get("SETUP"):  # its shape fills what the answers leave out, as at the first deploy (deploy.py)
        shape = json.loads((SKILL / "setups.json").read_text(encoding="utf-8"))["setups"].get(answers["SETUP"])
        if shape is None:
            print(f"no setup {answers['SETUP']!r} in setups.json: nothing upgraded", file=sys.stderr)
            return 2
        answers = {**{k.upper(): shape[k] for k in ("scale", "executors", "reviewers", "tests")}, **answers}
    rows, rec, a, new, warn = plan(target, answers)
    if warn:
        print(warn)
    if verb == "status":
        print(status_line(rows, rec))
        for name, paths in zip(("behind", "edited", "missing"), counts(rows)):
            if paths:
                print(f"{name}: " + ", ".join(paths))
        print("\n".join(kit_fixes.missing(target, new) + [machine(target)]))
        behind, _, missing = counts(rows)
        return 1 if behind or missing or rec is None else 0
    print("This renews the older kit. The way to the new one, for an agent asked to update a project: https://github.com/Squikle/vibecode.md/blob/main/UPDATE.md")
    apply_it = "--apply" in opts
    print("applied:" if apply_it else "plan only, nothing changed (--apply writes it):")
    park, take, keep = f".work/kit-upgrade/{version()}/", "--take-kit" in opts, "--keep-mine" in opts
    for word, path, note in rows:
        if word == "SAME":
            continue
        if moved(word, path, note, rec, take):
            note = ", ".join(x for x in (note, f"the old file moved to {old_place(target / park, path).relative_to(target).as_posix()}") if x)
        elif word in ("EDITED", "DIFFERS") and path in new:
            kept = "kept as yours" if keep and word == "DIFFERS" else "kept"
            note = ", ".join(x for x in (note, f"{kept}; the kit's text: {park}{path}") if x)
        print(f"{word} {path}" + (f" ({note})" if note else ""))
    print(f"SAME {sum(w == 'SAME' for w, p, n in rows)}")
    if apply_it:
        apply(target, rows, rec, a, new, take, keep)
        rows, rec, a, new, warn = plan(target)
        print(sync_profile(target) or "owner profile: no tools/work/owner_profile.py")
    print(status_line(rows, rec))
    for line in kit_fixes.missing(target, new) + ([machine(target)] if apply_it else []):
        print(line)
    return 0
