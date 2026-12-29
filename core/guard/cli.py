"""`kit level`: which review a batch needs. `kit settings back`: the settings as last saved. `kit waits`: who waits for a provider (README.md beside this file)."""
import argparse

from guard import level, settings_back, waits


def main(argv: list[str]) -> int:
    if argv[0] == "waits":
        return waits.main(argv)
    if argv[0] == "settings":
        return settings_back.main(argv)
    ap = argparse.ArgumentParser(prog="kit level")
    ap.add_argument("batch")
    way = ap.add_mutually_exclusive_group()
    way.add_argument("--raise", dest="up", choices=level.LEVELS[1:], help="free, and it stays")
    way.add_argument("--lower", dest="down", choices=level.LEVELS[1:-1], help="the coordinator's; gone with the next commit. No level goes unread")
    ap.add_argument("--why", help="needed to lower")
    a = ap.parse_args(argv[1:])
    return level.level(a.batch, a.up, a.down, a.why)
