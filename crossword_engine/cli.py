"""Command line orchestration for training and final runs."""

import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

from .agents import create_puzzle, learn, play_puzzle
from .candidates import extract_candidates
from .news import fetch, from_dir
from .validate import validate

DEFAULT_PROFILE = {
    "rounds_seen": 0,
    "persona_topic_success": {
        persona: {topic: 0.55 for topic in ("sports", "entertainment", "current_affairs", "other")}
        for persona in ("sports_fan", "entertainment_fan", "current_affairs_fan")
    },
    "persona_need": {"sports_fan": "neutral", "entertainment_fan": "neutral", "current_affairs_fan": "neutral"},
    "shared_clue_mode": "direct",
    "last_scores": {"sports_fan": 5.5, "entertainment_fan": 5.5, "current_affairs_fan": 5.5},
}


def run_supplied_checker(path: Path) -> None:
    checker = Path(__file__).resolve().parent.parent / "tools" / "check_puzzle.py"
    result = subprocess.run([sys.executable, str(checker), str(path)], capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"Supplied checker failed for {path.name}: {result.stdout.strip()} {result.stderr.strip()}")


def load_or_extract_candidates(day: str, articles: list[dict], candidate_dir: Path) -> list[dict]:
    """Persist the profile-independent pool so learned and frozen runs share it exactly."""
    candidate_dir.mkdir(parents=True, exist_ok=True)
    path = candidate_dir / f"{day}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    pool = extract_candidates(day, articles)
    path.write_text(json.dumps(pool, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return pool


def run(args) -> int:
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    if args.news_dir:
        days = from_dir(Path(args.news_dir))
    else:
        days = fetch(args.days_back)
    eligible = sorted(day for day, items in days.items() if len(items) >= 8)
    if args.dates:
        requested = args.dates
        missing = [day for day in requested if day not in days]
        if missing:
            raise SystemExit(f"No input news for requested date(s): {', '.join(missing)}")
    else:
        requested = eligible[-args.rounds:]
    if len(requested) != args.rounds:
        raise SystemExit(f"Expected {args.rounds} distinct dates, received {len(requested)}.")
    if len(set(requested)) != len(requested):
        raise SystemExit("Each round needs a different news date.")
    profile_path = Path(args.profile) if args.profile else output / "profile.json"
    profile = json.loads(profile_path.read_text(encoding="utf-8")) if profile_path.exists() and not args.reset_profile else json.loads(json.dumps(DEFAULT_PROFILE))
    log = []
    for index, day in enumerate(requested, 1):
        articles = days[day]
        if len(articles) < 8:
            raise SystemExit(f"{day} has only {len(articles)} news items; eight are required.")
        puzzle_id = f"{args.puzzle_prefix}-{index}"
        # Extraction is deliberately profile-independent so learned and frozen creators
        # receive the same candidate pool in a baseline comparison.
        candidate_pool = load_or_extract_candidates(day, articles, Path(args.candidate_dir))
        puzzle = create_puzzle(day, articles, profile, puzzle_id, candidates=candidate_pool)
        internal_errors = validate(puzzle)
        if internal_errors:
            raise SystemExit(f"Internal validation failed before player simulation: {'; '.join(internal_errors)}")
        puzzle["plays"] = play_puzzle(puzzle)
        final_path = output / f"{puzzle_id}.json"
        final_path.write_text(json.dumps(puzzle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        run_supplied_checker(final_path)
        errors = validate(puzzle, require_plays=True)
        if errors:
            raise SystemExit(f"Internal play validation failed after supplied checker: {'; '.join(errors)}")
        profile, entry = learn(profile, puzzle)
        entry["round"] = index
        log.append(entry)
        profile_path.parent.mkdir(parents=True, exist_ok=True)
        profile_path.write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (output / "improvement_log.json").write_text(json.dumps(log, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"{day}: " + ", ".join(f"{p['persona']}={p['words_solved']}/8" for p in puzzle["plays"]))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="crossword_engine")
    sub = parser.add_subparsers(dest="command", required=True)
    command = sub.add_parser("run", help="create, play, learn, and save a multi-day run")
    command.add_argument("--rounds", type=int, default=5)
    command.add_argument("--dates", nargs="+", help="exact ISO dates to run")
    command.add_argument("--news-dir", help="directory of same-day JSON article arrays")
    command.add_argument("--days-back", type=int, default=14)
    command.add_argument("--output-dir", default="artifacts/training")
    command.add_argument("--profile", help="load and update a learning profile at this path")
    command.add_argument("--candidate-dir", default="artifacts/candidates", help="shared profile-independent candidate cache")
    command.add_argument("--puzzle-prefix", default="training")
    command.add_argument("--reset-profile", action="store_true")
    command.set_defaults(func=run)
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())


