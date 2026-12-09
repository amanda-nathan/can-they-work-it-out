"""Check a data release before you publish it.

You give it a release as a tidy CSV (one row per table, group and grade) and a short profile that
says which columns are what and which groups add up to a whole. It reports how many suppressed small
groups a reader could still work out by subtracting the numbers you published, suggests the fewest
extra cells to hide so they can't, and drafts a methodology line for your release notes.

It reports counts and cell locations (which table and group) and how to fix them. It never prints the
recovered values of a hidden group: the whole point is to protect those, not to write them down.
"""
from __future__ import annotations

import csv
import json
import importlib.resources as res
from collections import defaultdict
from dataclasses import dataclass, field
from typing import NamedTuple

from .solver import Problem, Infeasible


class Location(NamedTuple):
    """Where a small group leaked. Counts and position only: the recovered values are never stored."""
    key: tuple          # the table, in profile.key_columns order
    cell_key: tuple     # the group/grade cell, in profile.dim_columns order
    size: int           # the recovered head count (1 .. small_max); never the level breakdown
    recoverable_by: str # "subtraction" (plain All-minus-one) or "system" (falls out of solving several partitions)


# --------------------------------------------------------------------------- profiles
@dataclass
class Profile:
    name: str
    key_columns: list[str]            # columns that identify one self-contained table (e.g. a school)
    dim_columns: dict[str, str]       # logical dimension -> csv column, e.g. {"grade": "grade", "group": "student_category"}
    level_columns: list[str]          # the parts each count splits into (e.g. the four achievement levels)
    total_column: str | None          # the group's tested count, if the file publishes it
    splits: list[dict]                # [{"dimension": "group", "whole": "All Students", "parts": [...]}, ...]
    small_max: int                    # a group this size or smaller is one the release meant to hide
    suppressed_marker: str | None = None   # a value in level_columns meaning "hidden here" (else: a missing row is hidden)
    row_filter: dict = field(default_factory=dict)  # only read rows matching these column==value pairs
    same_people_across: list[str] = field(default_factory=list)  # key columns that re-measure the same people
    #   (e.g. subject): a lone child leaks once per subject but is one child, so these are collapsed when
    #   counting distinct children.

    @property
    def hides_by_omission(self) -> bool:
        return self.suppressed_marker is None


def load_profile(name_or_path: str) -> Profile:
    """A built-in profile by name (e.g. "demo"), or a path to your own profile JSON."""
    try:
        text = res.files("workitout.profiles").joinpath(f"{name_or_path}.json").read_text()
    except (FileNotFoundError, ModuleNotFoundError):
        text = open(name_or_path).read()
    return Profile(**json.loads(text))


# --------------------------------------------------------------------------- reading the file
@dataclass
class Cell:
    levels: dict[str, int | None]     # level -> count, or None where hidden
    total: int | None                 # tested count, or None where unknown
    present: bool                     # was there a row for it at all
    hidden: bool                      # is it one the release withheld

    @property
    def known(self) -> bool:
        return self.present and not self.hidden


def read_tables(csv_path: str, prof: Profile) -> dict[tuple, dict[tuple, Cell]]:
    """Group the file into one table per key. A cell is keyed by its dimension values in prof.dim_columns order."""
    dims = list(prof.dim_columns)
    tables: dict[tuple, dict[tuple, Cell]] = defaultdict(dict)
    with open(csv_path, newline="") as f:
        for r in csv.DictReader(f):
            if any(r.get(c) != v for c, v in prof.row_filter.items()):
                continue
            key = tuple(r[c] for c in prof.key_columns)
            cell_key = tuple(r[prof.dim_columns[d]] for d in dims)
            marked = prof.suppressed_marker is not None and r[prof.level_columns[0]] == prof.suppressed_marker
            levels = {lv: (None if marked else int(r[lv])) for lv in prof.level_columns}
            total = None
            if prof.total_column and r.get(prof.total_column) not in (None, "", prof.suppressed_marker):
                total = int(r[prof.total_column])
            tables[key][cell_key] = Cell(levels=levels, total=total, present=True, hidden=marked)
    return tables


# --------------------------------------------------------------------------- the check
def _split_instances(cells: dict[tuple, Cell], dims: list[str], split: dict):
    """Every place this split applies: (whole cell_key, [part cell_keys]) holding the other dimensions fixed."""
    d = dims.index(split["dimension"])
    others = [i for i in range(len(dims)) if i != d]
    contexts = {tuple(k[i] for i in others) for k in cells}
    for ctx in contexts:
        def make(value):
            kk = [None] * len(dims)
            kk[d] = value
            for pos, i in zip(ctx, others):
                kk[i] = pos
            return tuple(kk)
        yield make(split["whole"]), [make(p) for p in split["parts"]]


def _build(cells: dict[tuple, Cell], dims: list[str], prof: Profile):
    """One table as unknowns (the hidden cells' levels) and equations (each published whole = sum of its parts)."""
    p = Problem()
    hidden: set[tuple] = set()

    def ensure_unknowns(ck: tuple):
        if ck not in hidden:
            hidden.add(ck)
            cap = cells[ck].total if ck in cells and cells[ck].total is not None else 10**7
            for lv in prof.level_columns:
                p.unknown(f"{ck}|{lv}", 0, cap)
            cell = cells.get(ck)
            if cell and cell.total is not None:
                p.equation({f"{ck}|{lv}": 1 for lv in prof.level_columns}, cell.total)

    def is_unknown_cell(ck: tuple) -> bool:
        """A cell a reader has to solve for: a listed-but-hidden row, or a missing row in a release that hides
        by omission. A missing row in a release that marks its hidden rows just means nobody was tested there."""
        c = cells.get(ck)
        if c is not None:
            return c.hidden
        return prof.hides_by_omission

    # cells the file marked hidden but still listed (total known) -> unknown levels
    for ck, cell in cells.items():
        if cell.hidden:
            ensure_unknowns(ck)

    for split in prof.splits:
        for whole, parts in _split_instances(cells, dims, split):
            members = [(whole, -1.0)] + [(pk, 1.0) for pk in parts]   # parts - whole == 0, cell by cell
            # only trust this split where the tested counts reconcile exactly. A signed-sum of the tested
            # counts that isn't zero means it isn't a clean partition here (a rounding artifact, an overlapping
            # category), so using it would be unsound. Skip it unless every member's size is known.
            tsum, all_known = 0, True
            for ck, sign in members:
                c = cells.get(ck)
                if c is not None and c.total is not None:
                    tsum += sign * c.total
                elif c is None and not prof.hides_by_omission:
                    pass                      # absent, marks-hidden release -> nobody tested -> 0
                else:
                    all_known = False
            if all_known and tsum != 0:
                continue
            for ck, _ in members:
                if is_unknown_cell(ck):
                    ensure_unknowns(ck)
            for lv in prof.level_columns:
                terms: dict[str, float] = defaultdict(float)
                rhs = 0.0
                for ck, sign in members:
                    if ck in hidden:
                        terms[f"{ck}|{lv}"] += sign
                    else:
                        c = cells.get(ck)
                        rhs -= sign * (c.levels[lv] if c is not None else 0)   # absent -> 0
                if terms:
                    p.equation(dict(terms), rhs)
    return p, hidden


def _is_unknown_cell(cells: dict[tuple, Cell], ck: tuple, prof: Profile) -> bool:
    """A cell a reader has to solve for (same rule _build uses): a listed-but-hidden row, or a missing
    row in a release that hides by omission. A missing row in a marks-hidden release is just nobody tested."""
    c = cells.get(ck)
    if c is not None:
        return c.hidden
    return prof.hides_by_omission


def _instance_reconciles(cells: dict[tuple, Cell], whole: tuple, parts: list[tuple], prof: Profile) -> bool:
    """Does this split instance's published tested counts net to zero (whole == sum of parts)? If not,
    _build refuses to use it, so it isn't a path a reader could trust either. Matches _build's guard."""
    tsum, all_known = 0, True
    for ck, sign in [(whole, -1.0)] + [(p, 1.0) for p in parts]:
        c = cells.get(ck)
        if c is not None and c.total is not None:
            tsum += sign * c.total
        elif c is None and not prof.hides_by_omission:
            pass
        else:
            all_known = False
    return not (all_known and tsum != 0)


def _subtractable_cells(cells: dict[tuple, Cell], dims: list[str], prof: Profile) -> set[tuple]:
    """Hidden cells a reader could get by plain All-minus-one arithmetic: the sole unknown in some single
    reconciling split. Computed once per table. A small exposed cell NOT in this set was recovered only by
    solving several overlapping partitions together, which still defeats pairwise/complementary suppression
    (hiding both halves of a pair is not enough); the report calls that "system".
    """
    out: set[tuple] = set()
    for split in prof.splits:
        for whole, parts in _split_instances(cells, dims, split):
            if not _instance_reconciles(cells, whole, parts, prof):
                continue
            unknown = [m for m in [whole] + parts if _is_unknown_cell(cells, m, prof)]
            if len(unknown) == 1:
                out.add(unknown[0])
    return out


@dataclass
class Report:
    profile: str
    tables: int = 0
    tables_with_hidden: int = 0
    tables_skipped: int = 0               # published numbers disagreed; nothing concluded
    hidden_groups: int = 0
    exposed_groups: int = 0               # every level worked out
    small_exposed: int = 0                # ... and the group is small enough that it was meant to be hidden
    single_student: int = 0               # single-student group-cells (same child can appear in several)
    distinct_single_student: int = 0      # ... collapsed to distinct children (repeated subjects counted once)
    by_size: dict[int, int] = field(default_factory=dict)
    by_mechanism: dict[str, int] = field(default_factory=dict)  # small exposed groups split by how they leak
    locations: list[Location] = field(default_factory=list)     # small exposed groups; recovered values never stored
    fix_cells: int = 0                    # extra cells a greedy fix would suppress to close every small leak

    @property
    def verdict(self) -> str:
        """A one-word answer for a release owner. Not every file has this vulnerability, and that is fine."""
        if self.tables == 0:
            return "DOESN'T FIT"            # nothing matched the profile; wrong file or wrong profile
        if self.small_exposed > 0:
            return "EXPOSED"                # at least one small group the release meant to hide can be worked out
        if self.tables_with_hidden == 0:
            return "DOESN'T FIT"            # no suppressed groups found to test against
        if self.tables_skipped >= self.tables_with_hidden:
            return "DOESN'T FIT"            # the partitions never reconciled; the tool refuses to guess
        return "CLEAN"                      # the file has suppression and nothing small is recoverable

    @property
    def verdict_detail(self) -> str:
        v = self.verdict
        if v == "EXPOSED":
            return (f"{self.small_exposed:,} small group(s) the release meant to protect can be recovered "
                    f"from what you published.")
        if v == "CLEAN":
            return "This file has suppression and nothing small can be worked out on this check."
        if self.tables == 0:
            return "No rows matched the profile. This file or profile does not fit the checker."
        if self.tables_with_hidden == 0:
            return "No suppressed small groups were found, so there is nothing of this kind to recover here."
        return ("The published partitions did not reconcile, so the checker cannot analyze this file "
                "rather than guess. It does not fit.")


def check_release(csv_path: str, prof: Profile, suggest_fix: bool = True) -> Report:
    dims = list(prof.dim_columns)
    rep = Report(profile=prof.name)
    by_size: dict[int, int] = defaultdict(int)
    by_mech: dict[str, int] = defaultdict(int)
    drop = [i for i, c in enumerate(prof.key_columns) if c in prof.same_people_across]
    distinct_singles: set[tuple] = set()    # (key without repeated-measure cols, grade, group)
    for key, cells in read_tables(csv_path, prof).items():
        rep.tables += 1
        p, hidden = _build(cells, dims, prof)
        if not hidden:
            continue
        rep.tables_with_hidden += 1
        try:
            found = p.exposed()
        except Infeasible:
            rep.tables_skipped += 1
            continue
        subtractable = _subtractable_cells(cells, dims, prof)
        for ck in hidden:
            names = [f"{ck}|{lv}" for lv in prof.level_columns]
            if not all(n in found for n in names):
                rep.hidden_groups += 1
                continue
            rep.hidden_groups += 1
            rep.exposed_groups += 1
            total = sum(found[n] for n in names)
            if 1 <= total <= prof.small_max:
                rep.small_exposed += 1
                by_size[total] += 1
                mech = "subtraction" if ck in subtractable else "system"
                by_mech[mech] += 1
                if total == 1:
                    rep.single_student += 1
                    identity = tuple(v for i, v in enumerate(key) if i not in drop) + ck
                    distinct_singles.add(identity)
                rep.locations.append(Location(key=key, cell_key=ck, size=total, recoverable_by=mech))
        if suggest_fix:
            rep.fix_cells += _greedy_fix(cells, dims, prof)
    rep.by_size = dict(sorted(by_size.items()))
    rep.by_mechanism = dict(sorted(by_mech.items()))
    rep.distinct_single_student = len(distinct_singles)
    return rep


def _greedy_fix(cells: dict[tuple, Cell], dims: list[str], prof: Profile, rounds: int = 6) -> int:
    """Smallest set we can find (not provably minimal) of extra cells to hide so no small group is left exposed.

    Each round: hide the one published part that would break the most still-open leaks, preferring the
    smallest group so the least information is lost. Stop when nothing small is exposed.
    """
    extra: set[tuple] = set()

    def still_exposed():
        work = {ck: Cell(c.levels, c.total, c.present, c.hidden or ck in extra) for ck, c in cells.items()}
        p, hidden = _build(work, dims, prof)
        try:
            found = p.exposed()
        except Infeasible:
            return []
        out = []
        for ck in hidden:
            if ck in extra:
                continue
            names = [f"{ck}|{lv}" for lv in prof.level_columns]
            if all(n in found for n in names):
                t = sum(found[n] for n in names)
                if 1 <= t <= prof.small_max:
                    out.append(ck)
        return out

    for _ in range(rounds):
        exposed = still_exposed()
        if not exposed:
            break
        # candidates: published cells that share a split with an exposed cell
        votes: dict[tuple, int] = defaultdict(int)
        exposed_set = set(exposed)
        for split in prof.splits:
            for whole, parts in _split_instances(cells, dims, split):
                members = set(parts) | {whole}
                if exposed_set & members:
                    for m in members:
                        c = cells.get(m)
                        if c is not None and c.known and m not in extra:
                            votes[m] += 1
        if not votes:
            break
        pick = min(votes, key=lambda m: (-votes[m], cells[m].total if cells[m].total is not None else 10**9))
        extra.add(pick)
    return len(extra)
