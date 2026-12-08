import pytest

from routing import find_route, roads


def test_route_from_a_to_d():
    assert find_route(roads, "A", "D") == ["A", "B", "D"]


def test_same_start_and_destination():
    assert find_route(roads, "A", "A") == ["A"]


def test_unreachable_destination():
    assert find_route(roads, "D", "A") is None


def test_invalid_start_node():
    with pytest.raises(ValueError):
        find_route(roads, "X", "D")


def test_invalid_destination_node():
    with pytest.raises(ValueError):
        find_route(roads, "A", "X")


def test_prefers_fewest_segments_over_adjacency_order():
    graph = {
        "A": ["B", "D"],  # B is listed first but leads to a longer route
        "B": ["C"],
        "C": ["E"],
        "D": ["E"],
        "E": [],
    }
    assert find_route(graph, "A", "E") == ["A", "D", "E"]


def test_terminates_on_cycles():
    graph = {"A": ["B"], "B": ["C"], "C": ["A"], "D": []}
    assert find_route(graph, "A", "C") == ["A", "B", "C"]
    assert find_route(graph, "A", "D") is None


def test_equal_length_routes_are_deterministic():
    graph = {"A": ["B", "C"], "B": ["D"], "C": ["D"], "D": []}
    assert [find_route(graph, "A", "D") for _ in range(5)] == [
        ["A", "B", "D"]
    ] * 5


def test_node_without_adjacency_entry_is_a_dead_end():
    graph = {"A": ["B"], "B": []}
    graph["A"].append("Z")  # referenced but not defined as a key
    assert find_route(graph, "A", "B") == ["A", "B"]
