"""Creator and player prompts plus the observable learning update."""

import json

from .candidates import extract_candidates, rank_candidates
from .model import complete, json_from_text
from .validate import PERSONAS, validate

CREATOR_SYSTEM = """You are a crossword constructor. Return only one JSON object, no markdown.
Make a valid connected 9x9 crossword with exactly 8 distinct answers. Grid uses A-Z and #.
Use ordinary crossword numbering, one-based row and column. Every across/down run in the grid
must appear exactly once in words, and every word must match its grid run. Use source facts from
the supplied same-day news only. Clues must be fair, short, specific, and must not contain the
answer (even with punctuation removed). Source published_date must match news_date exactly.
Return fields puzzle_id, news_date, grid, words. Each word has id, direction, row, col, answer,
clue, topic, source {title,url,published_date}. Do not include plays."""

PLAYER_SYSTEM = """You simulate one news reader persona playing a crossword. You never see answers.
Use only the provided clue, grid crossings, and allowed news context. Guess a word only when
you can justify it. Otherwise guess an empty string. Return JSON only: {"attempts":[{"word":"ID",
"guess":"UPPERCASE_OR_EMPTY"}, ...]}. Follow the supplied word order and stop at the persona's
consecutive-miss limit. Correct guesses reset the miss streak. Do not invent extra attempts."""


FULL_ARTICLE_TOPICS = {
    "sports_fan": {"sports"},
    "entertainment_fan": {"entertainment"},
    "current_affairs_fan": {"current_affairs"},
}


def create_puzzle(day: str, articles: list[dict], profile: dict, puzzle_id: str, candidates: list[dict] | None = None) -> dict:
    candidates = candidates if candidates is not None else extract_candidates(day, articles)
    ranked_candidates = rank_candidates(candidates, profile)
    user = {
        "puzzle_id": puzzle_id,
        "news_date": day,
        "candidate_pool": ranked_candidates,
        "learned_creator_profile": profile,
        "objective": "Aim for 5 or 6 of 8 solved for each persona. Use the ranked candidate pool and shared_clue_mode; preserve the fixed player policy.",
    }
    issues = []
    for attempt in range(3):
        retry = {**user, "previous_validation_errors": issues} if issues else user
        puzzle = json_from_text(complete(CREATOR_SYSTEM, json.dumps(retry, ensure_ascii=False), max_tokens=6000))
        puzzle.setdefault("puzzle_id", puzzle_id)
        puzzle.setdefault("news_date", day)
        issues = validate(puzzle)
        if not issues:
            return puzzle
    raise ValueError("Creator could not produce a valid puzzle: " + "; ".join(issues))


def play_puzzle(puzzle: dict) -> list[dict]:
    plays = []
    for persona, miss_limit in PERSONAS.items():
        words = puzzle["words"]
        blank_grid = ["".join("#" if cell == "#" else "." for cell in row) for row in puzzle["grid"]]
        visible_words = [{"id": w["id"], "direction": w["direction"], "row": w["row"], "col": w["col"],
                          "length": len(w["answer"]), "clue": w["clue"], "topic": w["topic"],
                          "headline": w["source"]["title"],
                          "article_text": w["source"].get("text", "") if w["topic"] in FULL_ARTICLE_TOPICS[persona] else ""}
                         for w in words]
        view = {"grid": blank_grid, "words": visible_words, "persona": persona,
                "miss_limit": miss_limit}
        audit_player_view(view, words)
        result = json_from_text(complete(PLAYER_SYSTEM, json.dumps(view, ensure_ascii=False), max_tokens=1600))
        attempts, streak = [], 0
        solved = set()
        provided = result.get("attempts", [])
        for word, raw in zip(words, provided):
            if streak >= miss_limit:
                break
            guess = str(raw.get("guess", "")).strip().upper()
            if guess == word["answer"]:
                solved.add(word["id"]); streak = 0
            else:
                guess = ""
                streak += 1
            attempts.append({"word": word["id"], "guess": guess})
        plays.append({"persona": persona, "attempts": attempts,
                      "gave_up": streak >= miss_limit, "words_solved": len(solved)})
    return plays


def audit_player_view(view: dict, answer_key: list[dict]) -> None:
    """Reject answer-bearing structure without rejecting legitimate source content."""
    allowed_keys = {"id", "direction", "row", "col", "length", "clue", "topic", "headline", "article_text"}
    if any(set(word) - allowed_keys for word in view.get("words", [])):
        raise ValueError("player view contains an answer field")
    if any(cell not in "#." for row in view.get("grid", []) for cell in row):
        raise ValueError("player view contains unrevealed grid letters")
    # Headlines, article text, and clues are explicitly permitted information. Do not scan
    # those fields for answer strings: legitimate news can naturally mention an answer.
    # The structural allowlist and blank grid are the leakage boundary for this non-interactive
    # player call; revealed-letter provenance is added when interactive play is implemented.


def learn(profile: dict, puzzle: dict) -> tuple[dict, dict]:
    previous = json.loads(json.dumps(profile))
    topics = ("sports", "entertainment", "current_affairs", "other")
    topic_hits = {persona: {topic: {"solved": 0, "attempted": 0} for topic in topics} for persona in PERSONAS}
    by_id = {w["id"]: w for w in puzzle["words"]}
    for play in puzzle["plays"]:
        for attempt in play["attempts"]:
            topic = by_id[attempt["word"]]["topic"]
            persona = play["persona"]
            topic_hits[persona][topic]["attempted"] += 1
            if attempt["guess"] == by_id[attempt["word"]]["answer"]:
                topic_hits[persona][topic]["solved"] += 1
    scores = {p["persona"]: p["words_solved"] for p in puzzle["plays"]}
    probs = profile.setdefault("persona_topic_success", {
        persona: {topic: 0.55 for topic in topics} for persona in PERSONAS
    })
    last_scores = profile.setdefault("last_scores", {persona: 5.5 for persona in PERSONAS})
    for persona, score in scores.items():
        last_scores[persona] = score
        for topic, counts in topic_hits[persona].items():
            if counts["attempted"]:
                rate = counts["solved"] / counts["attempted"]
                probs[persona][topic] = round(max(0.10, min(0.90, 0.75 * probs[persona].get(topic, 0.55) + 0.25 * rate)), 4)
    needs = {persona: ("easier" if score < 5 else "harder" if score > 6 else "neutral") for persona, score in scores.items()}
    direct_votes = sum(need == "easier" for need in needs.values())
    hard_votes = sum(need == "harder" for need in needs.values())
    if direct_votes > hard_votes:
        mode = "direct"
    elif hard_votes > direct_votes:
        mode = "contextual"
    else:
        mode = profile.get("shared_clue_mode", "direct") if all(need == "neutral" for need in needs.values()) else "direct"
    profile["persona_need"] = needs
    profile["shared_clue_mode"] = mode
    profile["rounds_seen"] = int(profile.get("rounds_seen", 0)) + 1
    summary = {"puzzle_id": puzzle["puzzle_id"], "news_date": puzzle["news_date"], "words_solved": scores,
               "topic_outcomes": topic_hits, "profile_before": previous,
               "change": {"persona_topic_success": json.loads(json.dumps(probs)),
                          "persona_need": needs, "shared_clue_mode": mode}}
    return profile, summary


