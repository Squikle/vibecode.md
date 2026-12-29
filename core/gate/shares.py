"""A part's test files cut among hosts (`REFERENCE.md`, "Split"): a part with `"split": ["box", "box2"]` becomes
one part per host, `<part>-<host>`, each running its share through `files_cmd`. Each host's `tests_per_min` in
`.git/vibecode/machine.json` `hosts` sets its share: a file weighs its size in bytes (the kit keeps no per-file test count),
heaviest first, each to the host that would end it soonest. A host with no rate counts as the mean of those given,
else 1. `--no-remote` runs the part whole on this machine, said in its plan line. Why (the source project): two
browser machines each ran the whole suite while the second could have halved it."""
import gate_core as core
import hosts

FIX = f"the owner, or their `build` chat when they ask there, adds it to `hosts` in {core.PLACE} with its `tests_per_min`"


def rate(host: dict, among: list[dict]) -> float:
    """The host's tests a minute (`tests_per_min`); one with none counts as the mean of those given, else 1."""
    given = [float(h["tests_per_min"]) for h in among if h.get("tests_per_min")]
    return float(host.get("tests_per_min") or (sum(given) / len(given) if given else 1.0))


def cut(weights: dict[str, int], among: list[dict]) -> list[list[str]]:
    """The files cut among the hosts by weight over each one's rate: heaviest first, each to the host that would end
    it soonest, a tie to the earlier; every file in one share."""
    rates = [rate(h, among) for h in among]
    load, out = [0.0] * len(among), [[] for _ in among]
    for name in sorted(weights, key=lambda n: (-weights[n], n)):
        i = min(range(len(among)), key=lambda k: ((load[k] + weights[name]) / rates[k], k))
        out[i].append(name)
        load[i] += weights[name]
    return [sorted(x) for x in out]


def targets(part: dict, config: dict) -> list[dict]:
    """The part's `split` hosts; refuses a part that cannot be split, or a host the config lacks, each with its fix."""
    names, where = part.get("split"), f"part {part['name']}: split"
    if not isinstance(names, list) or not names or len(set(names)) < len(names):
        raise SystemExit(f"{where} {names!r}: a list of distinct host names in .kit/ci.json, e.g. [\"box\"]")
    if not (part.get("files_cmd") and part.get("match") and part.get("junit")):
        raise SystemExit(f"{where} needs `files_cmd`, `match` and `junit` on the part in .kit/ci.json")
    out = []
    for name in names:
        try:
            out.append(hosts.named(config, name))
        except hosts.Refused as e:
            raise SystemExit(f"{where}: {e}; or run with --no-remote") from None
        tpm = out[-1].get("tests_per_min")
        if tpm is not None and (isinstance(tpm, bool) or not isinstance(tpm, (int, float)) or tpm <= 0):
            raise SystemExit(f"{where}: host {name} has tests_per_min {tpm!r}: a number over 0 in its `hosts` entry "
                             f"of {core.PLACE}")
    return out


def weights(sha: str, root, match) -> dict[str, int]:
    """Each tracked file of the sha matching `match`, with its size in bytes."""
    out = {}
    for line in core.paths(core.git("ls-tree", "-r", "-l", "-z", sha, cwd=root)):
        meta, _, path = line.partition("\t")
        if core.matches(path, match):
            size = meta.split()[-1]
            out[path] = int(size) if size.isdigit() else 1
    return out


def split(parts: list[dict], config: dict, sha: str, why: dict) -> None:
    """Each plan part with `split` replaced by one part per host with a share of its files (its `--only` files, else
    every tracked file its `match` takes); a host cut to none is left out. `--no-remote`: the part stays, whole."""
    taken = {p["name"] for p in config["parts"]}
    for p in [p for p in parts if p.get("split")]:
        if config.get("no_remote"):
            why[p["name"]] = f"{why.get(p['name'], '')}; split off (--no-remote): runs whole here".lstrip("; ")
            p.pop("split")
            continue
        to = targets(p, config)
        sizes = weights(sha, config["main"], p["match"])
        files = p.get("files") or sorted(sizes)
        if not files:
            raise SystemExit(f"part {p['name']}: split: no tracked file matches its `match` {p['match']!r}")
        at = parts.index(p)
        parts.remove(p)
        shares = [(h, fs) for h, fs in zip(to, cut({f: sizes.get(f, 1) for f in files}, to)) if fs]
        for i, (h, fs) in enumerate(shares):
            name = f"{p['name']}-{h['name']}"
            if name in taken:
                raise SystemExit(f"part {p['name']}: split: {name} is a part of .kit/ci.json already: rename one")
            piece = {k: v for k, v in p.items() if k not in ("split", "pick", "order", "files", "runs")}
            piece.update({"name": name, "host": h["name"], "of": p["name"], "share": f"{len(fs)} of {len(files)}",
                          **({"files": fs} if p.get("files") else {"runs": [fs]})})
            parts.insert(at + i, piece)
            why[name] = f"{why.get(p['name'], '')}; {len(fs)} of {len(files)} files".lstrip("; ")
