"""Profile-independent candidate extraction and deterministic ranking."""

import json

from .model import complete, json_from_text

CANDIDATE_SYSTEM = """Extract a broad candidate pool for a news crossword. Return only a JSON array.
Use only the supplied same-day articles. Each item must have answer (uppercase letters, 3+ chars),
topic (sports, entertainment, current_affairs, or other), clue_basis (a concise factual statement),
and source_index (zero-based index into the supplied articles). Keep 30-50 distinct, crossword-friendly
answers when the source material permits. Do not optimize for any reader persona or learned profile.
Do not write final clues and do not invent facts."""


def extract_candidates(day: str, articles: list[dict]) -> list[dict]:
    """Extract once from news only; the result is shared by learned and frozen creators."""
    payload = {"news_date": day, "articles": articles}
    raw = json_from_text(complete(CANDIDATE_SYSTEM, json.dumps(payload, ensure_ascii=False), max_tokens=5000))
    if not isinstance(raw, list):
        raise ValueError("Candidate extractor must return a JSON array.")
    clean = []
    seen = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        answer = str(item.get("answer", "")).strip().upper()
        topic = str(item.get("topic", "other"))
        source_index = item.get("source_index")
        if not answer.isalpha() or not 3 <= len(answer) <= 9 or answer in seen:
            continue
        if topic not in {"sports", "entertainment", "current_affairs", "other"}:
            topic = "other"
        if not isinstance(source_index, int) or not 0 <= source_index < len(articles):
            continue
        seen.add(answer)
        source = articles[source_index]
        clean.append({
            "answer": answer,
            "topic": topic,
            "clue_basis": str(item.get("clue_basis", "")).strip(),
            "source_index": source_index,
            "source": source,
        })
    if len(clean) < 8:
        raise ValueError(f"Candidate extractor returned only {len(clean)} viable answers; need at least 8.")
    return clean


def rank_candidates(candidates: list[dict], profile: dict) -> list[dict]:
    """Apply the learned profile after extraction; extraction itself is profile-independent."""
    scores = profile.get("last_scores", {})
    probs = profile.get("persona_topic_success", {})
    needs = profile.get("persona_need", {})
    ranked = []
    for candidate in candidates:
        topic = candidate["topic"]
        score = 0.0
        for persona in ("sports_fan", "entertainment_fan", "current_affairs_fan"):
            s = float(scores.get(persona, 5.5))
            distance = max(0.0, 5.0 - s, s - 6.0)
            p = float(probs.get(persona, {}).get(topic, 0.55))
            if needs.get(persona) == "easier" or s < 5:
                score += (1.0 + distance) * p
            elif needs.get(persona) == "harder" or s > 6:
                score += (1.0 + distance) * (1.0 - p)
            else:
                score += 0.5
        source = candidate.get("source", {})
        source_quality = 0.05 if source.get("title") and source.get("url") else 0.0
        evidence_quality = min(len(candidate.get("clue_basis", "")), 240) / 2400.0
        score += min(len(candidate["answer"]), 9) / 100.0 + source_quality + evidence_quality
        ranked.append((score, candidate))
    ranked.sort(key=lambda pair: (-pair[0], pair[1]["answer"]))
    return [candidate for _, candidate in ranked]


