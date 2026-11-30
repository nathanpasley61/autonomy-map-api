
from collections import deque

roads = {
    "A": ["B", "C"],
    "B": ["D"],
    "C": ["D"],
    "D": []
}


def find_route(graph, start, destination):
    if start not in graph or destination not in graph:
        raise ValueError("Unknown start or destination")

    queue = deque([[start]])
    visited = {start}

    while queue:
        path = queue.popleft()
        current = path[-1]

        if current == destination:
            return path

        for neighbor in graph[current]:
            # TODO 1:
            # Check whether this neighbor was
            # already discovered.
            if neighbor not in visited:
                # TODO 2:
                # If not, mark it as discovered.
                visited.add(neighbor)
                # TODO 3:
                # Build a NEW path by adding
                # neighbor to the existing path.
                new_path = path + [neighbor]
                # TODO 4:
                # Add the new path to the queue.
                queue.append(new_path)

    return None
