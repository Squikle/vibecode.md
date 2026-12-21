"""Tests no machine ran (`tools/ci/README.md`, "Blind tests"). Parts that run one suite on different machines (this
one, a host, a container) share a `suite` name in `ci.json`; a test each of them skipped (its JUnit `<skipped>`, read
by `gate_part.parse_junit` for a part with a `suite`) ran nowhere: BLIND, named in the gate's lines, unless
`blind-ok.json` lists it with its reason. One whose test file this diff changed is NEW-RED: a lane's new test that
runs on no machine is no test. A suite with a part that did not run this gate says `?`: it cannot tell. Why (the
source project): a test skipped on each machine's own grounds read as green on all of them."""
import json
from pathlib import Path

import gate_core as core

OK = core.HERE / "blind-ok.json"  # `{"blind": [{"id", "reason", "date"}]}`: the BLIND ids a gate names only


def listed(path: Path = OK, ref: str = "") -> set[str]:
    """The ids `blind-ok.json` lists (a missing file lists none): at commit `ref` when given (the plan's `lists`: a
    branch's own edit never judges its own gate)."""
    if ref:
        return {item["id"] for item in core.committed_list(OK.name, ref).get("blind", [])}
    if not path.exists():
        return set()
    return {item["id"] for item in json.loads(path.read_text(encoding="utf-8")).get("blind", [])}


def suites(specs: list[dict]) -> dict[str, list[str]]:
    """Each `suite` of `ci.json`'s parts and its parts' names."""
    out: dict[str, list[str]] = {}
    for s in specs:
        if s.get("suite"):
            out.setdefault(s["suite"], []).append(s["name"])
    return out


def blind(parts: list[dict], specs: list[dict], ok: set[str], changed) -> dict | None:
    """The tests every part of a suite skipped, each with its reason per part, `listed` (in `blind-ok.json`) and
    `red` (not listed, and `changed()`, the diff's files, holds its test file: `gate_history.file_of`). `count`: the
    unlisted ones; `unsure`: the suites with a part that did not run (an error, a wait, BUSY, off). None when no part
    has a `suite`."""
    import gate_history
    given = suites(specs)
    if not given:
        return None
    ran, failed = {}, set()
    for p in parts:  # a split part's shares (`shares.py`) are one arm: their skips joined, all of them run
        if "skipped_ids" in p and not any(p.get(k) for k in ("error", "waited", "busy")):
            arm = ran.setdefault(p.get("of") or p["name"], {"name": p.get("of") or p["name"], "skipped_ids": []})
            arm["skipped_ids"] += p["skipped_ids"]
        else:
            failed.add(p.get("of") or p["name"])
    ran = {n: p for n, p in ran.items() if n not in failed}
    out, unsure, files = [], [], None
    for suite, names in sorted(given.items()):
        arms = [ran[n] for n in names if n in ran]
        if not arms and not any((p.get("of") or p["name"]) in names for p in parts):
            continue  # not planned this gate: nothing to tell
        if len(arms) < len(names):
            unsure.append(suite)
            continue
        each = [{i["id"]: i for i in p["skipped_ids"]} for p in arms]
        for test in sorted(set.intersection(*(set(e) for e in each))):
            item = {"suite": suite, "id": test, "reasons": {p["name"]: e[test]["reason"] for p, e in zip(arms, each)},
                    "listed": test in ok, "red": False}
            if not item["listed"]:
                files = changed() if files is None else files
                item["red"] = bool(gate_history.file_of(each[0][test], files))
            out.append(item)
    return {"count": sum(not i["listed"] for i in out), "unsure": unsure, "ids": out}


def judged(verdict: str, found: dict | None) -> str:
    """The gate's verdict with its blind tests: NEW-RED for a `red` one, never lower than it was."""
    if not found or not any(i["red"] for i in found["ids"]):
        return verdict
    return max(verdict, "NEW-RED", key=core.VERDICTS.index)


def text(found: dict | None) -> str:
    """The status line's bit: `blind <n>`, with the suites that cannot tell; "" when no part has a `suite`."""
    if not found:
        return ""
    return f"blind {found['count']}" + (f" (? {', '.join(found['unsure'])})" if found["unsure"] else "")


def lines(found: dict | None) -> list[str]:
    """Each unlisted blind test with its reasons; a red one with its fix."""
    out = []
    for item in (found or {}).get("ids", []):
        if item["listed"]:
            continue
        why = "; ".join(f"{part}: {reason}" for part, reason in item["reasons"].items())
        fix = ("; NEW: this diff changed its file: make it run on one machine, or list it in tools/ci/blind-ok.json "
               "with its reason") if item["red"] else ""
        out.append(f"  BLIND {item['suite']} {item['id']}: skipped on every machine ({why}){fix}")
    for suite in (found or {}).get("unsure", []):
        out.append(f"  BLIND ? {suite}: a part of it did not run, so no test of it can be called blind")
    return out
