"""`kit follow`: a second computer has the newest merged version."""
import common
from follow import push

USAGE = "kit follow kick | run [--dry] | status"


def main(argv):
    word = " ".join(argv[1:])
    if word in ("-h", "--help"):
        print(f"{USAGE}\n\n{push.__doc__}\nTo switch it on: {push.fix()}")
        return 0
    if word == "kick":
        print(f"FOLLOW {push.kick()}")
        return 0
    if word not in ("run", "run --dry", "status"):
        common.refuse(f"cannot read {' '.join(argv)!r}", USAGE, 2)
    if word == "status" and not push.places():
        print(f"FOLLOW off on this machine; to switch it on: {push.fix()}")
        return 0
    if word == "run":
        push.run()
    lines, good = (push.dry(), True) if word == "run --dry" else push.status()
    if not lines:
        common.refuse("no second place is named on this machine", push.fix(), 2)
    print("\n".join(f"FOLLOW {'would run: ' * (word == 'run --dry')}{x}" for x in lines))
    return 0 if good else 1
