"""A small network of members (partner organizations, schools) and the numbers shown to each audience over time.

Use it before publishing: add what an audience has already seen, add what you are about to show them, and ask
whose value they could now work out. An old number and its correction are checked together, because the reader
has both.
"""
from __future__ import annotations

from .solver import Problem


class Network:
    def __init__(self, members: list[str], lo: int = 0, hi: int = 1):
        """Each member has one hidden whole number. The default is yes/no: 1 if the member has the result."""
        self.members, self.lo, self.hi = list(members), lo, hi
        self.shown: dict[str, list[tuple[str, frozenset[str], int]]] = {}
        self.knows: dict[str, dict[str, int]] = {}

    def already_knows(self, audience: str, member: str, value: int) -> None:
        """Something the audience knows without being told, such as its own result."""
        self.knows.setdefault(audience, {})[member] = value

    def publish(self, audience: str, label: str, counted: list[str], total: int) -> None:
        """Record a number shown to this audience: `total` of the `counted` members have the result."""
        unknown = set(counted) - set(self.members)
        if unknown:
            raise ValueError(f"not in the network: {sorted(unknown)}")
        self.shown.setdefault(audience, []).append((label, frozenset(counted), total))

    def can_work_out(self, audience: str) -> dict[str, int]:
        """Members whose value this audience can now determine, beyond what it already knew."""
        p = Problem()
        known = self.knows.get(audience, {})
        for m in self.members:
            p.unknown(m, known.get(m, self.lo), known.get(m, self.hi))
        for _, counted, total in self.shown.get(audience, []):
            p.equation({m: 1 for m in counted}, total)
        return {m: v for m, v in p.exposed().items() if m not in known}

    def safe_to_publish(self, audience: str, label: str, counted: list[str], total: int) -> dict[str, int]:
        """What this one extra number would newly let the audience work out. Empty means safe. Nothing is recorded."""
        before = self.can_work_out(audience)
        self.publish(audience, label, counted, total)
        try:
            after = self.can_work_out(audience)
        finally:
            self.shown[audience].pop()
        return {m: v for m, v in after.items() if m not in before}
