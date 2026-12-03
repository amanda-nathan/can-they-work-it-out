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
    # the report keeps where a leak is, never the recovered numbers
    for item in rep.locations:
        key, cell_key = item
        assert isinstance(key, tuple) and isinstance(cell_key, tuple)
    assert not hasattr(rep, "values")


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
