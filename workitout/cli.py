"""canworkitout: check a release before you publish it, or run the built-in demo."""
from __future__ import annotations

import argparse
import sys

from .check import check_release, load_profile
import importlib.resources as res


def _print_report(rep, show_locations: bool) -> None:
    print(f"\nChecked: {rep.profile}")
    print(f"  VERDICT: {rep.verdict}  -- {rep.verdict_detail}")
    print(f"  tables read: {rep.tables:,}   with hidden groups: {rep.tables_with_hidden:,}")
    if rep.tables_skipped:
        print(f"  tables skipped (published numbers disagreed): {rep.tables_skipped:,}")
    print(f"  hidden groups: {rep.hidden_groups:,}")
    print(f"  fully worked out from what you published: {rep.exposed_groups:,}")
    print(f"  of those, small groups the release meant to protect: {rep.small_exposed:,}")
    if rep.small_exposed:
        if rep.distinct_single_student and rep.distinct_single_student != rep.single_student:
            print(f"      a single student: {rep.single_student:,} group-cells "
                  f"= about {rep.distinct_single_student:,} distinct children (same child counted once)")
        else:
            print(f"      a single student: {rep.single_student:,}")
        print(f"      by group size: {rep.by_size}")
        if rep.by_mechanism:
            print(f"      how they leak: {rep.by_mechanism}  "
                  f"(subtraction = plain All-minus-one; system = defeats pairwise suppression)")
        print(f"  to close every one of these, hide about {rep.fix_cells:,} more cells "
              f"(greedy estimate, not guaranteed minimal)")
    elif rep.verdict == "CLEAN":
        print("  nothing small can be worked out. Safe to publish on this check.")
    if show_locations and rep.locations:
        print("\n  where (table, group, and size only; recovered values are never shown):")
        for loc in rep.locations[:200]:
            print(f"    {loc.key}  {loc.cell_key}  size={loc.size}  by={loc.recoverable_by}")
        if len(rep.locations) > 200:
            print(f"    ... and {len(rep.locations) - 200:,} more")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="canworkitout", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check", help="check a release CSV")
    c.add_argument("csv", help="your release, as a tidy CSV")
    c.add_argument("--profile", required=True, help='built-in name (e.g. "demo") or path to a profile JSON')
    c.add_argument("--show-locations", action="store_true",
                   help="also list which table and group leaked (never their recovered values)")
    c.add_argument("--locations-csv", metavar="PATH",
                   help="write every small exposed group to a CSV (location, size, and how it leaks; no values)")
    c.add_argument("--no-fix", action="store_true", help="skip the suppression suggestion (faster)")

    d = sub.add_parser("demo", help="run on the bundled made-up release, to see how it works")
    d.add_argument("--show-locations", action="store_true")

    rp = sub.add_parser("report", help="a plain-English notice you can send a data owner (counts and one example, no values)")
    rp.add_argument("csv", help="your release, as a tidy CSV")
    rp.add_argument("--profile", required=True, help='built-in name (e.g. "demo") or path to a profile JSON')
    rp.add_argument("--locations-csv", metavar="PATH",
                    help="also write the full location list alongside the notice (no values)")

    ins = sub.add_parser("inspect", help="look at your own CSV and write a starting profile for it")
    ins.add_argument("csv")
    ins.add_argument("--out", help="write the profile here (e.g. my_release.json)")
    ins.add_argument("--small-max", type=int, default=5, help="a group this size or smaller is one you suppress")

    pr = sub.add_parser("prep", help="clean a MESSY file into the tidy shape, with an AI doing the reshaping")
    pr.add_argument("csv")
    pr.add_argument("--provider", choices=["anthropic", "ollama", "manual"], default="anthropic",
                    help="anthropic = Claude API (key, paid); ollama = free local model; "
                         "manual = print a prompt to paste into any free chatbot")
    pr.add_argument("--model", default="claude-opus-5-5",
                    help="model name; for --provider ollama use e.g. llama3.1; claude-haiku-5-5 is cheapest for anthropic")
    pr.add_argument("--base-url", default="http://localhost:11434", help="Ollama server (for --provider ollama)")
    pr.add_argument("--recipe", help="apply a reshaping recipe JSON you already have (from --provider manual); no AI call")
    pr.add_argument("--tidy-out", help="where to write the cleaned CSV")
    pr.add_argument("--profile-out", help="where to write the profile")
    pr.add_argument("--small-max", type=int, default=5, help="a group this size or smaller is one you suppress")

    p = sub.add_parser("profiles", help="list the built-in profiles")

    args = ap.parse_args(argv)

    if args.cmd == "profiles":
        for f in sorted(res.files("workitout.profiles").iterdir()):
            if f.name.endswith(".json"):
                print(f.name[:-5])
        return 0

    if args.cmd == "demo":
        csv_path = str(res.files("workitout.demo_data").joinpath("demo_release.csv"))
        rep = check_release(csv_path, load_profile("demo"))
        _print_report(rep, args.show_locations)
        return 0

    if args.cmd == "report":
        from .report import render_report, write_locations_csv
        prof = load_profile(args.profile)
        rep = check_release(args.csv, prof)
        print(render_report(rep, prof))
        if args.locations_csv:
            n = write_locations_csv(args.locations_csv, rep, prof)
            print(f"\nWrote {n:,} locations (no values) to {args.locations_csv}")
        return 0

    if args.cmd == "inspect":
        from .inspect import inspect_csv
        inspect_csv(args.csv, emit=args.out, small_max=args.small_max)
        return 0

    if args.cmd == "prep":
        from .prep import prep
        prep(args.csv, args.model, args.tidy_out, args.profile_out, args.small_max,
             provider=args.provider, base_url=args.base_url, recipe_path=args.recipe)
        return 0

    prof = load_profile(args.profile)
    rep = check_release(args.csv, prof, suggest_fix=not args.no_fix)
    _print_report(rep, args.show_locations)
    if args.locations_csv:
        from .report import write_locations_csv
        n = write_locations_csv(args.locations_csv, rep, prof)
        print(f"\nWrote {n:,} locations (no values) to {args.locations_csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
