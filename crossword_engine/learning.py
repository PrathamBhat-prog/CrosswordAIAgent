"""Small, explicit learning state and target-interval evaluation metric."""

from __future__ import annotations

import copy

from .validate import PERSONAS

TOPICS = ("sports", "entertainment", "current_affairs", "other")
PRIOR = 0.55
ALPHA = 0.25
LOWER, UPPER = 0.10, 0.90


def default_profile() -> dict:
    return {
        "version": 1,
        "rounds_seen": 0,
        "hyperparameters": {"prior": PRIOR, "alpha": ALPHA, "probability_bounds": [LOWER, UPPER]},
        "persona_topic_success": {persona: {topic: PRIOR for topic in TOPICS} for persona in PERSONAS},
        "persona_need": {persona: "neutral" for persona in PERSONAS},
        "shared_clue_mode": "direct",
        "last_scores": {persona: 5.5 for persona in PERSONAS},
    }


def interval_distance(score: float) -> float:
    """Distance from the inclusive target interval [5, 6]."""
    return max(0.0, 5.0 - float(score), float(score) - 6.0)


def calibration_loss(scores: dict[str, float]) -> float:
    values = [interval_distance(scores[persona]) for persona in PERSONAS]
    return sum(values) / len(values)


def _need(score: float) -> str:
    if score < 5:
        return "easier"
    if score > 6:
        return "harder"
    return "neutral"


def update(profile: dict, puzzle: dict) -> tuple[dict, dict]:
    before = copy.deepcopy(profile)
    profile.setdefault("version", 1)
    profile.setdefault("hyperparameters", {"prior": PRIOR, "alpha": ALPHA, "probability_bounds": [LOWER, UPPER]})
    probs = profile.setdefault("persona_topic_success", default_profile()["persona_topic_success"])
    by_id = {word["id"]: word for word in puzzle["words"]}
    outcomes = {persona: {topic: {"solved": 0, "attempted": 0} for topic in TOPICS} for persona in PERSONAS}
    scores = {}
    for play in puzzle.get("plays", []):
        persona = play.get("persona")
        if persona not in PERSONAS:
            continue
        scores[persona] = int(play.get("words_solved", 0))
        for attempt in play.get("attempts", []):
            word = by_id.get(attempt.get("word"))
            if not word:
                continue
            topic = word.get("topic", "other") if word.get("topic") in TOPICS else "other"
            outcomes[persona][topic]["attempted"] += 1
            if str(attempt.get("guess", "")).strip().upper() == word["answer"]:
                outcomes[persona][topic]["solved"] += 1

    for persona in PERSONAS:
        score = scores.get(persona, profile.get("last_scores", {}).get(persona, 5.5))
        profile.setdefault("last_scores", {})[persona] = score
        for topic, counts in outcomes[persona].items():
            attempted = counts["attempted"]
            if not attempted:
                continue
            observed = counts["solved"] / attempted
            current = float(probs.setdefault(persona, {}).get(topic, PRIOR))
            probs[persona][topic] = round(max(LOWER, min(UPPER, (1 - ALPHA) * current + ALPHA * observed)), 4)

    needs = {persona: _need(scores.get(persona, 5.5)) for persona in PERSONAS}
    direct_votes = sum(need == "easier" for need in needs.values())
    contextual_votes = sum(need == "harder" for need in needs.values())
    if all(need == "neutral" for need in needs.values()):
        mode = profile.get("shared_clue_mode", "direct")
    elif direct_votes > contextual_votes:
        mode = "direct"
    elif contextual_votes > direct_votes:
        mode = "contextual"
    else:
        mode = "direct"
    profile["persona_need"] = needs
    profile["shared_clue_mode"] = mode
    profile["rounds_seen"] = int(profile.get("rounds_seen", 0)) + 1
    loss = calibration_loss({persona: scores.get(persona, 0) for persona in PERSONAS})
    entry = {
        "puzzle_id": puzzle.get("puzzle_id"),
        "news_date": puzzle.get("news_date"),
        "profile_before": before,
        "scores": scores,
        "metric": {"name": "target_interval_distance", "target": [5, 6], "loss": loss,
                    "per_persona": {persona: interval_distance(scores.get(persona, 0)) for persona in PERSONAS}},
        "topic_outcomes": outcomes,
        "unattempted_words": {play.get("persona"): play.get("unattempted_words", []) for play in puzzle.get("plays", [])},
        "profile_after": copy.deepcopy(profile),
        "update_reason": "bounded exponential smoothing on attempted words only; unattempted words excluded",
    }
    return profile, entry

