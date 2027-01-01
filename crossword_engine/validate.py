"""Structural validation aligned with the supplied assignment checker."""

import datetime as dt
import re

SIZE = 9
PERSONAS = {"sports_fan": 3, "entertainment_fan": 4, "current_affairs_fan": 6}
TOPICS = {"sports", "entertainment", "current_affairs", "other"}


def validate(puzzle: dict, require_plays: bool = False) -> list[str]:
    errors = []
    grid = puzzle.get("grid", [])
    if len(grid) != SIZE or any(not isinstance(r, str) or len(r) != SIZE or not re.fullmatch(r"[A-Z#]+", r) for r in grid):
        return ["grid must be 9 strings of 9 characters, A-Z or #"]
    at = lambda r, c: grid[r][c] if 0 <= r < SIZE and 0 <= c < SIZE else "#"
    runs, number = {}, 0
    for r in range(SIZE):
        for c in range(SIZE):
            if at(r, c) == "#":
                continue
            starts = []
            for direction, dr, dc in (("across", 0, 1), ("down", 1, 0)):
                if at(r-dr, c-dc) == "#" and at(r+dr, c+dc) != "#":
                    chars, y, x = [], r, c
                    while at(y, x) != "#":
                        chars.append(at(y, x)); y += dr; x += dc
                    starts.append((direction, "".join(chars)))
            if starts:
                number += 1
                for direction, answer in starts:
                    runs[f"{number}{direction[0].upper()}"] = (direction, r+1, c+1, answer)
    words = puzzle.get("words", [])
    by_id = {w.get("id"): w for w in words if isinstance(w, dict)}
    if len(words) != 8 or len(by_id) != 8:
        errors.append("need exactly 8 words with unique ids")
    if len({w.get("answer") for w in words if isinstance(w, dict)}) != len(words):
        errors.append("duplicate answer")
    listed = {k: (w.get("direction"), w.get("row"), w.get("col"), w.get("answer")) for k, w in by_id.items()}
    for key in runs.keys() | listed.keys():
        if runs.get(key) != listed.get(key):
            errors.append(f"{key}: grid has {runs.get(key)}, words has {listed.get(key)}")
    cells = {(r, c) for r in range(SIZE) for c in range(SIZE) if at(r, c) != "#"}
    seen, todo = set(), [next(iter(cells))] if cells else []
    while todo:
        r, c = todo.pop()
        if (r, c) in seen or (r, c) not in cells:
            continue
        seen.add((r, c)); todo.extend(((r+1,c),(r-1,c),(r,c+1),(r,c-1)))
    if seen != cells:
        errors.append("words are not all connected")
    try:
        dt.date.fromisoformat(puzzle["news_date"])
    except (KeyError, ValueError, TypeError):
        errors.append("news_date must be an ISO date")
    for key, word in by_id.items():
        answer = word.get("answer", "")
        if not isinstance(answer, str) or not re.fullmatch(r"[A-Z]{3,}", answer):
            errors.append(f"{key}: answer must be 3+ uppercase letters")
        if word.get("topic") not in TOPICS:
            errors.append(f"{key}: unknown topic")
        if answer and answer.lower() in re.sub(r"[^a-z]", "", str(word.get("clue", "")).lower()):
            errors.append(f"{key}: clue contains answer")
        source = word.get("source") or {}
        if not str(source.get("url", "")).startswith("http"):
            errors.append(f"{key}: bad source url")
        if source.get("published_date") != puzzle.get("news_date"):
            errors.append(f"{key}: source date differs from news_date")
    if require_plays:
        plays = puzzle.get("plays", [])
        if sorted(p.get("persona") for p in plays) != sorted(PERSONAS):
            errors.append("need one play per persona")
        for play in plays:
            who = play.get("persona")
            if who not in PERSONAS:
                continue
            streak, solved = 0, set()
            for attempt in play.get("attempts", []):
                word = by_id.get(attempt.get("word"))
                if word is None:
                    errors.append(f"{who}: unknown word {attempt.get('word')}"); continue
                if streak >= PERSONAS[who]:
                    errors.append(f"{who}: kept playing after giving up"); break
                if attempt.get("guess", "").strip().upper() == word.get("answer"):
                    solved.add(word["id"]); streak = 0
                else:
                    streak += 1
            if play.get("gave_up") != (streak >= PERSONAS[who]):
                errors.append(f"{who}: gave_up does not match attempts")
            if play.get("words_solved") != len(solved):
                errors.append(f"{who}: words_solved should be {len(solved)}")
            attempted = [attempt.get("word") for attempt in play.get("attempts", [])]
            expected_unattempted = [word_id for word_id in by_id if word_id not in attempted]
            actual_unattempted = play.get("unattempted_words", [])
            if actual_unattempted != expected_unattempted:
                errors.append(f"{who}: unattempted_words must preserve fixed word order")
            if not play.get("gave_up") and actual_unattempted:
                errors.append(f"{who}: unattempted words require abandonment")
    return errors


