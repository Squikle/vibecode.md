"""The tick part's commands: `kit tick once | mode <rule|all> off|live | resume <id>|main`."""
import common
from tick import run

USAGE = "kit tick once | mode <rule|all> off|live | resume <id>|main"


def main(argv: list[str]) -> int:
    word, *rest = argv[1:] or [""]
    if word == "once" and not rest:
        return run.once()
    if word == "mode" and len(rest) == 2:
        return run.set_mode(*rest)
    if word == "apart" and rest[:1] == ["habits"]:  # nothing else: the guard sees only `kit tick`, not what comes behind it
        return run.apart(*rest)
    if word == "resume" and len(rest) == 1:
        return run.resume(*rest)
    common.refuse(f"cannot read {' '.join(argv)!r}", USAGE, 2)
