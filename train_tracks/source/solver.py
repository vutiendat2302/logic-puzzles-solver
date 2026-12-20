"""Graph model, independent validation, and two Train Tracks search strategies."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from time import perf_counter

DIRECTIONS = {"N": (-1, 0), "E": (0, 1), "S": (1, 0), "W": (0, -1)}
DIRECTION_BITS = {"N": 2, "E": 1, "S": 8, "W": 4}
PIECES = {3, 5, 6, 9, 10, 12}
DEFAULT_NODE_LIMIT = 1_000_000
DEFAULT_TIMEOUT = 180.0
Cell = tuple[int, int]
Edge = tuple[Cell, Cell]


def edge_key(a: Cell, b: Cell) -> Edge:
    return (a, b) if a < b else (b, a)


def neighbor(cell: Cell, side: str) -> Cell:
    dr, dc = DIRECTIONS[side]
    return cell[0] + dr, cell[1] + dc


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


@dataclass(frozen=True)
class Puzzle:
    height: int
    width: int
    rows: tuple[int, ...]
    cols: tuple[int, ...]
    entrance: tuple[Cell, str]
    exit: tuple[Cell, str]
    givens: tuple[tuple[int | None, ...], ...]

    @property
    def length(self) -> int:
        return sum(self.rows)

    @classmethod
    def from_input(cls, data: dict) -> Puzzle:
        require(isinstance(data, dict), "Đề bài phải là một đối tượng JSON.")
        height, width = data.get("height"), data.get("width")
        validate_dimensions(height, width)

        def counts(key, size, maximum):
            values = data.get(key)
            require(isinstance(values, (tuple, list)) and len(values) == size
                    and all(type(n) is int and 0 <= n <= maximum for n in values),
                    f"Số đếm {key} không hợp lệ.")
            return tuple(values)

        def port(name):
            value = data.get(name)
            require(isinstance(value, dict), f"Thiếu thông tin {name}.")
            r, c, side = value.get("row"), value.get("col"), value.get("side")
            require(type(r) is int and type(c) is int and 0 <= r < height and 0 <= c < width
                    and isinstance(side, str) and side in DIRECTIONS, f"Cửa {name} không hợp lệ.")
            nr, nc = neighbor((r, c), side)
            require(not (0 <= nr < height and 0 <= nc < width), f"Cửa {name} phải hướng ra ngoài lưới.")
            return (r, c), side

        rows, cols = counts("row_counts", height, width), counts("column_counts", width, height)
        require(sum(rows) == sum(cols), "Tổng số ô theo hàng và cột phải bằng nhau.")
        entrance, exit_port = port("entrance"), port("exit")
        require(entrance != exit_port, "Hai cửa phải nằm trên hai cạnh biên khác nhau.")
        givens = data.get("givens")
        require(isinstance(givens, (tuple, list)) and len(givens) == height
                and all(isinstance(row, (tuple, list)) and len(row) == width for row in givens),
                "Ma trận ray cố định không khớp kích thước lưới.")
        require(all(mask is None or (type(mask) is int and mask in PIECES)
                    for row in givens for mask in row), "Mã đoạn ray cố định không hợp lệ.")
        return cls(height, width, rows, cols, entrance, exit_port, tuple(map(tuple, givens)))

    def to_input(self) -> dict:
        def port(value):
            (r, c), side = value
            return {"row": r, "col": c, "side": side}

        return {"width": self.width, "height": self.height,
                "row_counts": list(self.rows), "column_counts": list(self.cols),
                "entrance": port(self.entrance), "exit": port(self.exit),
                "givens": [list(row) for row in self.givens]}


def validate_dimensions(height: int, width: int) -> None:
    require(type(height) is int and type(width) is int and height > 0 and width > 0,
            "Số hàng và số cột phải là số nguyên dương.")


class Graph:
    """One shared variable per grid edge, including the two exterior ports."""

    def __init__(self, puzzle: Puzzle):
        self.puzzle = puzzle
        self.cells = [(r, c) for r in range(puzzle.height) for c in range(puzzle.width)]
        self.incident = {cell: {} for cell in self.cells}
        self.gates = {edge_key(cell, neighbor(cell, side)) for cell, side in (puzzle.entrance, puzzle.exit)}
        self.fixed: dict[Edge, int | None] = {}
        self.conflict = None
        for cell, sides in self.incident.items():
            for side in DIRECTIONS:
                other = neighbor(cell, side)
                edge = edge_key(cell, other)
                if other in self.incident or edge in self.gates:
                    sides[side] = edge
                    self.fixed.setdefault(edge, None)
        self.edges = list(self.fixed)
        self.index = {edge: i for i, edge in enumerate(self.edges)}
        self.adjacent = {cell: [(neighbor(cell, side), edge) for side, edge in sides.items()
                                if edge not in self.gates]
                         for cell, sides in self.incident.items()}

        for edge in self.gates:
            self.fixed[edge] = 1
        for r, c in self.cells:
            mask = puzzle.givens[r][c]
            if mask is None:
                continue
            for side, bit in DIRECTION_BITS.items():
                edge = self.incident[r, c].get(side)
                assigned = int(bool(mask & bit))
                if edge is None:
                    if assigned:
                        self.conflict = f"Ray cố định tại ({r}, {c}) đi sai cạnh biên."
                elif self.fixed[edge] in (None, assigned):
                    self.fixed[edge] = assigned
                else:
                    self.conflict = f"Ray cố định xung đột tại ({r}, {c})."

    def initial(self):
        return self.fixed.copy()

    def masks(self, state):
        return [[sum(DIRECTION_BITS[side] for side, edge in self.incident[r, c].items()
                     if state[edge] == 1) for c in range(self.puzzle.width)]
                for r in range(self.puzzle.height)]

    def state_for_path(self, path):
        state = self.initial()
        for a, b in zip(path, path[1:]):
            state[edge_key(a, b)] = 1
        return state


def reachable(graph: Graph, start: Cell, allow):
    seen, queue = {start}, deque([start])
    while queue:
        for other, edge in graph.adjacent[queue.popleft()]:
            if other not in seen and allow(edge):
                seen.add(other)
                queue.append(other)
    return seen


def partial_error(graph: Graph, state: dict[Edge, int | None]) -> str | None:
    if graph.conflict:
        return graph.conflict
    puzzle = graph.puzzle
    for edge, fixed in graph.fixed.items():
        if fixed is not None and state[edge] != fixed:
            return "Cạnh cố định đã bị thay đổi."
    used, possible = set(), set()
    for cell, sides in graph.incident.items():
        values = [state[edge] for edge in sides.values()]
        tracks, unknown = values.count(1), values.count(None)
        if tracks > 2:
            return f"Ô {cell} có hơn hai cạnh ray."
        if tracks == 1 and not unknown:
            return f"Ray bị cụt tại ô {cell}."
        if tracks:
            used.add(cell)
        if tracks + unknown >= 2:
            possible.add(cell)
    for lines, targets in (
        ([[ (r, c) for c in range(puzzle.width)] for r in range(puzzle.height)], puzzle.rows),
        ([[ (r, c) for r in range(puzzle.height)] for c in range(puzzle.width)], puzzle.cols),
    ):
        for line, target in zip(lines, targets):
            if not sum(cell in used for cell in line) <= target <= sum(cell in possible for cell in line):
                return "Một hàng hoặc cột không thể đạt số ô yêu cầu."
    linked = reachable(graph, puzzle.entrance[0], lambda edge: state[edge] != 0)
    if puzzle.exit[0] not in linked or not used <= linked:
        return "Cửa ra hoặc đoạn ray bắt buộc đã bị cô lập."
    return None


def verify_solution(puzzle: Puzzle, grid: list[list[int]]) -> tuple[bool, str]:
    """Validate a completed board independently of either search algorithm."""
    if not (isinstance(grid, (tuple, list)) and len(grid) == puzzle.height
            and all(isinstance(row, (tuple, list)) and len(row) == puzzle.width for row in grid)):
        return False, "Kích thước lời giải không khớp đề."
    graph = Graph(puzzle)
    if graph.conflict:
        return False, graph.conflict
    state = graph.initial()
    for cell, sides in graph.incident.items():
        r, c = cell
        mask = grid[r][c]
        if type(mask) is not int or (mask != 0 and mask not in PIECES):
            return False, f"Ô {cell} phải trống hoặc có đúng hai cạnh ray."
        if any(mask & bit for side, bit in DIRECTION_BITS.items() if side not in sides):
            return False, f"Ô {cell} có ray đi sai cạnh biên."
        for side, edge in sides.items():
            value = int(bool(mask & DIRECTION_BITS[side]))
            if state[edge] not in (None, value):
                return False, f"Cạnh tại ô {cell} không khớp ô kề hoặc ray đã cho."
            state[edge] = value
    rows = tuple(sum(bool(mask) for mask in row) for row in grid)
    cols = tuple(sum(bool(mask) for mask in col) for col in zip(*grid))
    if rows != puzzle.rows or cols != puzzle.cols:
        return False, "Số ô có ray không khớp chỉ tiêu hàng hoặc cột."

    # Each occupied cell has degree two, so its route has only one forward step.
    current, exit_cell = puzzle.entrance[0], puzzle.exit[0]
    previous = None
    visited = set()
    while current not in visited:
        visited.add(current)
        if current == exit_cell:
            if len(visited) == puzzle.length:
                return True, "Tuyến A–B hợp lệ."
            break
        next_cell = next((other for other, edge in graph.adjacent[current]
                          if other != previous and state[edge] == 1), None)
        if next_cell is None:
            break
        previous, current = current, next_cell
    return False, "Cửa ra hoặc đoạn ray bắt buộc đã bị cô lập."


@dataclass
class SearchResult:
    status: str
    solution: list[list[int]] | None
    nodes: int
    elapsed_ms: float
    solutions_found: int = 0
    exhaustive: bool = False
    edges: list[Edge] = field(default_factory=list)
    frames: list[dict] = field(default_factory=list)


class Recorder:
    def __init__(self, graph: Graph, enabled: bool):
        self.edges = graph.edges
        self.enabled = enabled
        self.frames: list[dict] = []
        self.events = 0
        self.stride = 1
        self.first_rollback = False

    def add(self, kind, message, state):
        if not self.enabled:
            return
        self.events += 1
        first_rollback = kind == "rollback" and not self.first_rollback
        self.first_rollback |= first_rollback
        keep = first_rollback or kind in {"start", "solved", "stop"}
        if not keep and self.events % self.stride:
            return
        self.frames.append({"kind": kind, "message": message, "values": [state[e] for e in self.edges],
                            "step": self.events, "keep": keep})
        if len(self.frames) > 150:
            self.stride *= 2
            self.frames[:] = [frame for frame in self.frames
                              if frame["keep"] or frame["step"] % self.stride == 0]


def finish(graph, recorder, started, nodes, solutions, exhaustive, limited):
    status = "limit" if limited else ("solved" if solutions else "unsatisfiable")
    return SearchResult(status, solutions[0] if solutions else None, nodes,
                        (perf_counter() - started) * 1000, len(solutions), exhaustive,
                        graph.edges, recorder.frames)


def solve_dfs(puzzle: Puzzle, *, node_limit=DEFAULT_NODE_LIMIT, timeout=DEFAULT_TIMEOUT,
              trace=False) -> SearchResult:
    """Iterative DFS. Each stack item owns a complete partial path and line counts."""
    started = perf_counter()
    graph, solutions, nodes, limited = Graph(puzzle), [], 0, False
    recorder = Recorder(graph, trace)
    a, b = puzzle.entrance[0], puzzle.exit[0]
    rows, cols = [0] * puzzle.height, [0] * puzzle.width
    rows[a[0]] = cols[a[1]] = 1
    stack = [((a,), frozenset({a}), rows, cols)] if not graph.conflict else []
    previous = ()
    recorder.add("start", "Bắt đầu tại cửa A", graph.initial())
    while stack:
        if nodes >= node_limit or perf_counter() - started >= timeout:
            limited = True
            break
        path, used, rows, cols = stack.pop()
        nodes += 1
        if trace:
            common = 0
            while common < min(len(previous), len(path)) and previous[common] == path[common]:
                common += 1
            if common < len(previous):
                recorder.add("rollback", "Quay lại nhánh trước", graph.state_for_path(path[:common]))
            previous = path
            recorder.add("visit", f"Thăm ô {path[-1]}", graph.state_for_path(path))

        head = path[-1]
        if head == b:
            if tuple(rows) == puzzle.rows and tuple(cols) == puzzle.cols:
                path_edges = {edge_key(u, v) for u, v in zip(path, path[1:])} | graph.gates
                grid = graph.masks({edge: int(edge in path_edges) for edge in graph.edges})
                if verify_solution(puzzle, grid)[0]:
                    solutions.append(grid)
                    recorder.add("solved", "Tìm được tuyến A–B", {edge: int(edge in path_edges) for edge in graph.edges})
                    break
            continue

        for other, edge in reversed(graph.adjacent[head]):
            r, c = other
            if (other in used or graph.fixed[edge] == 0 or rows[r] >= puzzle.rows[r]
                    or cols[c] >= puzzle.cols[c]):
                continue
            next_rows, next_cols = rows.copy(), cols.copy()
            next_rows[r] += 1
            next_cols[c] += 1
            stack.append((path + (other,), used | {other}, next_rows, next_cols))

    if not solutions:
        message = "Đã chạm giới hạn tìm kiếm" if limited else "Đã duyệt hết nhánh"
        recorder.add("stop", message, graph.initial())
    return finish(graph, recorder, started, nodes, solutions, not limited and not solutions, limited)


def solve_backtracking(puzzle: Puzzle, *, node_limit=DEFAULT_NODE_LIMIT, timeout=DEFAULT_TIMEOUT,
                       solution_limit=1, trace=False) -> SearchResult:
    """Backtrack on edge choices with local constraints and no BFS."""
    return _solve_backtracking(puzzle, node_limit, timeout, solution_limit, trace, use_bfs=False)


def solve_backtracking_bfs(puzzle: Puzzle, *, node_limit=DEFAULT_NODE_LIMIT, timeout=DEFAULT_TIMEOUT,
                           solution_limit=1, trace=False) -> SearchResult:
    """Backtrack on the same edge choices, with BFS connectivity pruning."""
    return _solve_backtracking(puzzle, node_limit, timeout, solution_limit, trace, use_bfs=True)


def _solve_backtracking(puzzle, node_limit, timeout, solution_limit, trace, *, use_bfs):
    require(solution_limit in (1, 2), "Chỉ hỗ trợ tìm tối đa một hoặc hai nghiệm.")
    started = perf_counter()
    deadline = started + timeout
    graph = Graph(puzzle)
    state = graph.initial()
    recorder = Recorder(graph, trace)
    recorder.add("start", "Khởi tạo cạnh từ đề", state)
    a, b = puzzle.entrance[0], puzzle.exit[0]
    required = {a, b}
    trail = []
    solutions = []
    lines = (
        [([(r, c) for c in range(puzzle.width)], target) for r, target in enumerate(puzzle.rows)]
        + [([(r, c) for r in range(puzzle.height)], target) for c, target in enumerate(puzzle.cols)]
    )
    nodes, limited = 0, False

    def set_edge(edge, value):
        if state[edge] is None:
            state[edge] = value
            trail.append((True, edge))
        return state[edge] == value

    def propagate():
        nonlocal limited
        while True:
            if perf_counter() >= deadline:
                limited = True
                return None
            changes = len(trail)
            used, possible = set(), set()
            for cell, sides in graph.incident.items():
                unknown = [edge for edge in sides.values() if state[edge] is None]
                tracks = sum(state[edge] == 1 for edge in sides.values())
                must_use = bool(tracks) or cell in required
                capacity = tracks + len(unknown)
                if tracks > 2 or (must_use and capacity < 2):
                    return "Bậc của ô không hợp lệ"
                if capacity >= 2:
                    possible.add(cell)
                if must_use:
                    used.add(cell)
                assignment = None
                if tracks == 2 or (not must_use and capacity < 2):
                    assignment = 0
                elif must_use and capacity == 2:
                    assignment = 1
                if assignment is not None:
                    for edge in unknown:
                        if not set_edge(edge, assignment):
                            return "Suy luận cạnh mâu thuẫn"

            if changes != len(trail):
                continue
            for line, target in lines:
                active = sum(cell in used for cell in line)
                candidates = [cell for cell in line if cell in possible and cell not in used]
                available = active + len(candidates)
                if not active <= target <= available:
                    return "Số ô trong hàng hoặc cột mâu thuẫn"
                if active == target:
                    for cell in candidates:
                        for edge in graph.incident[cell].values():
                            if not set_edge(edge, 0):
                                return "Không thể loại ô vượt chỉ tiêu"
                elif available == target:
                    for cell in candidates:
                        if cell not in required:
                            required.add(cell)
                            trail.append((False, cell))

            if changes != len(trail):
                continue
            if not use_bfs:
                return None

            linked = reachable(graph, a, lambda edge: state[edge] != 0)
            if b not in linked or not used <= linked:
                return "Cửa ra hoặc ray bắt buộc bị cô lập"
            for line, target in lines:
                if sum(cell in linked and cell in possible for cell in line) < target:
                    return "Các ô còn nối được không đủ chỉ tiêu"
            for cell in possible - linked:
                for edge in graph.incident[cell].values():
                    if not set_edge(edge, 0):
                        return "Không thể loại vùng bị cô lập"

            seen = set()
            for cell in graph.cells:
                if cell not in seen:
                    component = reachable(graph, cell, lambda edge: state[edge] == 1)
                    seen.update(component)
                    if a in component and b in component and len(component) < puzzle.length:
                        return "Tuyến chạm cửa ra trước khi đủ số ô"
                    if len(component) > 1 and a not in component and b not in component and all(
                        sum(state[edge] == 1 for edge in graph.incident[vertex].values()) == 2
                        for vertex in component
                    ):
                        return "Xuất hiện vòng ray rời"
            if changes == len(trail):
                return None

    def pick_edge():
        best = None
        best_score = None
        for cell, sides in graph.incident.items():
            unknown = [edge for edge in sides.values() if state[edge] is None]
            if unknown:
                tracks = sum(state[edge] == 1 for edge in sides.values())
                score = (tracks != 1, cell not in required, len(unknown))
                if best_score is None or score < best_score:
                    best, best_score = unknown[0], score
        return best

    def rollback(checkpoint):
        while len(trail) > checkpoint:
            is_edge, item = trail.pop()
            if is_edge:
                state[item] = None
            else:
                required.remove(item)
        if trace:
            recorder.add("rollback", "Hoàn tác nhánh vừa thử", state)

    branches = []

    def try_branch(edge, value):
        branches.append((edge, len(trail), value))
        set_edge(edge, value)
        if trace:
            recorder.add("visit", f"Thử gán cạnh bằng {value}", state)

    # Keep decisions on an explicit stack so the Python recursion limit does not cap the grid.
    stopped = False
    while not graph.conflict:
        if nodes >= node_limit or perf_counter() >= deadline:
            limited = True
            break
        nodes += 1
        before = len(trail)
        error = propagate()
        if limited:
            break
        if error:
            if trace:
                recorder.add("reject", error, state)
        else:
            if trace and len(trail) > before:
                recorder.add("deduce", "Suy ra cạnh từ các ràng buộc", state)
            edge = pick_edge()
            if edge is not None:
                try_branch(edge, 1)
                continue
            grid = graph.masks(state)
            if verify_solution(puzzle, grid)[0]:
                solutions.append(grid)
                recorder.add("solved", "Tìm được tuyến A–B", state)
                if len(solutions) >= solution_limit:
                    stopped = True
                    break

        while branches:
            edge, checkpoint, tried = branches.pop()
            rollback(checkpoint)
            if tried == 1:
                try_branch(edge, 0)
                break
        else:
            break
    if not solutions or limited:
        message = "Đã chạm giới hạn tìm kiếm" if limited else (graph.conflict or "Đã duyệt hết nhánh")
        recorder.add("stop", message, graph.initial())
    return finish(graph, recorder, started, nodes, solutions, not stopped and not limited, limited)
