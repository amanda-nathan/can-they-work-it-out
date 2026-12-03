"""Check an AI assistant's draft answer before a person approves it.

The assistant answers questions for one member of a small network. Staff review every draft. This is the
automatic warning for the reviewer: would the numbers in this draft, added to what the asker has already been
told, let them work out another member's result?

Run:  python3 examples/assistant_draft.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from workitout import Network  # noqa: E402

members = ["Alder", "Birch", "Cedar", "Dogwood"]
net = Network(members)
net.already_knows("Alder", "Alder", 1)
net.publish("Alder", "network page: 3 of 4 on track", members, 3)

drafts = {
    "Across the network, 3 of 4 organizations are on track.": (members, 3),
    "Among the other organizations in your region, 2 of 2 are on track.": (["Birch", "Cedar"], 2),
    "Leaving your organization out, 2 of the other 3 are on track.": (["Birch", "Cedar", "Dogwood"], 2),
}
for text, (counted, total) in drafts.items():
    leak = net.safe_to_publish("Alder", text, counted, total)
    verdict = "HOLD: reveals " + ", ".join(f"{m} ({'on track' if v else 'not on track'})" for m, v in leak.items()) if leak else "ok"
    print(f"{verdict:60s} <- {text}")
