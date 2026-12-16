"""The gate's part reuse (`tools/ci/README.md`, "Reuse"): a part that ran whole and GREEN on the same inputs, with the
same gate code, config, options and planned part, under `MAX_AGE_S` ago and in the same ship series, does not run
again; the gate shows it `reused <sha8> <age>`. A green part holds no red, so the cache never holds a judgement.

The key: the context (the hash of the running `tools/ci` without `known-reds.json` and `blind-ok.json`, the docker
compose file, the whole config, the plan's options, the planned part without its cap and its order, `only` or `full`),
then the hash of the part's inputs at the sha (each tracked file matching its `inputs` globs, else its `paths`, by its
blob id): `.work/ci/cache/<context>-<inputs>.json`, one file per key, written to a temp file and renamed. Stored: a
part that ran whole and GREEN on this machine; never one with a red, an error, a wait, BUSY, a stop, a cap (`capped`),
old reds, a carry or a reuse. An `--only` run may reuse a full run's part, never the other way. Config `"cache":
false`: off; `gate.py run --fresh`: reads nothing, stores what runs. A cache fault is a miss, never the gate's
error. The carry (below) lives here too. Imports `gate_core` and `gate_history`."""
import hashlib
import json
import os
import time
from pathlib import Path

import gate_core as core
import gate_history

VERSION = 1
MAX_AGE_S = 12 * 3600  # reuse a part under 12 h old, in the same ship series
SWEEP_S = 2 * MAX_AGE_S  # an entry past this is deleted by the next gate that stores one
TMP_S = 3600  # a temp file this old is a dead writer's
JUDGE_ONLY = ("known-reds.json", "blind-ok.json")  # in `tools/ci`: a change judges anew, runs nothing
NOT_GREEN = ("reds", "failed", "error", "waited", "busy", "stopped", "capped", "old", "new", "known", "unjudged",
             "reused", "carried", "picked")
VOLATILE = ("stop", "runs", "ordered", "try_locks", "carried", "carried_files", "carry_run", "carry_whole", "picked",
            "pick_text")  # a part's keys set per gate: the cap, the order, `--stack`, the carry, the pick


def code_hash(root: Path = core.HERE) -> str:
    """The running `tools/ci` (no `__pycache__`), without `JUDGE_ONLY`: a new known red changes a judgement, never a
    run."""
    h = hashlib.sha256()
    files = [p for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.relative_to(root).parts
             and p.relative_to(root).parts[0] != "tests"]
    for path in sorted(files, key=lambda p: p.relative_to(root).as_posix()):
        rel = path.relative_to(root).as_posix()
        if rel not in JUDGE_ONLY:
            h.update(rel.encode() + b"\0" + path.read_bytes() + b"\0")
    return h.hexdigest()


def compose_hash(config: dict) -> str:
    """The running tree's docker compose file (`docker.compose`), "" when none: a docker part runs in it."""
    name = (config.get("docker") or {}).get("compose") or ""
    path = Path(config["main"]) / name if name else None
    return hashlib.sha256(path.read_bytes()).hexdigest() if path and path.is_file() else ""


def series(cwd) -> str:
    """The ship series: `origin/main` (it moves only when main is pushed); "" when none."""
    done = core.run(["git", "rev-parse", "--verify", "--quiet", "refs/remotes/origin/main"], cwd=cwd)
    return done.stdout.strip() if done.returncode == 0 else ""


def blobs(sha: str, cwd) -> dict[str, str]:
    """Each tracked file of `sha` with its blob id."""
    out = {}
    for line in core.paths(core.git("ls-tree", "-r", "-z", sha, cwd=cwd)):
        meta, _, path = line.partition("\t")
        out[path] = meta.split()[-1]
    return out


def inputs_hash(files: dict[str, str], globs: list[str]) -> str:
    h = hashlib.sha256()
    for path in sorted(f for f in files if core.matches(f, globs)):
        h.update(path.encode() + b"\0" + files[path].encode() + b"\0")
    return h.hexdigest()[:24]


def key_of(ctx: dict, config: dict, plan: dict, part: dict, mode: str) -> str:
    """The context half of a part's key (its inputs' hash is the other half, in the file name)."""
    data = {"v": VERSION, "code": ctx["code"], "compose": ctx["compose"], "mode": mode,
            "config": {k: v for k, v in config.items() if not k.startswith("_") and k not in ("cache", "parts")},
            "options": plan.get("options", {}), "part": {k: v for k, v in part.items() if k not in VOLATILE}}
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()[:24]


def green(part: dict) -> bool:
    """A part that ran whole and GREEN: a count, none of `NOT_GREEN`, on this machine."""
    return "passed" in part and not any(part.get(k) for k in NOT_GREEN) and part.get("where") != "remote"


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
        self.config, self.plan, self.hits, self.keys, self.carry_keys = config, plan, {}, {}, {}
        self.mode = "only" if plan.get("mode") == "only" else "full"
        self.folder = core.out_dir(config) / "cache"
        if config.get("cache") is False or not plan.get("parts"):
            return
        try:
            self.ctx = {"sha": plan["sha"], "code": code_hash(), "compose": compose_hash(config),
                        "series": series(config["main"]), "now": time.time(),
                        "files": blobs(plan["sha"], config["main"])}
        except (Exception, SystemExit):  # noqa: BLE001 - no listing: nothing reused, nothing stored
            return
        for part in plan["parts"]:
            if part.get("remote"):
                continue
            inputs = inputs_hash(self.ctx["files"], part.get("inputs") or part.get("paths") or ["*"])
            self.carry_keys[part["name"]] = key_of(self.ctx, config, plan, part, self.mode)
            self.keys[part["name"]] = f"{self.carry_keys[part['name']]}-{inputs}"
            if config.get("cache") == "fresh":
                continue
            looks = [self.keys[part["name"]]]
            if self.mode == "only":
                looks.append(f"{key_of(self.ctx, config, plan, part, 'full')}-{inputs}")
            if hit := self.find(looks):
                self.hits[part["name"]] = hit
            elif "carry_whole" in part:
                c = part["carried"]
                self.hits[part["name"]] = {**part["carry_whole"], "name": part["name"], "failed": 0, "reds": [],
                                           "carried": c, "carried_files": part["carried_files"],
                                           "reused": f"carried {c['from']}, {c['files']} files"}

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

    def find(self, looks: list[str]) -> dict | None:
        for name in looks:
            entry = read(self.folder / f"{name}.json")
            if (isinstance(entry, dict) and entry.get("v") == VERSION and isinstance(entry.get("part"), dict)
                    and entry.get("series") == self.ctx["series"] and green(entry["part"])
                    and 0 <= self.ctx["now"] - float(entry.get("at", 0)) < MAX_AGE_S):
                age = age_text(self.ctx["now"] - entry["at"])
                return {**entry["part"], "reused": f"reused {entry['sha'][:8]} {age}"}
        return None

    def keep(self, parts: list[dict]) -> list[str]:
        """Each part that ran whole and green stored under its key; the names stored."""
        kept = []
        for part in parts:
            key = self.keys.get(part.get("name"))
            if key and green(part) and part.get("name") not in self.hits:
                entry = {"v": VERSION, "sha": self.ctx["sha"], "at": self.ctx["now"], "series": self.ctx["series"],
                         "part": part}
                try:
                    if put(self.folder / f"{key}.json", entry):
                        kept.append(part["name"])
                except OSError:
                    pass
        if kept:
            sweep(self.folder, time.time())
        return kept


# ---------------------------------------------------------------- carry: a re-gate runs only what its fix touched
# A lane's later head carries a test file of a part from the newest earlier gate that ran it, instead of running it,
# when all hold: that gate's sha is an ancestor of this one and under `MAX_AGE_S` old; its part had the same context
# (`carry`: the key above without the inputs) and ran whole (no error, wait, BUSY, stop, cap, wide break, unjudged red
# or reuse); the file held no red there; the diff from there to here touches it neither as a test file (`match`) nor
# through a non-test input (one changes every file's result: all run). Never on an `--only` run, a sha already in the
# base, `--fresh` or `"cache": false`. A carried file holds no red, so no judgement is carried: the reds of the files
# that run are judged as a first pass's (the stop cap, the order, the base check). Why (the source project): a lane's
# fix re-gate ran the whole part to rerun one red test file.

CARRY_OFF = ("error", "errors", "waited", "busy", "stopped", "capped", "wide", "unjudged", "attempts", "reused")


def carries(part: dict) -> bool:
    """A part that runs a list of its test files: `files_cmd`, `match` and `junit`, on this machine."""
    return bool(part.get("files_cmd") and part.get("match") and part.get("junit")) and not part.get("remote")


def sources(results: list[dict], name: str, key: str, sha: str, cwd, now: float) -> list[tuple[dict, dict]]:
    """(result, part) of each earlier gate `name` may carry from, newest first."""
    out = []
    for r in reversed(results):
        p = next((x for x in r.get("parts", []) if isinstance(x, dict) and x.get("name") == name), None)
        if (p is None or r["sha"] == sha or r.get("mode") == "only" or r.get("verdict") == "STOPPED"
                or p.get("carry") != key or "passed" not in p or any(p.get(k) for k in CARRY_OFF)
                or not -1 <= now - float(r.get("at") or 0) < MAX_AGE_S):  # `at`: rounded to the second
            continue
        if core.run(["git", "merge-base", "--is-ancestor", r["sha"], sha], cwd=cwd).returncode == 0:
            out.append((r, p))
    # `at` is rounded to the second, so two fast gates tie and the history's order between them is the sha's: of
    # those, the deeper commit (all are ancestors of `sha`: the lane's later one) is the newer source.
    depth = {r["sha"]: int(core.git("rev-list", "--count", r["sha"], cwd=cwd)) for r, _ in out}
    return sorted(out, key=lambda rp: (float(rp[0].get("at") or 0), depth[rp[0]["sha"]]), reverse=True)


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


def touched(part: dict, diff: list[str]) -> set[str] | None:
    """The part's test files `diff` changes; None (all) when it changes a non-test input."""
    tests = {f for f in diff if core.matches(f, part["match"])}
    inputs = part.get("inputs") or part.get("paths") or ["*"]
    return None if any(f not in tests and core.matches(f, inputs) for f in diff) else tests


def split(part: dict, want: list[str], found: list[tuple[dict, dict]], cwd, sha: str) -> tuple[list[str], dict]:
    """The files of `want` to run, and those carried with the sha8 they ran at (the newest source that ran each)."""
    run, carried, seen = [], {}, {}
    for f in want:
        at = next(((r, p) for r, p in found if f not in (p.get("carried_files") or {})
                   and f in (p.get("picked") or [f])), None)  # the newest that ran it
        if at is None:
            run.append(f)
            continue
        r, p = at
        if r["sha"] not in seen:
            diff = core.paths(core.git("diff", "--name-only", "-z", "--no-renames", r["sha"], sha, cwd=cwd))
            seen[r["sha"]] = (red_files(p, gate_history.tracked(r["sha"], cwd)), touched(part, diff))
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
    run, carried = split(part, want, found, config["main"], plan["sha"]) if want else ([], {})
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
            or plan["since"] == plan["sha"] or not (fit := [p for p in plan["parts"] if carries(p)])):
        return
    try:
        ctx = {"code": code_hash(), "compose": compose_hash(config), "now": time.time()}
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
