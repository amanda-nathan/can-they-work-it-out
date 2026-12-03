"""The core question: which unknown whole numbers are pinned to one value by what has been published?

Each published number is an equation over unknowns (a total equals the sum of its parts). Each unknown has a
known range (a hidden count of 1 to 5 students, a yes or no for one partner). An unknown is *exposed* when every
set of values that fits all the equations gives it the same value.

Two passes, both sound: anything reported as exposed really is.
  1. Tighten ranges one equation at a time (plain subtraction, plus "the rest must all be zero").
  2. For what is left, ask a linear solver for each unknown's smallest and largest possible value across all the
     equations together. This catches cases no single subtraction shows.
The second pass ignores that values are whole numbers except when rounding the result, so it can miss a few
exposures that only whole-number reasoning finds. It never invents one.
"""
from __future__ import annotations

import math
from collections import defaultdict

import numpy as np
from scipy.optimize import linprog

EPS = 1e-7


class Infeasible(Exception):
    """The published numbers contradict each other, so nothing can be concluded from them."""


class Problem:
    def __init__(self):
        self.lo: dict[str, int] = {}
        self.hi: dict[str, int] = {}
        self.eqs: list[tuple[dict[str, float], float]] = []

    def unknown(self, name: str, lo: int, hi: int) -> str:
        """An unknown whole number between lo and hi. Declaring it again narrows the range."""
        self.lo[name] = max(lo, self.lo.get(name, lo))
        self.hi[name] = min(hi, self.hi.get(name, hi))
        if self.lo[name] > self.hi[name]:
            raise Infeasible(name)
        return name

    def equation(self, terms: dict[str, float], total: float) -> None:
        """sum(coef * unknown) == total. Every unknown must already be declared."""
        self.eqs.append(({v: c for v, c in terms.items() if c}, total))

    # ---- pass 1: one equation at a time -------------------------------------------------------------
    def _propagate(self) -> None:
        changed = True
        while changed:
            changed = False
            for terms, total in self.eqs:
                low = sum(c * (self.lo[v] if c > 0 else self.hi[v]) for v, c in terms.items())
                high = sum(c * (self.hi[v] if c > 0 else self.lo[v]) for v, c in terms.items())
                if low > total + EPS or high < total - EPS:
                    raise Infeasible(terms)
                for v, c in terms.items():
                    mine_low = c * (self.lo[v] if c > 0 else self.hi[v])
                    mine_high = c * (self.hi[v] if c > 0 else self.lo[v])
                    a, b = (total - (high - mine_high)) / c, (total - (low - mine_low)) / c
                    new_lo, new_hi = math.ceil(min(a, b) - EPS), math.floor(max(a, b) + EPS)
                    if new_lo > self.lo[v]:
                        self.lo[v], changed = new_lo, True
                    if new_hi < self.hi[v]:
                        self.hi[v], changed = new_hi, True
                    if self.lo[v] > self.hi[v]:
                        raise Infeasible(v)

    # ---- pass 2: all equations together -------------------------------------------------------------
    def _components(self):
        """Groups of unknowns that share equations, so each linear problem stays small."""
        parent = {v: v for v in self.lo}

        def find(v):
            while parent[v] != v:
                parent[v] = parent[parent[v]]
                v = parent[v]
            return v

        for terms, _ in self.eqs:
            free = [v for v in terms if self.lo[v] < self.hi[v]]
            for v in free[1:]:
                parent[find(v)] = find(free[0])
        groups = defaultdict(list)
        for v in self.lo:
            if self.lo[v] < self.hi[v]:
                groups[find(v)].append(v)
        return list(groups.values())

    def _solve_component(self, names: list[str]) -> None:
        index = {v: i for i, v in enumerate(names)}
        rows, rhs = [], []
        for terms, total in self.eqs:
            if not any(v in index for v in terms):
                continue
            row = np.zeros(len(names))
            fixed = 0.0
            for v, c in terms.items():
                if v in index:
                    row[index[v]] = c
                else:
                    fixed += c * self.lo[v]          # already pinned
            rows.append(row)
            rhs.append(total - fixed)
        if not rows:
            return
        A, b = np.array(rows), np.array(rhs)
        bounds = [(self.lo[v], self.hi[v]) for v in names]
        for v in names:
            if self.lo[v] == self.hi[v]:
                continue
            c = np.zeros(len(names))
            c[index[v]] = 1
            lo = linprog(c, A_eq=A, b_eq=b, bounds=bounds, method="highs")
            hi = linprog(-c, A_eq=A, b_eq=b, bounds=bounds, method="highs")
            if lo.status == 2 or hi.status == 2:
                raise Infeasible(v)
            if lo.status == 0:
                self.lo[v] = max(self.lo[v], math.ceil(lo.fun - 1e-6))
            if hi.status == 0:
                self.hi[v] = min(self.hi[v], math.floor(-hi.fun + 1e-6))
            if self.lo[v] > self.hi[v]:
                raise Infeasible(v)
            bounds[index[v]] = (self.lo[v], self.hi[v])

    def solve(self, deep: bool = True) -> dict[str, tuple[int, int]]:
        """The tightest range found for every unknown. lo == hi means a reader can work it out."""
        self._propagate()
        if deep:
            for names in self._components():
                self._solve_component(names)
            self._propagate()
        return {v: (self.lo[v], self.hi[v]) for v in self.lo}

    def range_of(self, terms: dict[str, float]) -> tuple[float, float]:
        """Smallest and largest value a combination of unknowns can take, such as "level 3 plus level 4".

        Call solve() first. This is what the published numbers already imply about a hidden total.
        """
        names = sorted({v for group in self._components() for v in group if any(t in group for t in terms)})
        fixed = sum(c * self.lo[v] for v, c in terms.items() if self.lo[v] == self.hi[v])
        free = {v: c for v, c in terms.items() if self.lo[v] < self.hi[v]}
        if not free:
            return fixed, fixed
        index = {v: i for i, v in enumerate(names)}
        rows, rhs = [], []
        for eq, total in self.eqs:
            if not any(v in index for v in eq):
                continue
            row = np.zeros(len(names))
            known = 0.0
            for v, c in eq.items():
                if v in index:
                    row[index[v]] = c
                else:
                    known += c * self.lo[v]
            rows.append(row)
            rhs.append(total - known)
        c = np.zeros(len(names))
        for v, coef in free.items():
            c[index[v]] = coef
        bounds = [(self.lo[v], self.hi[v]) for v in names]
        kw = dict(A_eq=np.array(rows), b_eq=np.array(rhs)) if rows else {}
        lo = linprog(c, bounds=bounds, method="highs", **kw)
        hi = linprog(-c, bounds=bounds, method="highs", **kw)
        if lo.status != 0 or hi.status != 0:
            raise Infeasible(terms)
        return fixed + math.ceil(lo.fun - 1e-6), fixed + math.floor(-hi.fun + 1e-6)

    def exposed(self, deep: bool = True) -> dict[str, int]:
        return {v: lo for v, (lo, hi) in self.solve(deep).items() if lo == hi}
