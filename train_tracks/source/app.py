"""Run the Train Tracks studio on the loopback interface."""
from __future__ import annotations

import argparse
from collections import OrderedDict
import json
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Timer
from urllib.parse import urlsplit
from uuid import uuid4
import webbrowser

from generator import generate_puzzle
from replay import gif_bytes
from solver import (
    DIRECTION_BITS, Graph, Puzzle, partial_error, solve_backtracking, solve_backtracking_bfs, solve_dfs,
    validate_dimensions, verify_solution,
)

ROOT = Path(__file__).resolve().parent
STATIC = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/styles.css": ("styles.css", "text/css"),
}
METHODS = {"dfs": solve_dfs, "backtracking": solve_backtracking, "backtracking-bfs": solve_backtracking_bfs}
TITLES = {"dfs": "DFS cơ bản", "backtracking": "Backtracking thuần", "backtracking-bfs": "Backtracking + BFS"}
RESULTS = OrderedDict()
RESULT_LOCK = Lock()
MAX_JSON_BYTES = 512_000


def public_cases():
    data = json.loads((ROOT.parent / "data/krazydad_train_tracks_15.json").read_text(encoding="utf-8"))
    return [{"schema_version": data["schema_version"], "direction_bits": data["direction_bits"],
             **{key: case[key] for key in ("id", "difficulty", "input", "source")}}
            for case in data["cases"]]


class Handler(BaseHTTPRequestHandler):
    def reply(self, content, mime, status=200, filename=None):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(content)

    def json_reply(self, value, status=200):
        self.reply(json.dumps(value, ensure_ascii=False).encode(), "application/json; charset=utf-8", status)

    def do_GET(self):
        route = urlsplit(self.path).path
        if route in STATIC:
            name, mime = STATIC[route]
            self.reply((ROOT / "web" / name).read_bytes(), mime + "; charset=utf-8")
        elif route == "/api/puzzles":
            self.json_reply(public_cases())
        elif route.startswith("/api/gif/"):
            with RESULT_LOCK:
                item = RESULTS.get(route.removeprefix("/api/gif/"))
            if item is None:
                self.json_reply({"error": "Lịch sử đã hết hạn. Hãy chạy lại lượt giải."}, 404)
                return
            puzzle, method, result = item
            self.reply(gif_bytes(puzzle, result.edges, result.frames, TITLES[method]),
                       "image/gif", filename=f"train-tracks-{method}.gif")
        else:
            self.json_reply({"error": "Không tìm thấy tài nguyên."}, 404)

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_JSON_BYTES:
                raise ValueError("Yêu cầu JSON rỗng hoặc vượt quá dung lượng web hỗ trợ.")
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError("Dữ liệu gửi lên phải là một đối tượng JSON.")
            route = urlsplit(self.path).path
            if route == "/api/generate":
                height, width = body.get("height"), body.get("width")
                validate_dimensions(height, width)
                # Even a compact JSON matrix needs at least two bytes per cell.
                if 2 * height * width > MAX_JSON_BYTES:
                    raise ValueError("Ma trận đề vượt quá dung lượng JSON của web.")
                puzzle = generate_puzzle(height, width, body.get("seed"))
                self.json_reply({"schema_version": 1, "direction_bits": DIRECTION_BITS,
                                 "id": "Đề tự sinh", "difficulty": "custom", "input": puzzle.to_input()})
            elif route in {"/api/check", "/api/validate", "/api/solve"}:
                puzzle = Puzzle.from_input(body.get("input"))
                if route == "/api/check":
                    valid, message = verify_solution(puzzle, body.get("grid"))
                    self.json_reply({"valid": valid, "message": message})
                elif route == "/api/validate":
                    graph = Graph(puzzle)
                    error = partial_error(graph, graph.initial())
                    self.json_reply({"valid": error is None, "message": error or "Đề đã sẵn sàng."})
                else:
                    self.solve(puzzle, body.get("method"))
            else:
                self.json_reply({"error": "Không tìm thấy tài nguyên."}, 404)
        except (ValueError, UnicodeError, RecursionError) as error:
            self.json_reply({"error": str(error)}, 400)

    def solve(self, puzzle, method):
        if not isinstance(method, str) or method not in METHODS:
            raise ValueError("Hãy chọn một trong ba thuật toán giải.")
        result = METHODS[method](puzzle, trace=True)
        identifier = uuid4().hex
        with RESULT_LOCK:
            RESULTS[identifier] = (puzzle, method, result)
            if len(RESULTS) > 8:
                RESULTS.popitem(last=False)
        self.json_reply({
            "status": result.status, "solution": result.solution, "nodes": result.nodes,
            "elapsed_ms": result.elapsed_ms, "edges": result.edges, "frames": result.frames,
            "gif_url": "/api/gif/" + identifier,
        })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        print(f"Train Tracks đang chạy tại {url}", flush=True)
        if not args.no_browser:
            Timer(0.35, webbrowser.open, args=[url]).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
