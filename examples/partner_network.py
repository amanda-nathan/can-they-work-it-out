"""A correction can leak. A made-up network of twelve organizations, each either "on track" or not.

Last week a dashboard told partners that 7 of 11 organizations were on track. That number was wrong: it counted
a test account and an organization that had not agreed to be counted. This week the corrected number is ready.
Is it safe to show partners the corrected count, and which version of it?

Run:  python3 examples/partner_network.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from workitout import Network  # noqa: E402

sharing = ["Alder", "Birch", "Cedar", "Dogwood", "Elm", "Fir", "Ginkgo", "Hazel", "Juniper"]   # agreed to be counted
members = sharing + ["Test Account", "Not Sharing Org", "Not Started Org"]
net = Network(members)

# What a partner (Alder's director) already has: its own result, and last week's wrong number.
net.already_knows("Alder", "Alder", 1)
net.publish("Alder", "last week: 7 of 11 on track", sharing + ["Test Account", "Not Sharing Org"], 7)
print("After last week's number alone, Alder can work out:", net.can_work_out("Alder") or "nothing")

# Option A: show the corrected count and say which rows were removed.
leak = net.safe_to_publish("Alder", "corrected: 5 of 9, after removing the test account and the org that isn't sharing", sharing, 5)
print("\nOption A, corrected count with the removed rows listed. Alder could now work out:")
for who, value in leak.items():
    print(f"   {who}: {'on track' if value else 'not on track'}")

# Option B: show the corrected count for the nine, without saying how last week's eleven were made up.
# The reader no longer knows which members were in last week's number, so the two cannot be subtracted.
net_b = Network(members)
net_b.already_knows("Alder", "Alder", 1)
leak_b = net_b.safe_to_publish("Alder", "corrected: 5 of 9 sharing organizations", sharing, 5)
print("\nOption B, corrected count that starts from the sharing organizations. Alder could now work out:", leak_b or "nothing")
print("\nNeither number leaks alone. The pair does, when the reader can tell what changed between them.")
