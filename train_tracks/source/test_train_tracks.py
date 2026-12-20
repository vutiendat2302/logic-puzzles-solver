"""Regression checks for the constraints, fixtures, generator, and GIF export."""
from io import BytesIO
from pathlib import Path
import json
import unittest
from unittest.mock import patch

from PIL import Image

from generator import generate_puzzle
from replay import gif_bytes
from solver import (
    Graph, Puzzle, edge_key, partial_error, solve_backtracking, solve_backtracking_bfs,
    solve_dfs, verify_solution,
)

FIXTURES = json.loads((Path(__file__).resolve().parent.parent / "data/krazydad_train_tracks_15.json")
                      .read_text(encoding="utf-8"))["cases"]


class ConstraintsTests(unittest.TestCase):
    def setUp(self):
        self.puzzle = Puzzle.from_input(FIXTURES[0]["input"])
        self.graph = Graph(self.puzzle)

    def test_branch_and_dead_end(self):
        cell_edges = list(self.graph.incident[1, 1].values())
        for count, reason in ((3, "hơn hai"), (1, "cụt")):
            with self.subTest(count=count):
                state = self.graph.initial()
                for i, edge in enumerate(cell_edges):
                    state[edge] = int(i < count)
                self.assertIn(reason, partial_error(self.graph, state))

    def test_fixed_piece_and_line_counts(self):
        changed = self.graph.initial()
        changed[edge_key((0, 0), (0, 1))] = 1
        self.assertIn("cố định", partial_error(self.graph, changed))
        data = self.puzzle.to_input()
        data["row_counts"] = [2, 0, 4, 2]
        self.assertFalse(verify_solution(Puzzle.from_input(data), FIXTURES[0]["expected_solution"])[0])

    def test_isolated_exit(self):
        data = self.puzzle.to_input()
        data["givens"] = [[None] * 4 for _ in range(4)]
        graph = Graph(Puzzle.from_input(data))
        state = graph.initial()
        # Keep A and B locally connectable, with a forbidden cut between them.
        for col in range(4):
            state[edge_key((1, col), (2, col))] = 0
        self.assertIn("cô lập", partial_error(graph, state))

    def test_detached_cycle_is_rejected(self):
        board = [[5, 5, 5, 5], [0, 0, 0, 0], [0, 9, 12, 0], [0, 3, 6, 0]]
        p = Puzzle.from_input({
            "height": 4, "width": 4, "row_counts": [4, 0, 2, 2], "column_counts": [1, 3, 3, 1],
            "entrance": {"row": 0, "col": 0, "side": "W"},
            "exit": {"row": 0, "col": 3, "side": "E"}, "givens": [[None] * 4 for _ in range(4)],
        })
        self.assertIn("cô lập", verify_solution(p, board)[1])


class SearchTests(unittest.TestCase):
    def test_board_larger_than_four_hundred_cells(self):
        height, width = 20, 21
        p = Puzzle.from_input({
            "height": height, "width": width,
            "row_counts": [width] + [0] * (height - 1), "column_counts": [1] * width,
            "entrance": {"row": 0, "col": 0, "side": "W"},
            "exit": {"row": 0, "col": width - 1, "side": "E"},
            "givens": [[None] * width for _ in range(height)],
        })
        for solver in (solve_dfs, solve_backtracking, solve_backtracking_bfs):
            with self.subTest(solver=solver.__name__):
                result = solver(p)
                self.assertEqual(result.status, "solved")
                self.assertTrue(verify_solution(p, result.solution)[0])

    def test_dfs_beginner_and_search_limit(self):
        case = FIXTURES[0]
        p = Puzzle.from_input(case["input"])
        self.assertEqual(solve_dfs(p).solution, case["expected_solution"])
        self.assertEqual(solve_dfs(p, node_limit=0).status, "limit")
        self.assertEqual(solve_backtracking(p, node_limit=0).status, "limit")
        self.assertEqual(solve_backtracking_bfs(p, node_limit=0).status, "limit")

    def test_dfs_and_pure_backtracking_never_call_bfs(self):
        case = FIXTURES[0]
        p = Puzzle.from_input(case["input"])
        with patch("solver.reachable", side_effect=AssertionError("Unexpected BFS")):
            self.assertEqual(solve_dfs(p).solution, case["expected_solution"])
            self.assertEqual(solve_backtracking(p).solution, case["expected_solution"])

    def test_both_backtracking_variants_match_every_fixture(self):
        for case in FIXTURES:
            p = Puzzle.from_input(case["input"])
            for solver in (solve_backtracking, solve_backtracking_bfs):
                with self.subTest(case=case["id"], solver=solver.__name__):
                    result = solver(p)
                    self.assertEqual(result.status, "solved")
                    self.assertEqual(result.solution, case["expected_solution"])

    def test_all_replays_really_rollback_and_finish(self):
        case = next(c for c in FIXTURES if c["difficulty"] == "medium" and c["source"]["number"] == 3)
        p = Puzzle.from_input(case["input"])
        for solver in (solve_dfs, solve_backtracking, solve_backtracking_bfs):
            with self.subTest(solver=solver.__name__):
                result = solver(p, trace=True)
                self.assertIn("rollback", [frame["kind"] for frame in result.frames])
                final = result.frames[-1]
                self.assertEqual(final["kind"], "solved")
                state = dict(zip(result.edges, final["values"]))
                self.assertEqual(Graph(p).masks(state), case["expected_solution"])
                with Image.open(BytesIO(gif_bytes(p, result.edges, result.frames))) as replay:
                    self.assertEqual(replay.format, "GIF")
                    self.assertGreater(replay.n_frames, 2)
                    replay.seek(replay.n_frames - 1)
                    self.assertGreaterEqual(replay.info["duration"], 1000)

    def test_generated_board_is_rectangular_and_unique(self):
        for height, width in ((4, 4), (4, 6)):
            p = generate_puzzle(height, width, 6)
            self.assertEqual((p.height, p.width), (height, width))
            shown = sum(value is not None for row in p.givens for value in row)
            self.assertLess(shown, p.length)
            reopened = Puzzle.from_input(json.loads(json.dumps(p.to_input())))
            result = solve_backtracking_bfs(reopened, solution_limit=2)
            self.assertTrue(result.exhaustive)
            self.assertEqual(result.solutions_found, 1)
            self.assertTrue(verify_solution(reopened, result.solution)[0])


if __name__ == "__main__":
    unittest.main()
