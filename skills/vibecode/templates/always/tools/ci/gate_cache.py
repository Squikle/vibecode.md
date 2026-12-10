"""The gate's part reuse (`tools/ci/README.md`, "Reuse"): a part that ran whole and GREEN on the same inputs, with the
same gate code, config, options and planned part, under `MAX_AGE_S` ago and in the same ship series, does not run
again; the gate shows it `reused <sha8> <age>`. A green part holds no red, so the cache never holds a judgement.

The key: the context (the hash of the running `tools/ci` without `known-reds.json` and `blind-ok.json`, the docker
compose file, the whole config, the plan's options, the planned part without its cap and its order, `only` or `full`),
then the hash of the part's inputs at the sha (each tracked file matching its `inputs` globs, else its `paths`, by its
blob id): `.work/ci/cache/<context>-<inputs>.json`, one file per key, written to a temp file and renamed. Stored: a
part that ran whole and GREEN on this machine; never one with a red, an error, a wait, BUSY, a stop, a cap (`capped`),
old reds or a reuse. An `--only` run may reuse a full run's part, never the other way. Config `"cache": false`: off;
`gate.py run --fresh`: reads nothing, stores what runs. A cache fault is a miss, never the gate's error. Imports
`gate_core` only."""
import hashlib
import json
import os
import time
from pathlib import Path

import gate_core as core

VERSION = 1
MAX_AGE_S = 12 * 3600  # reuse a part under 12 h old, in the same ship series
SWEEP_S = 2 * MAX_AGE_S  # an entry past this is deleted by the next gate that stores one
TMP_S = 3600  # a temp file this old is a dead writer's
JUDGE_ONLY = ("known-reds.json", "blind-ok.json")  # in `tools/ci`: a change judges anew, runs nothing
NOT_GREEN = ("reds", "failed", "error", "waited", "busy", "stopped", "capped", "old", "new", "known", "unjudged",
             "reused", "carried")
VOLATILE = ("stop", "runs", "ordered", "try_locks")  # a part's keys set per gate: the cap, the order, `--stack`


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
    for line in core.git("ls-tree", "-r", sha, cwd=cwd).splitlines():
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
        self.config, self.plan, self.hits, self.keys = config, plan, {}, {}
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
            self.keys[part["name"]] = f"{key_of(self.ctx, config, plan, part, self.mode)}-{inputs}"
            if config.get("cache") == "fresh":
                continue
            looks = [self.keys[part["name"]]]
            if self.mode == "only":
                looks.append(f"{key_of(self.ctx, config, plan, part, 'full')}-{inputs}")
            if hit := self.find(looks):
                self.hits[part["name"]] = hit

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
