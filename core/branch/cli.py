"""The commands of `branch/`: a batch from start to merged. `argv[0]` is the command's own word."""
import common


def main(argv: list[str]) -> int:
    common.refuse(f"kit {argv[0]}: not built", "wait for the branch lane", 2)
