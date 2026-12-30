"""The gate's part reuse (`REFERENCE.md`, "Reuse"): a part that ran whole and GREEN on the same inputs, with the
same gate code, config, options and planned part, under `MAX_AGE_S` ago, does not run
again; the gate shows it `reused <sha8> <age>`. A green part holds no red, so the cache never holds a judgement.

The key: the context (the hash of the running `core/gate`, not of `.kit/`: a new known red changes a judgement, never
a run; the docker compose file, the whole config, the plan's options, the planned part without its cap and its order, `only` or `full`,
for a `host`'s part what that machine says of itself now: `hosts.system`),
then the hash of the part's inputs at the sha (each tracked file matching its `inputs` globs, else its `paths`, and each
one that is no part's: `core.strays`; by its mode and blob id): `.work/ci/cache/<context>-<inputs>.json`, one file per key, written to a temp file and renamed. Stored: a
part that ran whole and GREEN, here or on a `host`; never an old `remote`'s (nothing says which machine ran it), one that
says `"cache": false` itself (its result hangs on more than the files, such as a commit's message), one with a red, an error, a wait, BUSY, a stop, a cap (`capped`),
old reds, a carry or a reuse. An `--only` run may reuse a full run's part, never the other way. Config `"cache":
false`: off; `kit gate run --fresh`: reads nothing, drops what is stored for its parts, stores what runs. A
part that ends not green, in an `--only` run of one file too, drops every entry with its inputs on its machine, and `note` writes it down
for its commit: no later gate takes an older green for a newer red, here or in the carry. A cache fault is a miss, never the gate's
error. The carry (below) lives here too. Imports `gate_core`, `gate_history`, `hosts` and `lock`."""
import hashlib
import json
import os
import time
from pathlib import Path

import gate_core as core
import gate_history
import hosts
from lock import say

VERSION = 1
MAX_AGE_S = 12 * 3600  # reuse a part under 12 h old
SWEEP_S = 2 * MAX_AGE_S  # an entry past this is deleted by the next gate that stores one
TMP_S = 3600  # a temp file this old is a dead writer's
NOT_GREEN = ("reds", "failed", "error", "waited", "busy", "stopped", "capped", "old", "new", "known", "unjudged",
             "reused", "carried", "picked")
VOLATILE = ("run", "stop", "runs", "ordered", "try_locks", "carried", "carried_files", "carry_run", "carry_whole", "picked",
            "pick_text", "open_red", "red_below")  # a part's keys set per gate: the cap, the order, `--stack`, the carry, the pick


def code_hash(root: Path = core.HERE) -> str:
    """The running `core/gate`, without `__pycache__` and its tests."""
    h = hashlib.sha256()
    files = [p for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.relative_to(root).parts
             and p.relative_to(root).parts[0] != "tests"]
    for path in sorted(files, key=lambda p: p.relative_to(root).as_posix()):
        h.update(path.relative_to(root).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    return h.hexdigest()


def compose_hash(config: dict, sha: str) -> str:
    """The blob id of the sha's docker compose file (`docker.compose`), "" when none: a docker part runs in it."""
    name = (config.get("docker") or {}).get("compose") or ""
    done = core.run(["git", "rev-parse", "--verify", "--quiet", f"{sha}:{name}"], cwd=config["main"]) if name else None
    return done.stdout.strip() if done and done.returncode == 0 else ""


def blobs(sha: str, cwd) -> dict[str, str]:
    """Each tracked file of `sha` with its mode, type and id: a script that lost its `x` is another file."""
    out = {}
    for line in core.paths(core.git("ls-tree", "-r", "-z", sha, cwd=cwd)):
        meta, _, path = line.partition("\t")
        out[path] = meta
    return out


def inputs_of(part: dict) -> list[str]:
    return part.get("inputs") or part.get("paths") or ["*"]


def loose(files, config: dict, parts: list[dict]) -> set[str]:
    """The files that are no part's input."""
    return set(core.strays(files, config, [inputs_of(p) for p in config.get("parts") or parts]))


def inputs_hash(files: dict[str, str], globs: list[str], also=frozenset()) -> str:
    h = hashlib.sha256()
    for path in sorted(f for f in files if f in also or core.matches(f, globs)):
        h.update(path.encode() + b"\0" + files[path].encode() + b"\0")
    return h.hexdigest()[:24]


def alike(one: str, two: str, config: dict) -> bool:
    """Whether two commits hold the very same files. Asked for a part with an open red in a commit below: what made it red
    may be none of its inputs, a document too, so their hash, or a diff of them, says nothing."""
    trees = core.run(["git", "rev-parse", f"{one}^{{tree}}", f"{two}^{{tree}}"], cwd=config["main"])
    return trees.returncode == 0 and len(set(trees.stdout.split())) == 1


def may_keep(part: dict) -> bool:
    """Whether the part's result hangs on nothing but what the key holds: a `"cache"` of its own that is not `true` says no."""
    return part.get("cache", True) is True


def key_of(ctx: dict, config: dict, plan: dict, part: dict, mode: str, system: str = "") -> str:
    """The context half of a part's key (its inputs' hash is the other half, in the file name). A share's `runs` are the
    files it has, no order. `system`: of the host it runs on."""
    volatile = set(VOLATILE) - ({"runs"} if part.get("of") else set())
    data = {"v": VERSION, "code": ctx["code"], "compose": ctx["compose"], "mode": mode,
            "config": {k: v for k, v in config.items() if not k.startswith("_") and k not in ("cache", "parts")},
            "options": plan.get("options", {}), "part": {k: v for k, v in part.items() if k not in volatile},
            **({"system": system} if system else {})}
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()[:24]


def green(part: dict) -> bool:
    """A part that ran whole and GREEN: a count, none of `NOT_GREEN`."""
    return "passed" in part and not any(part.get(k) for k in NOT_GREEN)


def read(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def put(path: Path, entry: dict) -> bool:
    """`entry` at `path`: a temp file of this process renamed over it (a reader sees the old file or the new, never
    half). A rename refused (a reader holds the file open) leaves the other gate's file and drops ours."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(entry), encoding="utf-8")
    try:
        os.replace(tmp, path)
        return True
    except OSError:
        tmp.unlink(missing_ok=True)
        return False


def sweep(folder: Path, now: float) -> None:
    """Entries past `SWEEP_S` and dead writers' temp files deleted; one in use stays."""
    for path in folder.iterdir() if folder.is_dir() else []:
        try:
            age = now - path.stat().st_mtime
            if (path.suffix == ".json" and age > SWEEP_S) or (path.suffix == ".tmp" and age > TMP_S):
                path.unlink()
        except OSError:
            pass


def age_text(seconds: float) -> str:
    minutes = max(0, int(seconds // 60))
    return f"{minutes}m" if minutes < 60 else f"{minutes // 60}h{minutes % 60:02d}m"


class Cache:
    """One gate's reuse: `hits` (part name: the stored part, marked `reused`) read at the start, `keep(parts)` after
    the parts are judged. Off (no hits, nothing kept) when the config says so or git cannot list the sha."""

    def __init__(self, config: dict, plan: dict):
        self.config, self.plan, self.hits, self.keys, self.carry_keys, self.inputs = config, plan, {}, {}, {}, {}
        self.systems = {}  # what each host says of itself, asked once
        self.host = {p["name"]: p.get("host") or "" for p in plan.get("parts") or []}
        self.mode = "only" if plan.get("mode") == "only" else "full"
        self.folder = core.out_dir(config) / "cache"
        if config.get("cache") is False or not plan.get("parts"):
            return
        try:
            self.ctx = {"sha": plan["sha"], "code": code_hash(), "compose": compose_hash(config, plan["sha"]),
                        "now": time.time(),
                        "files": blobs(plan["sha"], config["main"])}
            also = loose(self.ctx["files"], config, plan["parts"])
            reds = core.reds(core.out_dir(config) / f"{plan['sha'][:8]}.red")
        except (Exception, SystemExit):  # noqa: BLE001 - no listing: nothing reused, nothing stored
            return
        for part in plan["parts"]:
            if part.get("remote") and not part.get("host"):
                continue
            inputs = self.inputs[part["name"]] = inputs_hash(self.ctx["files"], inputs_of(part), also)
            if config.get("cache") == "fresh":
                self.drop(part["name"])  # now, not at its end: this run may be killed
            if not may_keep(part):
                continue
            system = self.system(part["host"]) if part.get("host") else ""
            if part.get("host") and not system:
                continue
            self.carry_keys[part["name"]] = key_of(self.ctx, config, plan, part, self.mode, system)
            self.keys[part["name"]] = f"{self.carry_keys[part['name']]}-{inputs}"
            looks = [self.keys[part["name"]]]
            if self.mode == "only":
                looks.append(f"{key_of(self.ctx, config, plan, part, 'full', system)}-{inputs}")
            if config.get("cache") == "fresh":
                continue
            named = (None, part.get("of") or part["name"])  # a share's red is noted under its part's name
            of = [e for e in reds if e["part"] in named]
            if any(e["open"] for e in of):
                continue
            under = [e for e in plan.get("below") or [] if e["part"] in named]
            if hit := self.find(looks, max([e["at"] for e in [*of, *under]], default=0), bool(under)):
                self.hits[part["name"]] = hit
            elif "carry_whole" in part:
                c = part["carried"]
                self.hits[part["name"]] = {**part["carry_whole"], "name": part["name"], "failed": 0, "reds": [],
                                           "carried": c, "carried_files": part["carried_files"],
                                           "reused": f"carried {c['from']}, {c['files']} files"}

    def system(self, host: str) -> str:
        """`hosts.system`, asked once a gate; what it does not say is said here, since each of its parts then runs."""
        if host not in self.systems:
            self.systems[host] = hosts.system(hosts.named(self.config, host))
            if not self.systems[host]:
                say(f"no reuse on {host}: it did not say which machine and system it is (`kit gate hosts` shows why)")
        return self.systems[host]

    def mark(self, parts: list[dict]) -> None:
        """Each part's `carry` key (a later head carries from it), and a run part's carry and pick from its plan."""
        planned = {p["name"]: p for p in self.plan.get("parts", [])}
        for part in parts:
            if key := self.carry_keys.get(part.get("name")):
                part["carry"] = key
            spec = planned.get(part.get("name"), {})  # a whole carry not read back (a cache fault) ran whole
            if part.get("name") not in self.hits and spec.get("carried") and "carry_whole" not in spec:
                part.update(carried=spec["carried"], carried_files=spec["carried_files"])
            if part.get("name") not in self.hits and spec.get("picked"):
                part["picked"] = spec["picked"]  # it ran these files only: never stored, carried only from

    def drop(self, name: str) -> None:
        """Every entry with the part's inputs on its machine, whatever run stored it: a run of one file has a key of its
        own. An entry that names no `host` is of this machine; one that cannot be read goes too."""
        for path in self.folder.glob(f"*-{self.inputs[name]}.json") if name in self.inputs else []:
            entry = read(path)
            if isinstance(entry, dict) and entry.get("host", "") != self.host[name]:
                continue
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass

    def find(self, looks: list[str], red: float, exact: bool) -> dict | None:
        """The stored part under one of the keys `looks`, begun after the last `red` of that part; `exact`: of a
        commit `alike`."""
        for name in looks:
            entry = read(self.folder / f"{name}.json")
            if (isinstance(entry, dict) and entry.get("v") == VERSION and isinstance(entry.get("part"), dict)
                    and green(entry["part"]) and float(entry.get("at", 0)) > red
                    and 0 <= self.ctx["now"] - float(entry.get("at", 0)) < MAX_AGE_S
                    and (not exact or alike(entry["sha"], self.ctx["sha"], self.config))):
                age = age_text(self.ctx["now"] - entry["at"])
                return {**entry["part"], "reused": f"reused {entry['sha'][:8]} {age}"}
        return None

    def keep(self, parts: list[dict]) -> list[str]:
        """Each part that ran whole and green stored under its key; the names stored."""
        kept = []
        for part in parts:
            key = self.keys.get(part.get("name"))
            if any(part.get(k) for k in ("reds", "failed", "error")):
                self.drop(part.get("name"))
            if (key and green(part) and part.get("name") not in self.hits
                    and (part.get("where") == "remote") == bool(self.host[part["name"]])):
                entry = {"v": VERSION, "sha": self.ctx["sha"], "at": self.ctx["now"],
                         "host": self.host[part["name"]], "part": part}
                try:
                    if put(self.folder / f"{key}.json", entry):
                        kept.append(part["name"])
                except OSError:
                    pass
        if kept:
            sweep(self.folder, time.time())
        return kept


def note(config: dict, result: dict, planned: list[dict], before=()) -> int:
    """The run's reds into `<sha8>.red` (`core.reds`), a line per part, their count returned; and one that closes those of
    `before`, the reds at the run's start, whose part passed (`settled`). A part's error counts, a red no run alone judged,
    and a blind test that is red, for each part that skipped it. Not a `setup` or a checkout that broke, nor a part that
    never reached its machine (`unsent`): nothing ran. A part with old reds only is noted as `old`, unless it is already.
    Each line names the `parts` of its gate: a later one tells by that which are new (`gate.heirs`)."""
    path, names, rows = core.out_dir(config) / f"{result['sha'][:8]}.red", {p["name"] for p in planned}, []
    said = {"sha": result["sha"], "at": result["at"], "run": result.get("run")}
    of = {**said, "parts": [p["name"] for p in config.get("parts") or []]}
    for part in result["parts"]:
        red = any(part.get(k) for k in ("new", "error", "unjudged"))
        if part["name"] in names and not part.get("unsent") and (red or part.get("old")):
            try:
                files = None if part.get("error") else red_files(part, gate_history.tracked(result["sha"], config["main"]))
            except (SystemExit, OSError):
                files = None
            row = {**of, "part": part.get("of") or part["name"], "files": sorted(files) if files else None}
            if red or not any(e["open"] and e["old"] and e["part"] == row["part"]
                              and (not e["files"] or files and files <= set(e["files"])) for e in before):
                rows.append(row if red else {**row, "old": True})
    for test in (result.get("blind") or {}).get("ids", []):
        rows += [{**of, "part": name, "files": None, "blind": test["id"], "suite": test["suite"]}
                 for name in test["reasons"] if test["red"]]
    count = len(rows)
    if closes := settled(config, result, planned, before):
        rows.append({**said, "closes": closes})
    if rows:
        text = "".join(json.dumps(row) + "\n" for row in rows).encode()
        with open(path, "a+b") as out:  # a run killed while it wrote left half a line: never glued to
            if out.seek(0, os.SEEK_END):
                out.seek(-1, os.SEEK_END)
                text = text if out.read(1) == b"\n" else b"\n" + text
            out.write(text)
    return count


NOT_PASSED = ("new", "error", "waited", "busy", "stopped", "unjudged", "reused", "carried")


def settled(config: dict, result: dict, planned: list[dict], before) -> list[int]:
    """The lines of the open reds in `before` that this run ends: it ran the part, in every share of a split one, with
    the files that were red in it, and all passed, known reds as in the verdict. An old one: none old in it either. A
    blind test's: no longer blind. A red of no part's name: every part of the config, whole."""
    got, ran, found = {p["name"]: p for p in result["parts"]}, {}, result.get("blind")
    if (got.get("checkout") or {}).get("error"):  # files of the commit were gone: a pass says nothing
        return []
    for spec in planned:  # a part: the files it ran, None for all, False when it did not pass
        name, p = spec.get("of") or spec["name"], got.get(spec["name"]) or {}
        files, had = spec.get("files") or p.get("picked"), ran.get(name, set())
        passed = "passed" in p and (not p.get("failed") or "new" in p) and not any(p.get(k) for k in NOT_PASSED)
        ran[name] = False if not passed or had is False else None if not files or had is None else had | set(files)
    aged = {p.get("of") or p["name"] for p in result["parts"] if p.get("old")}
    blind = {t["id"] for t in (found or {}).get("ids", []) if not t["listed"]}

    def ends(e: dict) -> bool:
        if e["part"] is None:
            every = [p["name"] for p in config.get("parts") or []]
            return bool(every) and all(ran.get(name, False) is None for name in every)
        if e["old"] and e["part"] in aged:
            return False
        if "blind" in e and (not found or e["suite"] in found["unsure"] or e["blind"] in blind):
            return False
        files = ran.get(e["part"], False)
        return files is None or bool(files and e["files"]) and set(e["files"]) <= files
    return [e["line"] for e in before if e["open"] and e["line"] is not None and ends(e)]


# ---------------------------------------------------------------- carry: a re-gate runs only what its fix touched
# A lane's later head carries a test file of a part from the newest earlier gate that ran it, instead of running it,
# when all hold: that gate's sha is an ancestor of this one and under `MAX_AGE_S` old; its part had the same context
# (`carry`: the key above without the inputs) and ran whole (no error, wait, BUSY, stop, cap, wide break, unjudged red
# or reuse); the file held no red there, nor in any run since, `--only` too, of this sha or one below it; the diff from there to here touches it neither as a test file (`match`) nor
# through a non-test input or a file that is no part's (one changes every file's result: all run). Never on an `--only` run, a sha already in the
# base, `--fresh` or `"cache": false`. A carried file holds no red, so no judgement is carried: the reds of the files
# that run are judged as a first pass's (the stop cap, the order, the base check). Why (the source project): a lane's
# fix re-gate ran the whole part to rerun one red test file.

CARRY_OFF = ("error", "errors", "waited", "busy", "stopped", "capped", "wide", "unjudged", "attempts", "reused")


def carries(part: dict) -> bool:
    """A part that runs a list of its test files: `files_cmd`, `match` and `junit`, on this machine, and may be kept."""
    return bool(part.get("files_cmd") and part.get("match") and part.get("junit")) and not part.get("remote") and may_keep(part)


def sources(results: list[dict], name: str, key: str, sha: str, cwd, now: float) -> list[tuple[dict, dict]]:
    """(result, part) of each earlier gate `name` may carry from, newest first."""
    out = []
    for r in reversed(results):
        p = next((x for x in r.get("parts", []) if isinstance(x, dict) and x.get("name") == name), None)
        if (p is None or r["sha"] == sha or r.get("mode") == "only" or r.get("verdict") == "STOPPED"
                or p.get("carry") != key or "passed" not in p or any(p.get(k) for k in CARRY_OFF)
                or not -1 <= now - float(r.get("at") or 0) < MAX_AGE_S):  # `at`: to the ms (older results: the second)
            continue
        if core.run(["git", "merge-base", "--is-ancestor", r["sha"], sha], cwd=cwd).returncode == 0:
            out.append((r, p))
    return out


def red_files(part: dict, files: list[str]) -> set[str] | None:
    """The test files of the part's reds; None (all) when a red names no file of `files`."""
    got = set()
    for key in ("reds", "new", "old"):
        for item in part.get(key) or []:
            if isinstance(item, dict):
                if not (f := gate_history.file_of(item, files)):
                    return None
                got.add(f)
    return got


def touched(part: dict, diff: list[str], config: dict) -> set[str] | None:
    """The part's test files `diff` changes; None (all) when it changes a non-test input or a file that is no part's."""
    tests, also = {f for f in diff if core.matches(f, part["match"])}, loose(diff, config, [part])
    return None if any(f not in tests and (f in also or core.matches(f, inputs_of(part))) for f in diff) else tests


def later_reds(name: str, sha: str, config: dict, now: float) -> list[dict]:
    """The reds of the part `name` in runs of `sha` or a commit below it, as young as what may be carried."""
    found = [e for path in core.out_dir(config).glob("*.red") for e in core.reds(path)
             if e["part"] in (None, name) and now - e["at"] < MAX_AGE_S]
    return [e for e in found if core.run(["git", "merge-base", "--is-ancestor", e["sha"], sha],
                                         cwd=config["main"]).returncode == 0]


def split(part: dict, want: list[str], found: list[tuple[dict, dict]], config: dict, plan: dict,
          reds: list[dict]) -> tuple[list[str], dict]:
    """The files of `want` to run, and those carried with the sha8 they ran at (the newest source that ran each); one
    that was red after its source (`reds`), or at the source's commit and is open, runs. So does one with an open red in
    the plan's `below`, and each test file that is not as it was at that red, as the test may be in it now, unless the
    source is `alike`."""
    run, carried, seen, same, sha, cwd = [], {}, {}, {}, plan["sha"], config["main"]
    below = [{**e, "files": e["files"] and {*e["files"], *(f for f in core.paths(core.git(
        "diff", "--name-only", "-z", "--no-renames", e["sha"], sha, cwd=cwd)) if core.matches(f, part["match"]))}}
             for e in plan.get("below") or [] if e["part"] in (None, part["name"])]

    def other(source: str) -> bool:
        if source not in same:
            same[source] = alike(source, sha, config)
        return not same[source]
    for f in want:
        at = next(((r, p) for r, p in found if f not in (p.get("carried_files") or {})
                   and f in (p.get("picked") or [f])), None)  # the newest that ran it
        if at is None or any(f in (e["files"] or [f]) and (e["at"] > at[0]["at"] or e["open"] and
                                                           at[0]["sha"].startswith(e["sha"])) for e in reds) or any(
                f in (e["files"] or [f]) and (e["at"] > at[0]["at"] or other(at[0]["sha"])) for e in below):
            run.append(f)
            continue
        r, p = at
        if r["sha"] not in seen:
            diff = core.paths(core.git("diff", "--name-only", "-z", "--no-renames", r["sha"], sha, cwd=cwd))
            seen[r["sha"]] = (red_files(p, gate_history.tracked(r["sha"], cwd)), touched(part, diff, config))
        bad, hit = seen[r["sha"]]
        if bad is None or hit is None or f in bad or f in hit:
            run.append(f)
        else:
            carried[f] = r["sha"][:8]
    return run, carried


def carry_part(part: dict, plan: dict, config: dict, ctx: dict, results: list[dict], files: list[str]) -> None:
    found = sources(results, part["name"], key_of(ctx, config, plan, part, "full"), plan["sha"], config["main"],
                    ctx["now"])
    want = [f for f in part.get("picked") or files if core.matches(f, part["match"])] if found else []
    run, carried = (split(part, want, found, config, plan, later_reds(part["name"], plan["sha"], config, ctx["now"]))
                    if want else ([], {}))
    if not carried:
        return
    newest = next((r, p) for r, p in found if r["sha"][:8] in carried.values())
    part.update(carried={"from": newest[0]["sha"][:8], "files": len(carried)}, carried_files=carried, carry_run=run)
    if run:
        keep = set(run)
        part["runs"] = [r for r in ([f for f in fs if f in keep] for fs in part.get("runs") or [run]) if r]
    else:  # all carried: no run; its counts are the newest source's
        src = newest[1]
        part["carry_whole"] = {k: src[k] for k in ("machine", "where", "renderer", "log", "passed", "skipped")
                               if k in src}


def carry(plan: dict, config: dict) -> None:
    """Each part of a lane's whole plan that carries files (`carried`, `carried_files`, `carry_run`; `runs` cut to
    the files to run, the order kept). A fault carries nothing: the part runs whole."""
    if (plan.get("mode") == "only" or config.get("cache") in (False, "fresh") or not plan.get("since")
            or plan["since"] == plan["sha"]
            or not (fit := [p for p in plan["parts"] if carries(p) and not p.get("open_red")])):
        return
    try:
        ctx = {"code": code_hash(), "compose": compose_hash(config, plan["sha"]), "now": time.time()}
        results = gate_history.gates(core.out_dir(config))
        files = gate_history.tracked(plan["sha"], config["main"])
    except (Exception, SystemExit):  # noqa: BLE001 - nothing read: nothing carried
        return
    for part in fit:
        before = dict(part)
        try:
            carry_part(part, plan, config, ctx, results, files)
        except (Exception, SystemExit):  # noqa: BLE001 - this part runs whole
            part.clear()
            part.update(before)


def carry_text(part: dict) -> str:
    """`plan`'s words: the files run and the sha the rest are carried from."""
    if not (c := part.get("carried")):
        return ""
    run = part.get("carry_run") or []
    shown = " ".join(run[:8]) + (f" +{len(run) - 8}" if len(run) > 8 else "")
    return f" carry=({len(run)} run{': ' + shown if run else ''}; {c['files']} carried from {c['from']})"
