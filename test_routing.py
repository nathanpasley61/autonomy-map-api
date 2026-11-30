
import pytest
from routing import roads, find_route


def test_route_from_a_to_d():
    route = find_route(roads, "A", "D")
    assert route == ["A", "B", "D"]


def test_same_start_and_destination():
    route = find_route(roads, "A", "A")
    assert route == ["A"]


def test_unreachable_destination():
    route = find_route(roads, "D", "A")
    assert route is None


def test_invalid_node():
    with pytest.raises(ValueError):
        find_route(roads, "X", "D")
