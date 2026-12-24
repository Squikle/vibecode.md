"""`kit tell --all "<text>"`: one message to everyone at work on a job, when a rule changed. The coordinator's."""
import hashlib
import os
import sys

import common
from branch import shared, state


def tell(text: str) -> int:
    if not text.strip():
        common.refuse("nothing to tell", 'kit tell --all "<text>"', 2)
    engine, told, missed = common.engine(), [], []
    every = [(b["id"], b["owes"][0]) for b in state.batches() if b["owes"] and b["batch"].get("spawn", True)]
    if os.environ.get("OPENCODE_SESSION_ID") in [engine.session_id(role, name) for name, role in every]:
        common.refuse("kit tell is the coordinator's", "write what others should know into your report")
    key = f"tell:{shared.now()[:10]}:{hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]}"  # run twice, it comes once
    for name, role in every:
        try:
            there = engine.send(engine.session_id(role, name), f"The coordinator, to everyone at work: {text.strip()}", key)
        except common.Refused as e:
            there = False
            print(f"kit: {role} {name}: {e.why}; fix: {e.fix}", file=sys.stderr)
        (told if there else missed).append(f"{role} {name}")
    print(f"TOLD {len(told)}: {', '.join(told) or 'nobody is at work'}")
    if missed:
        print(f"NOT TOLD, no open session: {', '.join(missed)}")
    return 1 if missed else 0
