"""Graph routing over a small in-memory road network."""

from collections import deque

# Directed adjacency list: node -> nodes reachable by one road segment.
roads = {
    "A": ["B", "C"],
    "B": ["D"],
    "C": ["D"],
    "D": [],
}


def find_route(graph, start, destination):
    """Return the route with the fewest road segments, or None.

    Breadth-first search explores nodes in order of their distance from
    `start` measured in segments, so the first time `destination` is
    reached it has been reached by a fewest-segments route. Edges are
    unweighted: this minimizes hop count, not distance or travel time.

    Each node is recorded once in `parents` the first time it is
    discovered, which prevents revisiting nodes (and looping forever on
    cyclic graphs) and lets the route be rebuilt at the end without
    copying a path list per queue entry.

    Neighbors are visited in adjacency-list order, so when several routes
    have the same length the result is deterministic.

    Complexity: O(V + E) time, O(V) space.

    Raises ValueError if `start` or `destination` is not in the graph.
    Returns None if `destination` is unreachable from `start`.
    """
    if start not in graph or destination not in graph:
        raise ValueError("Unknown start or destination")

    parents = {start: None}
    queue = deque([start])

    while queue:
        current = queue.popleft()

        if current == destination:
            path = []
            node = current
            while node is not None:
                path.append(node)
                node = parents[node]
            return path[::-1]

        for neighbor in graph.get(current, ()):
            if neighbor not in parents:
                parents[neighbor] = current
                queue.append(neighbor)

    return None
