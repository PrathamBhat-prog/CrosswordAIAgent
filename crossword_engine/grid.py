"""Deterministic constrained search for a connected 9x9 crossword layout."""

from __future__ import annotations

from dataclasses import dataclass

SIZE = 9


class SearchFailure(RuntimeError):
    """Raised when no valid eight-word layout is found within the search budget."""


@dataclass(frozen=True)
class Placement:
    candidate: dict
    direction: str
    row: int
    col: int


def _at(grid: list[list[str]], row: int, col: int) -> str:
    if 0 <= row < SIZE and 0 <= col < SIZE:
        return grid[row][col]
    return "#"


def _cells(answer: str, row: int, col: int, direction: str):
    dr, dc = (0, 1) if direction == "across" else (1, 0)
    for index, letter in enumerate(answer):
        yield row + dr * index, col + dc * index, letter


def _can_place(grid: list[list[str]], answer: str, row: int, col: int, direction: str, *, first: bool = False) -> bool:
    length = len(answer)
    dr, dc = (0, 1) if direction == "across" else (1, 0)
    end_row, end_col = row + dr * (length - 1), col + dc * (length - 1)
    if not (0 <= row < SIZE and 0 <= col < SIZE and 0 <= end_row < SIZE and 0 <= end_col < SIZE):
        return False
    if _at(grid, row - dr, col - dc) != "#" or _at(grid, end_row + dr, end_col + dc) != "#":
        return False
    crossing = False
    for y, x, letter in _cells(answer, row, col, direction):
        existing = grid[y][x]
        if existing != "#":
            if existing != letter:
                return False
            crossing = True
        if direction == "across":
            side_a, side_b = _at(grid, y - 1, x), _at(grid, y + 1, x)
        else:
            side_a, side_b = _at(grid, y, x - 1), _at(grid, y, x + 1)
        # Parallel adjacency is not a legal crossword crossing. Existing cells
        # are allowed because they are the perpendicular word being crossed.
        if existing == "#" and (side_a != "#" or side_b != "#"):
            return False
    return first or crossing


def _place(grid: list[list[str]], placement: Placement) -> list[tuple[int, int]]:
    changed = []
    for row, col, letter in _cells(placement.candidate["answer"], placement.row, placement.col, placement.direction):
        if grid[row][col] == "#":
            grid[row][col] = letter
            changed.append((row, col))
    return changed


def _undo(grid: list[list[str]], changed: list[tuple[int, int]]) -> None:
    for row, col in changed:
        grid[row][col] = "#"


def numbered_runs(grid: list[str]) -> dict[str, tuple[str, int, int, str]]:
    """Return checker-compatible run metadata using one-based coordinates."""
    cells = [list(row) for row in grid]

    def at(row: int, col: int) -> str:
        if 0 <= row < SIZE and 0 <= col < SIZE:
            return cells[row][col]
        return "#"

    runs: dict[str, tuple[str, int, int, str]] = {}
    number = 0
    for row in range(SIZE):
        for col in range(SIZE):
            if at(row, col) == "#":
                continue
            starts = []
            for direction, dr, dc in (("across", 0, 1), ("down", 1, 0)):
                if at(row - dr, col - dc) == "#" and at(row + dr, col + dc) != "#":
                    letters, y, x = [], row, col
                    while at(y, x) != "#":
                        letters.append(at(y, x))
                        y, x = y + dr, x + dc
                    starts.append((direction, "".join(letters)))
            if starts:
                number += 1
                for direction, answer in starts:
                    runs[f"{number}{direction[0].upper()}"] = (direction, row + 1, col + 1, answer)
    return runs


def _valid_layout(grid: list[list[str]], placements: list[Placement]) -> bool:
    rows = ["".join(row) for row in grid]
    runs = numbered_runs(rows)
    if len(runs) != len(placements) or any(len(value[3]) < 3 for value in runs.values()):
        return False
    expected = {(p.direction, p.row + 1, p.col + 1, p.candidate["answer"]) for p in placements}
    return set(runs.values()) == expected


def build_grid(candidates: list[dict], *, max_nodes: int = 100_000, candidate_limit: int = 36) -> dict:
    """Search a stable candidate ordering for eight compatible connected words."""
    pool = [c for c in candidates if 3 <= len(c.get("answer", "")) <= SIZE]
    # Candidate order is the creator's learned ranking. Search remains
    # deterministic because placement and candidate traversal are deterministic.
    pool = pool[:candidate_limit]
    if len(pool) < 8:
        raise SearchFailure("fewer than eight candidates fit the 3-9 letter grid constraint")

    nodes = 0
    grid = [["#"] * SIZE for _ in range(SIZE)]

    def search(placements: list[Placement], used: set[str]) -> list[Placement] | None:
        nonlocal nodes
        nodes += 1
        if nodes > max_nodes:
            return None
        if len(placements) == 8:
            return placements if _valid_layout(grid, placements) else None
        if not placements:
            # Try a centered seed first, then every legal anchor. A non-centered
            # seed is often necessary when later words must cross at an endpoint.
            for candidate in pool:
                for direction in ("across", "down"):
                    length = len(candidate["answer"])
                    anchors = [(SIZE - length) // 2]
                    anchors.extend(index for index in range(SIZE) if index not in anchors)
                    for row in anchors:
                        for col in anchors:
                            placement = Placement(candidate, direction, row, col)
                            if not _can_place(grid, candidate["answer"], row, col, direction, first=True):
                                continue
                            changed = _place(grid, placement)
                            result = search([placement], {candidate["answer"]})
                            _undo(grid, changed)
                            if result:
                                return result
            return None

        # Long, high-ranked words first. Positions are lexicographic, making
        # retries reproducible while crossing existing letters whenever possible.
        for candidate in pool:
            answer = candidate["answer"]
            if answer in used:
                continue
            for direction in ("across", "down"):
                for row in range(SIZE):
                    for col in range(SIZE):
                        if not _can_place(grid, answer, row, col, direction):
                            continue
                        placement = Placement(candidate, direction, row, col)
                        changed = _place(grid, placement)
                        result = search(placements + [placement], used | {answer})
                        _undo(grid, changed)
                        if result:
                            return result
        return None

    found = search([], set())
    if not found:
        raise SearchFailure(f"no valid eight-word layout found after {nodes} search nodes")
    final_grid = [["#"] * SIZE for _ in range(SIZE)]
    for placement in found:
        _place(final_grid, placement)
    return {
        "grid": ["".join(row) for row in final_grid],
        "placements": found,
        "nodes": nodes,
        "runs": numbered_runs(["".join(row) for row in final_grid]),
    }
