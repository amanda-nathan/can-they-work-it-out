import pytest

from workitout import Infeasible, Network, Problem


def test_plain_subtraction():
    p = Problem()
    p.unknown("hidden", 0, 5)
    p.equation({"hidden": 1}, 40 - 37)          # total 40, the visible parts add to 37
    assert p.exposed() == {"hidden": 3}


def test_two_hidden_cells_are_safe_when_only_their_sum_is_known():
    p = Problem()
    p.unknown("a", 1, 5)
    p.unknown("b", 1, 5)
    p.equation({"a": 1, "b": 1}, 6)
    assert p.exposed() == {}


def test_an_extreme_total_exposes_both():
    p = Problem()
    p.unknown("a", 0, 1)
    p.unknown("b", 0, 1)
    p.equation({"a": 1, "b": 1}, 2)             # both must be 1
    assert p.exposed() == {"a": 1, "b": 1}


def test_a_second_table_breaks_the_protection_of_the_first():
    # By grade, two cells are hidden together, which is safe. A second table by group pins one of them.
    p = Problem()
    for cell in ("g6", "g7", "boys_g6", "girls_g6"):
        p.unknown(cell, 0, 5)
    p.equation({"g6": 1, "g7": 1}, 5)
    p.equation({"boys_g6": 1, "girls_g6": 1, "g6": -1}, 0)
    assert p.exposed() == {}
    p.equation({"boys_g6": 1}, 2)
    p.equation({"girls_g6": 1}, 1)
    assert p.exposed()["g6"] == 3 and p.exposed()["g7"] == 2


def test_contradictory_numbers_are_reported():
    p = Problem()
    p.unknown("a", 0, 1)
    p.equation({"a": 1}, 3)
    with pytest.raises(Infeasible):
        p.solve()


def test_a_correction_can_leak():
    # Last week: 7 of 11 have the result. This week, corrected: 5 of 9, after removing two rows.
    members = [f"p{i}" for i in range(1, 10)] + ["test_account", "not_sharing"]
    net = Network(members)
    net.publish("partner", "last week", members, 7)
    assert net.can_work_out("partner") == {}
    leak = net.safe_to_publish("partner", "corrected", members[:9], 5)
    assert leak == {"test_account": 1, "not_sharing": 1}


def test_what_an_audience_already_knows_counts():
    net = Network(["a", "b"])
    net.already_knows("a_staff", "a", 1)
    assert net.safe_to_publish("a_staff", "network", ["a", "b"], 1) == {"b": 0}
    assert net.safe_to_publish("outsider", "network", ["a", "b"], 1) == {}
