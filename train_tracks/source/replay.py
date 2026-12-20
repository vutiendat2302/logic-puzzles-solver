"""Render the actual recorded search states as a standalone animated GIF."""
from __future__ import annotations

from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from solver import neighbor

INK = "#172941"
BLUE = "#2059b6"
PAPER = "#f3f6fc"
RAIL = "#1765d0"


@lru_cache(maxsize=8)
def font(size, bold=False):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    try:
        return ImageFont.truetype(name, size)
    except OSError:
        return ImageFont.load_default(size=size)


def render_frame(puzzle, edges, frame, title):
    tile = min(58, max(26, 585 // max(puzzle.width, puzzle.height)))
    left, top = 59, 150
    width = max(left + tile * puzzle.width + 65, 450)
    height = top + tile * puzzle.height + 95
    image = Image.new("RGB", (width, height), PAPER)
    draw = ImageDraw.Draw(image)

    def center(cell):
        r, c = cell
        return left + (c + 0.5) * tile, top + (r + 0.5) * tile

    draw.rectangle((0, 0, width, 72), fill=INK)
    draw.text((23, 36), title, fill="white", font=font(23, True), anchor="lm")
    draw.text((23, 91), f"Bước {frame['step']}  ·  {frame['message']}", fill=INK, font=font(14), anchor="lm")
    for r in range(puzzle.height):
        for c in range(puzzle.width):
            x, y = left + c * tile, top + r * tile
            draw.rectangle((x, y, x + tile, y + tile),
                           fill="#e0ebff" if puzzle.givens[r][c] is not None else "white",
                           outline="#bbc9df")
    doors = (puzzle.entrance, puzzle.exit)
    for c, count in enumerate(puzzle.cols):
        x, _ = center((0, c))
        shift = 16 if any(side == "N" and col == c for (_, col), side in doors) else 0
        draw.text((x - shift, top - 8), str(count), fill=INK, font=font(16, True), anchor="ms")
    for r, count in enumerate(puzzle.rows):
        _, y = center((r, 0))
        shift = 14 if any(side == "E" and row == r for (row, _), side in doors) else 0
        draw.text((left + puzzle.width * tile + 17, y - shift), str(count),
                  fill=INK, font=font(16, True), anchor="mm")

    for (a, b), value in zip(edges, frame["values"]):
        if value == 1:
            draw.line([center(a), center(b)], fill=RAIL, width=max(3, tile // 10))
    for label, (cell, side) in (("A", puzzle.entrance), ("B", puzzle.exit)):
        x, y = center(neighbor(cell, side))
        draw.text((x, y), label, fill=INK, font=font(16, True), anchor="mm",
                  stroke_width=3, stroke_fill=PAPER)
    return image


def gif_bytes(puzzle, edges, frames, title="Train Tracks"):
    if not frames:
        raise ValueError("Lượt giải này chưa có lịch sử để tạo GIF.")
    images = [render_frame(puzzle, edges, frame, title) for frame in frames]
    durations = [120] * len(images)
    durations[0] = 550
    durations[-1] = 1300
    with BytesIO() as stream:
        images[0].save(stream, format="GIF", save_all=True, append_images=images[1:],
                       duration=durations, loop=0, optimize=True)
        return stream.getvalue()


def save_gif(path, puzzle, result, title):
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(gif_bytes(puzzle, result.edges, result.frames, title))
    return destination
