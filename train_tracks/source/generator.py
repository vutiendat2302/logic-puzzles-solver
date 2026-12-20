"""Generate a route, then hide clues while preserving uniqueness."""
from __future__ import annotations

import random
from dataclasses import replace
from time import perf_counter

from solver import Graph, Puzzle, edge_key, solve_backtracking_bfs, validate_dimensions


def random_route(height: int, width: int, rng: random.Random):
    start = (rng.randrange(max(1, height // 2)), 0)
    end = (height - 1, rng.randrange(width // 2, width))
    moves = [(1, 0)] * (end[0] - start[0]) + [(0, 1)] * end[1]
    rng.shuffle(moves)
    path = [start]
    for dr, dc in moves:
        r, c = path[-1]
        path.append((r + dr, c + dc))

    occupied = set(path)
    for _ in range(height * width):
        pos = rng.randrange(len(path) - 1)
        (r1, c1), (r2, c2) = path[pos:pos + 2]
        sign = rng.choice((-1, 1))
        dr, dc = sign * (c2 - c1), sign * (r2 - r1)
        detour = [(r1 + dr, c1 + dc), (r2 + dr, c2 + dc)]
        if all(0 <= r < height and 0 <= c < width and (r, c) not in occupied for r, c in detour):
            path[pos + 1:pos + 1] = detour
            occupied.update(detour)
    return path


def generate_puzzle(height: int, width: int, seed: int | None = None,
                    *, timeout: float = 8.0) -> Puzzle:
    validate_dimensions(height, width)
    if seed is not None and type(seed) is not int:
        raise ValueError("Seed phải là số nguyên.")
    rng = random.Random(seed)
    end_time = perf_counter() + timeout
    for _ in range(4):
        path = random_route(height, width, rng) if height * width > 1 else [(0, 0)]
        rows = tuple(sum(r == row for r, _ in path) for row in range(height))
        cols = tuple(sum(c == col for _, c in path) for col in range(width))
        empty = tuple(tuple(None for _ in range(width)) for _ in range(height))
        shape = Puzzle(height, width, rows, cols, (path[0], "W"), (path[-1], "S"), empty)
        graph = Graph(shape)
        route = {edge_key(a, b) for a, b in zip(path, path[1:])} | graph.gates
        solution = graph.masks({edge: int(edge in route) for edge in graph.edges})
        givens = [[mask or None for mask in row] for row in solution]
        candidates = path.copy()
        rng.shuffle(candidates)
        hidden = 0
        for r, c in candidates:
            remaining = end_time - perf_counter()
            if remaining <= 0:
                break
            old = givens[r][c]
            givens[r][c] = None
            candidate = replace(shape, givens=tuple(map(tuple, givens)))
            result = solve_backtracking_bfs(candidate, solution_limit=2, timeout=min(0.3, remaining),
                                            node_limit=25_000)
            if result.exhaustive and result.solutions_found == 1:
                hidden += 1
            else:
                givens[r][c] = old
        if hidden:
            return replace(shape, givens=tuple(map(tuple, givens)))
        if perf_counter() >= end_time:
            break
    raise ValueError("Chưa tạo được đề duy nhất trong giới hạn. Hãy thử seed hoặc kích thước khác.")
