"""Creator orchestration: profile-aware selection, deterministic layout, and clue writing."""

from __future__ import annotations

import json
import re

from .candidates import extract_candidates, rank_candidates
from .grid import SearchFailure, build_grid
from .learning import update
from .model import ModelError, complete_json
from .player import play_puzzle
from .validate import validate

CLUE_SYSTEM = """You write fair, short crossword clues for a news crossword. Return only a JSON array
of objects with id and clue. Use only the supplied evidence packet. The clue must identify the fact
without naming or spelling the answer, and must not contain the answer after punctuation is removed.
The shared clue mode is either direct (clear factual wording) or contextual (requires connecting the
news context). Do not include answers, coordinates, or source metadata in the clue."""


def _normalized(value: str) -> str:
    return re.sub(r"[^a-z]", "", value.lower())


def _fallback_clue(candidate: dict) -> str:
    basis = str(candidate.get("clue_basis", "")).strip()
    answer = _normalized(candidate.get("answer", ""))
    if basis and answer not in _normalized(basis):
        return basis
    return f"A {candidate.get('topic', 'news')} development reported that day."


def _write_clues(words: list[dict], mode: str) -> None:
    evidence = [{
        "id": word["id"], "answer": word["answer"], "topic": word["topic"],
        "evidence": word["evidence"], "source_title": word["source"].get("title", ""),
    } for word in words]
    payload = {"shared_clue_mode": mode, "evidence": evidence}
    errors: list[str] = []
    for _ in range(3):
        try:
            raw = complete_json(CLUE_SYSTEM, json.dumps({**payload, "previous_errors": errors}, ensure_ascii=False),
                                max_tokens=2200, attempts=2)
            if not isinstance(raw, list):
                raise ValueError("clue response must be an array")
            by_id = {item.get("id"): str(item.get("clue", "")).strip() for item in raw if isinstance(item, dict)}
            missing = [word["id"] for word in words if not by_id.get(word["id"])]
            unsafe = [word["id"] for word in words if _normalized(word["answer"]) in _normalized(by_id.get(word["id"], ""))]
            if missing or unsafe:
                errors = [f"missing={missing}", f"answer_leak={unsafe}"]
                continue
            for word in words:
                word["clue"] = by_id[word["id"]]
            return
        except (ModelError, ValueError, TypeError) as exc:
            errors = [str(exc)]
    for word in words:
        word["clue"] = _fallback_clue(word)


def create_puzzle(day: str, articles: list[dict], profile: dict, puzzle_id: str,
                  candidates: list[dict] | None = None) -> dict:
    """Create a puzzle without letting the LLM choose grid geometry."""
    candidates = candidates if candidates is not None else extract_candidates(day, articles)
    ranked = rank_candidates(candidates, profile)
    try:
        layout = build_grid(ranked)
    except SearchFailure as exc:
        try:
            layout = build_grid(ranked, max_nodes=250_000, candidate_limit=min(len(ranked), 50))
        except SearchFailure as retry_exc:
            raise ValueError(f"Grid construction failed: {exc}; retry: {retry_exc}") from retry_exc

    words = []
    for run_id, (direction, row, col, answer) in sorted(layout["runs"].items()):
        placement = next((item for item in layout["placements"]
                          if item.direction == direction and item.row + 1 == row and item.col + 1 == col
                          and item.candidate["answer"] == answer), None)
        if placement is None:
            raise ValueError(f"grid run {run_id} has no candidate metadata")
        candidate = placement.candidate
        words.append({
            "id": run_id, "direction": direction, "row": row, "col": col,
            "answer": answer, "topic": candidate["topic"], "source": candidate["source"],
            "evidence": candidate.get("clue_basis", ""), "clue": "",
        })
    mode = profile.get("shared_clue_mode", "direct")
    _write_clues(words, mode)
    puzzle = {
        "puzzle_id": puzzle_id, "news_date": day, "grid": layout["grid"], "words": words,
        "creator": {"candidate_pool_size": len(candidates), "grid_search_nodes": layout["nodes"],
                    "shared_clue_mode": mode, "profile_round": profile.get("rounds_seen", 0)},
        "objective": {"metric": "mean(max(0, 5-s, s-6))", "target_interval": [5, 6]},
    }
    issues = validate(puzzle)
    if issues:
        raise ValueError("Creator produced an invalid deterministic puzzle: " + "; ".join(issues))
    return puzzle


def learn(profile: dict, puzzle: dict) -> tuple[dict, dict]:
    return update(profile, puzzle)

