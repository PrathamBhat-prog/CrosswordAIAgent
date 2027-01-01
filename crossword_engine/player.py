"""Persona-specific allowlisted views and one fixed attempt-selection policy."""

from __future__ import annotations

import json

from .model import complete_json
from .validate import PERSONAS

PLAYER_SYSTEM = """You are a fixed-policy crossword player simulation. You never see answers.
Process words in the supplied order and make exactly one attempt for the requested word.
Use only the clue, length, permitted news context, and letters currently revealed by accepted
crossing guesses. Return JSON only: {\"guess\": \"UPPERCASE_OR_EMPTY\"}. Return an empty guess
when the evidence is insufficient. Do not invent a different word or attempt another word."""

FULL_ARTICLE_TOPICS = {
    "sports_fan": {"sports"},
    "entertainment_fan": {"entertainment"},
    "current_affairs_fan": {"current_affairs"},
}


def _render_grid(puzzle: dict, solved_ids: set[str]) -> list[str]:
    cells = [["#" if value == "#" else "." for value in row] for row in puzzle["grid"]]
    for word in puzzle["words"]:
        if word["id"] not in solved_ids:
            continue
        dr, dc = (0, 1) if word["direction"] == "across" else (1, 0)
        for index, letter in enumerate(word["answer"]):
            cells[word["row"] - 1 + dr * index][word["col"] - 1 + dc * index] = letter
    return ["".join(row) for row in cells]


def build_view(puzzle: dict, persona: str, solved_ids: set[str]) -> dict:
    words = []
    for word in puzzle["words"]:
        source = word.get("source") or {}
        topic = word.get("topic", "other")
        words.append({
            "id": word["id"], "direction": word["direction"], "row": word["row"], "col": word["col"],
            "length": len(word["answer"]), "clue": word["clue"], "topic": topic,
            "headline": source.get("title", ""),
            "article_text": source.get("text", source.get("summary", "")) if topic in FULL_ARTICLE_TOPICS[persona] else "",
        })
    view = {
        "grid": _render_grid(puzzle, solved_ids),
        "words": words,
        "persona": persona,
        "miss_limit": PERSONAS[persona],
        "target_word": None,
        "revealed_from_solved_words": sorted(solved_ids),
    }
    return view


def audit_player_view(view: dict, answer_key: list[dict], solved_ids: set[str] | None = None) -> None:
    """Reject unauthorized answer-bearing fields while permitting source text and crossings."""
    solved_ids = solved_ids or set()
    allowed_keys = {"id", "direction", "row", "col", "length", "clue", "topic", "headline", "article_text"}
    if any(set(word) - allowed_keys for word in view.get("words", [])):
        raise ValueError("player view contains an answer-bearing field")
    if any(cell not in "#.ABCDEFGHIJKLMNOPQRSTUVWXYZ" for row in view.get("grid", []) for cell in row):
        raise ValueError("player view contains an invalid grid character")
    by_id = {word["id"]: word for word in answer_key}
    expected = {word["id"] for word in answer_key}
    if not solved_ids <= expected:
        raise ValueError("revealed-letter provenance references an unknown word")
    # Reconstruct the only letters permitted by the accepted solved answers.
    expected_letters = [["#" if cell == "#" else "." for cell in row] for row in view.get("grid", [])]
    for word in answer_key:
        if word["id"] not in solved_ids:
            continue
        dr, dc = (0, 1) if word["direction"] == "across" else (1, 0)
        for index, letter in enumerate(word["answer"]):
            row = word["row"] - 1 + dr * index
            col = word["col"] - 1 + dc * index
            if 0 <= row < len(expected_letters) and 0 <= col < len(expected_letters[row]):
                expected_letters[row][col] = letter
    if ["".join(row) for row in expected_letters] != view.get("grid", []):
        raise ValueError("revealed grid letters lack accepted-guess provenance")
    # Do not scan headlines, article text, or clues for answers: permitted news may
    # naturally contain an answer string. Only structural fields are checked here.
    for word in view.get("words", []):
        if "answer" in word or "source" in word:
            raise ValueError("player view contains creator-side answer metadata")


def play_puzzle(puzzle: dict) -> list[dict]:
    plays = []
    words = puzzle["words"]  # fixed order is the fixed attempt-selection strategy
    for persona, miss_limit in PERSONAS.items():
        attempts, solved, miss_streak = [], set(), 0
        for word in words:
            if miss_streak >= miss_limit:
                break
            view = build_view(puzzle, persona, solved)
            view["target_word"] = word["id"]
            audit_player_view(view, words, solved)
            payload = complete_json(PLAYER_SYSTEM, json.dumps(view, ensure_ascii=False), max_tokens=500, attempts=2)
            guess = str(payload.get("guess", "") if isinstance(payload, dict) else "").strip().upper()
            if guess == word["answer"]:
                solved.add(word["id"])
                miss_streak = 0
            else:
                guess = ""
                miss_streak += 1
            attempts.append({"word": word["id"], "guess": guess})
        attempted_ids = {attempt["word"] for attempt in attempts}
        unattempted = [word["id"] for word in words if word["id"] not in attempted_ids]
        plays.append({"persona": persona, "attempts": attempts, "gave_up": miss_streak >= miss_limit,
                      "words_solved": len(solved), "miss_streak": miss_streak,
                      "unattempted_words": unattempted})
    return plays

