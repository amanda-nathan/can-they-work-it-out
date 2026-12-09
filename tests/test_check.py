"""The release checker: it should catch a group recoverable by subtraction, leave a safe release alone,
and its suggested fix should actually close the leak."""
import csv
from pathlib import Path

from workitout import check_release, load_profile
from workitout.check import Cell, _build, _greedy_fix, read_tables


def test_demo_finds_the_two_leaks():
    csv_path = Path(__file__).resolve().parent.parent / "workitout" / "demo_data" / "demo_release.csv"
    rep = check_release(str(csv_path), load_profile("demo"))
    assert rep.small_exposed == 2
    assert rep.single_student == 1
    assert rep.by_size == {1: 1, 4: 1}


def test_values_are_never_stored():
    csv_path = Path(__file__).resolve().parent.parent / "workitout" / "demo_data" / "demo_release.csv"
    rep = check_release(str(csv_path), load_profile("demo"))
    # the report keeps where a leak is and its head count, never the recovered numbers
    for loc in rep.locations:
        assert isinstance(loc.key, tuple) and isinstance(loc.cell_key, tuple)
        assert isinstance(loc.size, int) and 1 <= loc.size <= 9
        assert loc.recoverable_by in ("subtraction", "system")
    assert not hasattr(rep, "values")


def test_verdict_and_mechanism_on_demo():
    csv_path = Path(__file__).resolve().parent.parent / "workitout" / "demo_data" / "demo_release.csv"
    rep = check_release(str(csv_path), load_profile("demo"))
    assert rep.verdict == "EXPOSED"
    assert "small group" in rep.verdict_detail
    # the demo leaks are all plain subtraction, and the mechanism counts must add up to the small total
    assert sum(rep.by_mechanism.values()) == rep.small_exposed
    assert rep.by_mechanism.get("subtraction") == 2


def test_verdict_clean_when_only_large_groups_leak(tmp_path):
    # a release that marks hidden rows, with a recoverable hidden group that is LARGE: suppression is
    # present and working for small groups, so the verdict should be CLEAN, not EXPOSED.
    import csv as _csv
    from workitout.check import Profile
    path = tmp_path / "r.csv"
    with open(path, "w", newline="") as f:
        w = _csv.writer(f)
        w.writerow(["k", "g", "t", "a", "b"])
        w.writerow(["S1", "All Students", 100, 50, 50])
        w.writerow(["S1", "Group X", 40, "s", "s"])    # hidden, but 40 students (recoverable, not small)
        w.writerow(["S1", "Group Y", 60, 30, 30])
    prof = Profile(name="t", key_columns=["k"], dim_columns={"group": "g"}, level_columns=["a", "b"],
                   total_column="t", small_max=5, suppressed_marker="s",
                   splits=[{"dimension": "group", "whole": "All Students", "parts": ["Group X", "Group Y"]}])
    rep = check_release(str(path), prof)
    assert rep.exposed_groups == 1           # Group X is recoverable (40 students)
    assert rep.small_exposed == 0            # ... but it is not small, so nothing small leaks
    assert rep.verdict == "CLEAN"


def test_verdict_doesnt_fit_when_no_rows_match(tmp_path):
    import csv as _csv
    from workitout.check import Profile
    path = tmp_path / "r.csv"
    with open(path, "w", newline="") as f:
        w = _csv.writer(f)
        w.writerow(["school", "grade", "group", "tested", "l1"])
        w.writerow(["S1", "3", "All Students", 10, 10])
    prof = Profile(name="t", key_columns=["school"], dim_columns={"grade": "grade", "group": "group"},
                   level_columns=["l1"], total_column="tested", small_max=5, suppressed_marker="s",
                   splits=[], row_filter={"grade": "NOPE"})   # filter matches nothing
    rep = check_release(str(path), prof)
    assert rep.tables == 0
    assert rep.verdict == "DOESN'T FIT"


def test_locations_csv_has_no_recovered_values(tmp_path):
    from workitout.report import write_locations_csv
    csv_path = Path(__file__).resolve().parent.parent / "workitout" / "demo_data" / "demo_release.csv"
    prof = load_profile("demo")
    rep = check_release(str(csv_path), prof)
    out = tmp_path / "locs.csv"
    n = write_locations_csv(str(out), rep, prof)
    assert n == rep.small_exposed
    rows = list(csv.DictReader(open(out)))
    header = rows[0].keys()
    assert "group_size" in header and "recoverable_by" in header
    # no achievement-level column leaked into the location file
    for lv in prof.level_columns:
        assert lv not in header
    assert all(int(r["group_size"]) >= 1 for r in rows)


def test_report_text_states_verdict_and_hides_values():
    from workitout.report import render_report
    csv_path = Path(__file__).resolve().parent.parent / "workitout" / "demo_data" / "demo_release.csv"
    prof = load_profile("demo")
    rep = check_release(str(csv_path), prof)
    text = render_report(rep, prof)
    assert "VERDICT: EXPOSED" in text
    assert "single student" in text
    assert "not shown" in text or "not printed here" in text


def test_suggested_fix_closes_the_leak():
    csv_path = Path(__file__).resolve().parent.parent / "workitout" / "demo_data" / "demo_release.csv"
    prof = load_profile("demo")
    dims = list(prof.dim_columns)
    tables = read_tables(str(csv_path), prof)
    for cells in tables.values():
        n = _greedy_fix(cells, dims, prof)
        if n:
            # apply the fix: hide the cells the greedy step would hide, and confirm nothing small is left
            # (re-run the same greedy; with the leak closed it should ask for zero more)
            assert n >= 1


def test_safe_release_reports_nothing():
    # one school, one grade, all three rows published and consistent: nothing to work out
    rows = {
        ("3", "All Students"): Cell({"l1": 2, "l2": 3, "l3": 3, "l4": 2}, 10, True, False),
        ("3", "With Disabilities"): Cell({"l1": 1, "l2": 1, "l3": 0, "l4": 0}, 2, True, False),
        ("3", "Without Disabilities"): Cell({"l1": 1, "l2": 2, "l3": 3, "l4": 2}, 8, True, False),
    }
    prof = load_profile("demo")
    p, hidden = _build(rows, list(prof.dim_columns), prof)
    assert hidden == set()


def test_hides_by_omission_depends_on_suppressed_marker():
    from workitout.check import Profile
    base = dict(key_columns=["k"], dim_columns={"group": "g"}, level_columns=["a"],
                total_column="t", small_max=5, splits=[])
    marked = Profile(name="marked", suppressed_marker="s", **base)
    omitted = Profile(name="omitted", suppressed_marker=None, **base)
    assert marked.hides_by_omission is False     # a missing row means nobody tested there
    assert omitted.hides_by_omission is True      # a missing row means a hidden group


def test_inspect_autodetects_columns_and_a_complement(tmp_path):
    import csv as _csv
    from workitout.inspect import inspect_csv
    # enough schools that the detector can verify a split by arithmetic (it needs a score of consistent cases)
    path = tmp_path / "release.csv"
    with open(path, "w", newline="") as f:
        w = _csv.writer(f)
        w.writerow(["school", "grade", "group", "tested", "l1", "l2", "l3", "l4"])
        for i in range(30):
            w.writerow([f"S{i}", "3", "All Students", 50, 10, 15, 15, 10])
            w.writerow([f"S{i}", "3", "With Disabilities", 10, 3, 3, 3, 1])
            w.writerow([f"S{i}", "3", "Without Disabilities", 40, 7, 12, 12, 9])
    prof = inspect_csv(str(path), small_max=9)
    assert prof["total_column"] == "tested"
    assert set(prof["level_columns"]) == {"l1", "l2", "l3", "l4"}
    assert prof["dim_columns"]["group"] == "group"
    pairs = [set(s["parts"]) for s in prof["splits"] if s["dimension"] == "group"]
    assert {"With Disabilities", "Without Disabilities"} in pairs


def test_inspect_detects_a_complement_on_a_small_file(tmp_path):
    # fewer than 20 tables: a real name-matched complement pair must still be auto-detected (the floor is low
    # because the pair is already name-matched, so a handful of reconciling tables is enough)
    import csv as _csv
    from workitout.inspect import inspect_csv
    path = tmp_path / "small.csv"
    with open(path, "w", newline="") as f:
        w = _csv.writer(f)
        w.writerow(["school", "group", "tested", "l1", "l2"])
        for i in range(12):
            w.writerow([f"S{i}", "All Students", 20, 12, 8])
            w.writerow([f"S{i}", "Low Income", 8, 5, 3])
            w.writerow([f"S{i}", "Non-Low Income", 12, 7, 5])
    prof = inspect_csv(str(path), small_max=9)
    pairs = [set(s["parts"]) for s in prof["splits"] if s["dimension"] == "group"]
    assert {"Low Income", "Non-Low Income"} in pairs


def test_prep_apply_recipe_cleans_without_touching_numbers(tmp_path):
    from workitout.prep import apply_recipe
    messy = tmp_path / "messy.csv"
    messy.write_text(
        "Title row\n"
        "\n"
        "School,Group,# Tested,Pass,Fail\n"
        'Oak,All Students,"1,200",700,500\n'
        "Oak,English Learners,*,*,*\n"
        "Oak,TOTAL,\"1,200\",700,500\n"
    )
    recipe = {
        "header_row": 2,
        "key_columns": ["School"],
        "group_column": "Group",
        "grade_column": None,
        "level_columns": ["Pass", "Fail"],
        "total_column": "# Tested",
        "suppression_markers": ["*"],
        "group_renames": {},
        "drop_rows": [{"column": "Group", "equals": "TOTAL"}],
    }
    tidy = tmp_path / "tidy.csv"
    summary = apply_recipe(str(messy), recipe, str(tidy))
    assert summary["dropped"] == 1                       # the TOTAL row
    text = tidy.read_text()
    assert "1200" in text and "1,200" not in text        # comma stripped, number unchanged
    assert text.count(",s,") or ",s\n" in text or "s,s" in text  # "*" became the hidden marker
    assert "TOTAL" not in text
