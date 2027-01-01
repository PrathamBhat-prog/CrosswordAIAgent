"""Local FastAPI viewer for generated crossword JSON artifacts."""

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse

ROOT = Path(__file__).resolve().parent
app = FastAPI(title="News Crossword Viewer")


@app.get("/", response_class=HTMLResponse)
def home():
    return (ROOT / "web" / "index.html").read_text(encoding="utf-8")


def _puzzle_files():
    paths = list((ROOT / "artifacts").rglob("*.json")) if (ROOT / "artifacts").exists() else []
    paths += list((ROOT / "tests" / "fixtures").glob("*.json"))
    return sorted(path for path in paths if path.name != "profile.json")


@app.get("/api/puzzles")
def list_puzzles():
    return [{"id": path.relative_to(ROOT).as_posix(), "name": path.name} for path in _puzzle_files()]


@app.get("/api/puzzle")
def get_puzzle(id: str):
    allowed = {path.relative_to(ROOT).as_posix(): path for path in _puzzle_files()}
    path = allowed.get(id)
    if path is None:
        raise HTTPException(status_code=404, detail="Puzzle JSON not found")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=422, detail=f"Could not read puzzle JSON: {exc}") from exc
