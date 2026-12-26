"""`kit restart`: OpenCode restarts, and everybody goes on where they stood."""
import argparse

import common
from restart import restart

HELP = """kit restart: OpenCode restarts, and everybody goes on where they stood. Only the coordinator, only on the owner's words.

  kit restart --dry                              names what it would cut, by project; restarts nothing
  kit restart --words "<their words>" [--in <min>]
                                                 restarts in <min> minutes (2 without it, 1 to 120)
  kit restart --off                              calls off one that is asked for and has not begun to cut

One OpenCode serves every project on this machine, so it cuts the agents of all of them. A cut turn OpenCode takes up by itself. A
session that waits for a command in the background would wait for ever. So each session whose command was cut is told which one, and
that its program may still run. Who was cut, and how each went
on, comes to the chat that asked. If OpenCode does not come up, .work/kit/restart-failed.txt opens on the screen. Was the restart
itself cut off half-way, the same command finishes it: nothing is cut twice, nobody is told twice."""


class Args(argparse.ArgumentParser):
    def error(self, message):
        common.refuse(message, "kit restart --help", 2)


def _minutes(text):
    if not (text.isascii() and text.isdigit() and 1 <= int(text) <= 120):
        raise argparse.ArgumentTypeError("1 to 120 minutes")
    return int(text)


def main(argv):
    if argv[1:] == ["--job"]:  # the process outside OpenCode, started by `restart.ask`
        return restart.job()
    args = Args(prog="kit restart", add_help=False, allow_abbrev=False)
    args.add_argument("--in", dest="minutes", type=_minutes, default=2)
    args.add_argument("--words")
    args.add_argument("--dry", action="store_true")
    args.add_argument("--off", action="store_true")
    args.add_argument("-h", "--help", action="store_true")
    got = args.parse_args(argv[1:])
    if got.help:
        print(HELP)
        return 0
    return restart.ask(got.minutes, got.words, got.dry, got.off)
