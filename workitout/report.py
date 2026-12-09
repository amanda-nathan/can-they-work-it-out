"""Turn a check Report into a plain-English notice an agency can read, and a counts-only CSV of locations.

The notice states the problem in one sentence, gives one worked single-student example (its location only,
never its recovered values), the counts, and the one-line fix. It is the letter you would otherwise write by
hand. It never prints a recovered achievement level or score: a size of 1 is a head count, not a result.
"""
from __future__ import annotations

import csv as _csv

from .check import Report, Profile, Location


def _columns(prof: Profile) -> list[str]:
    return list(prof.key_columns) + list(prof.dim_columns)


def _describe(loc: Location, prof: Profile) -> str:
    """A readable 'school X, grade Y, group Z' from a location's keys. Position only, no values."""
    cols = _columns(prof)
    vals = list(loc.key) + list(loc.cell_key)
    return ", ".join(f"{c}={v}" for c, v in zip(cols, vals))


def write_locations_csv(path: str, rep: Report, prof: Profile) -> int:
    """Write every small exposed group as location + size + how it leaks. Never the recovered values."""
    cols = _columns(prof)
    with open(path, "w", newline="") as f:
        w = _csv.writer(f)
        w.writerow(cols + ["group_size", "recoverable_by"])
        for loc in rep.locations:
            w.writerow(list(loc.key) + list(loc.cell_key) + [loc.size, loc.recoverable_by])
    return len(rep.locations)


def _example(rep: Report) -> Location | None:
    """The most pointed example to lead with: a single student if there is one, else the smallest group."""
    singles = [l for l in rep.locations if l.size == 1]
    if singles:
        return singles[0]
    return min(rep.locations, key=lambda l: l.size) if rep.locations else None


def render_report(rep: Report, prof: Profile) -> str:
    """A plain-English notice. Safe to paste into an email: it carries locations and counts, never values."""
    lines: list[str] = []
    lines.append(f"VERDICT: {rep.verdict}")
    lines.append(rep.verdict_detail)
    lines.append("")

    if rep.verdict != "EXPOSED":
        lines.append(f"(Checked {rep.tables:,} tables with profile '{rep.profile}'. "
                     f"Not every file has this vulnerability, and this check found nothing to act on.)")
        return "\n".join(lines)

    lines.append("The problem in one sentence: the file suppresses small groups, but because it still")
    lines.append("publishes a whole (such as All Students) alongside one side of a pair, the suppressed")
    lines.append("side can be recovered by subtracting the numbers you published.")
    lines.append("")

    ex = _example(rep)
    if ex is not None:
        lines.append("A worked example (location only; the recovered values are deliberately not shown):")
        lines.append(f"  {_describe(ex, prof)}")
        if ex.size == 1:
            lines.append("  This group comes to a single student. That one person's full breakdown is then")
            lines.append("  determined by the same subtraction. The file carries no names and no result is")
            lines.append("  printed here, but anyone who knows who that student is would learn their result.")
        else:
            lines.append(f"  This group comes to {ex.size} students, below the suppression threshold, and its")
            lines.append("  full breakdown is determined by subtraction. No result is printed here.")
        lines.append(f"  (Recoverable by: {ex.recoverable_by}.)")
        lines.append("")

    lines.append("At scale:")
    lines.append(f"  small groups recoverable: {rep.small_exposed:,}")
    if rep.distinct_single_student and rep.distinct_single_student != rep.single_student:
        lines.append(f"  of those, a single student: {rep.single_student:,} group-cells "
                     f"(about {rep.distinct_single_student:,} distinct children)")
    else:
        lines.append(f"  of those, a single student: {rep.single_student:,}")
    if rep.by_mechanism:
        parts = ", ".join(f"{k}: {v:,}" for k, v in rep.by_mechanism.items())
        lines.append(f"  how they leak: {parts}")
        if rep.by_mechanism.get("system"):
            lines.append("    ('system' groups survive ordinary pairwise/complementary suppression: they fall")
            lines.append("     out only when several overlapping partitions are solved together.)")
    lines.append(f"  by group size: {rep.by_size}")
    lines.append("")

    lines.append("The fix (secondary suppression): whenever you omit one side of a pair because it is too")
    lines.append("small, also omit the whole (or the side you did publish) for that same table, so the")
    lines.append("subtraction no longer works. The checker estimates about "
                 f"{rep.fix_cells:,} extra cells would close every case above.")
    return "\n".join(lines)
