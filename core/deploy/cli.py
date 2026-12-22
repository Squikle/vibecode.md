"""`kit deploy`, `kit status`: the kit's copy in a project."""
import common


def main(argv):
    common.refuse(f"kit {argv[0]}: not built", "wait for the engine lane", 2)
