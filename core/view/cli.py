"""The commands of view: `kit view`, `kit menu`, `kit ask`. `argv[0]` is the command's own word."""
import common


def main(argv):
    if argv[0] == "ask":
        from view import ask
        return ask.main(argv)
    if argv[0] == "view":
        from view import show
        return show.main(argv)
    common.refuse(f"kit {argv[0]}: not built", "wait for the view lane", 2)
