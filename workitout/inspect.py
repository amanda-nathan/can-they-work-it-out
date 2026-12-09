"""Point this at a CSV you want to check and it writes a starting profile for you.

It is a helper, not a mind reader: it guesses which columns are the counts, which hold the student groups and
grades, how the file marks a hidden cell, and which groups add up to a whole (it checks the arithmetic before it
trusts a split). It prints what it found and writes a profile JSON you can run straight away, then tweak.
"""
from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from itertools import combinations


def _is_int(s: str) -> bool:
    try:
        int(s)
        return True
    except (ValueError, TypeError):
        return False


def _is_float(s: str) -> bool:
    try:
        float(s)
        return True
    except (ValueError, TypeError):
        return False


def _negation(value: str, universe: set[str]) -> str | None:
    """If `value` has a complement in the file (Non-X, Not X, with/without X), return it."""
    for pre in ("Non-", "Non ", "Not "):
        if pre + value in universe:
            return pre + value
        if value.startswith(pre) and value[len(pre):] in universe:
            return value[len(pre):]
    if " with " in value and value.replace(" with ", " without ") in universe:
        return value.replace(" with ", " without ")
    if value.startswith("With ") and "Without " + value[5:] in universe:
        return "Without " + value[5:]
    if value.startswith("Without ") and "With " + value[8:] in universe:
        return "With " + value[8:]
    return None


def inspect_csv(path: str, emit: str | None = None, small_max: int = 5) -> dict:
    rows = list(csv.DictReader(open(path, newline="")))
    if not rows:
        raise SystemExit("empty file")
    cols = list(rows[0])
    ALL = re.compile(r"all\b", re.I)

    # classify each column by what its values look like
    int_frac, float_frac, distinct, has_all, nonint = {}, {}, {}, {}, defaultdict(set)
    for c in cols:
        vals = [r[c] for r in rows if r[c] not in ("", None)]
        n = len(vals) or 1
        int_frac[c] = sum(_is_int(v) for v in vals) / n
        float_frac[c] = sum(_is_float(v) for v in vals) / n
        distinct[c] = len({r[c] for r in rows})
        has_all[c] = any(ALL.match(v.strip()) for v in vals)
        for v in vals:
            if not _is_int(v):
                nonint[c].add(v)

    # a dimension is a small vocabulary (groups, grades) that has an aggregate "All ..." value. That rules out
    # a 1,000-name column that merely contains a school called "All Saints". A numeric column with an "All"
    # value (grade 3-8 plus "All Grades") is a dimension, not a count.
    dim_cols_all = [c for c in cols if has_all[c] and distinct[c] <= 60]
    # counts are whole-number columns that are not dimensions; percentages/averages (floats) are measures, not counts
    int_cols = [c for c in cols if int_frac[c] >= 0.5 and c not in dim_cols_all]
    # markers (how a hidden cell is written) come only from count columns, e.g. an "s" sitting in a level column
    markers = {c: nonint[c] for c in int_cols if 0 < int_frac[c] < 1.0 and nonint[c]}
    marker = next((sorted(ms)[0] for ms in markers.values() if ms), None)
    # key columns identify one table: text columns (not floats, not dimensions)
    cat_cols = [c for c in cols if float_frac[c] < 0.5 and c not in dim_cols_all]

    def ival(r, c):
        return int(r[c]) if _is_int(r[c]) else None

    # total = an integer column equal to the sum of a subset of other integer columns (the outcome counts).
    # Bounded so a wide file with many numeric columns can't blow up: check on a sample of rows, try only the
    # largest columns as the total, and cap how many subsets we test.
    import random
    sample = rows if len(rows) <= 500 else random.Random(0).sample(rows, 500)
    vals = {c: [ival(r, c) for r in sample] for c in int_cols}
    present = {c: [v for v in vals[c] if v is not None] for c in int_cols}
    mean = {c: (sum(present[c]) / len(present[c]) if present[c] else 0) for c in int_cols}
    cand_totals = sorted(int_cols, key=lambda c: mean[c], reverse=True)[:8]

    def fraction_summing(t, parts):
        ok = tot = 0
        for i in range(len(sample)):
            tv = vals[t][i]
            if tv is None:
                continue
            s = 0
            for p in parts:
                pv = vals[p][i]
                if pv is None:
                    break
                s += pv
            else:
                tot += 1
                ok += (s == tv)
        return (ok / tot) if tot >= 5 else 0.0

    best, evals = None, 0           # best = (num_parts, total_col, parts)
    for t in cand_totals:
        others = sorted((c for c in int_cols if c != t and mean[c] <= mean[t] + 1e-9),
                        key=lambda c: mean[c], reverse=True)[:10]
        for k in range(min(len(others), 8), 1, -1):
            if best and k <= best[0]:
                break
            hit = False
            for parts in combinations(others, k):
                evals += 1
                if evals > 8000:
                    break
                if fraction_summing(t, parts) >= 0.95:
                    best, hit = (k, t, list(parts)), True
                    break
            if hit or evals > 8000:
                break
        if evals > 8000:
            break
    if not best:
        raise SystemExit("could not find count columns that add up to a total. This file may be in a wide layout "
                         "(groups as columns) or publish percentages, not counts; set level_columns/total_column "
                         "by hand, or use `prep` to reshape it first.")
    _, total_col, level_cols = best

    # dimensions and their aggregate ("All ...") value
    dims, wholes = {}, {}
    for c in dim_cols_all:
        vals = {r[c] for r in rows if r[c] not in ("", None)}
        dims[c] = sorted(vals)
        wholes[c] = next(v for v in vals if ALL.match(v.strip()))
    key_cols = [c for c in cat_cols if c not in dims]

    # the group dimension is the one with the most values; a grade-like dimension has few
    dim_cols = sorted(dims, key=lambda c: len(dims[c]), reverse=True)
    dim_names = {}
    for c in dim_cols:
        dim_names[c] = "group" if len(dims[c]) == max(len(dims[d]) for d in dims) else "grade"

    # candidate splits, each checked against the arithmetic before we keep it
    index = defaultdict(dict)  # (key tuple, dim->value) rolled up per table+context handled loosely below
    def table_key(r):
        return tuple(r[c] for c in key_cols)

    cells = defaultdict(dict)
    for r in rows:
        cells[table_key(r)][tuple(r[dc] for dc in dim_cols)] = r

    def verify(dim_col, whole_val, part_vals):
        d = dim_cols.index(dim_col)
        ok = seen = 0
        for tk, cmap in cells.items():
            ctxs = {tuple(k[i] for i in range(len(dim_cols)) if i != d) for k in cmap}
            for ctx in ctxs:
                def mk(v):
                    kk = [None] * len(dim_cols)
                    kk[d] = v
                    for pos, i in zip(ctx, [i for i in range(len(dim_cols)) if i != d]):
                        kk[i] = pos
                    return tuple(kk)
                w = cmap.get(mk(whole_val))
                ps = [cmap.get(mk(v)) for v in part_vals]
                if w is None or any(p is None for p in ps):
                    continue
                wv = ival(w, total_col)
                pv = [ival(p, total_col) for p in ps]
                if wv is None or any(x is None for x in pv):
                    continue
                seen += 1
                ok += (sum(pv) == wv)
        # Trust a split once enough tables reconcile. The floor is low because a group split is only ever
        # checked on a NAME-matched complement (Non-X / Without-X), already a strong prior; a few consistent
        # tables then confirm it. A big file clears this many times over; a small one no longer loses a real pair.
        return seen >= 8 and ok / seen >= 0.95, seen

    splits, placed, leftover = [], set(), []
    for dc in dim_cols:
        whole_val = wholes[dc]
        values = [v for v in dims[dc] if v != whole_val]
        if dim_names[dc] == "grade":
            good, n = verify(dc, whole_val, values)
            if good:
                splits.append({"dimension": "grade", "whole": whole_val, "parts": values})
                placed.update(values)
            continue
        uni = set(values)
        for v in values:
            if v in placed:
                continue
            neg = _negation(v, uni)
            if neg and neg not in placed:
                good, n = verify(dc, whole_val, [v, neg])
                if good:
                    splits.append({"dimension": "group", "whole": whole_val, "parts": [v, neg]})
                    placed.update({v, neg})
        leftover += [v for v in values if v not in placed and dim_names[dc] == "group"]

    profile = {
        "name": path.rsplit("/", 1)[-1],
        "key_columns": key_cols,
        "dim_columns": {dim_names[c]: c for c in dim_cols},
        "level_columns": level_cols,
        "total_column": total_col,
        "suppressed_marker": marker,
        "small_max": small_max,
        "splits": splits,
    }

    print(f"\nLooked at {path} ({len(rows):,} rows)")
    print(f"  counts: {level_cols}  add up to  {total_col}")
    print(f"  dimensions: " + ", ".join(f'{dim_names[c]}="{c}"' for c in dim_cols))
    print(f"  table is one: {key_cols}")
    print(f"  hidden cells are marked: {marker!r}" if marker else "  hidden cells: shown by a missing row (no marker found)")
    print(f"  splits verified by arithmetic: {len(splits)}")
    for s in splits:
        print(f"      {s['whole']} = {' + '.join(s['parts'])}")
    if leftover:
        print(f"  groups left to arrange into splits yourself ({len(leftover)}): {leftover}")
    print(f"\n  set small_max to the size your release suppresses at (using {small_max}).")
    if emit:
        json.dump(profile, open(emit, "w"), indent=2)
        print(f"  wrote profile: {emit}")
        print(f"  run:  canworkitout check {path} --profile {emit}")
    return profile
