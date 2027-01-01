"""Command-line training runner with atomic checkpoints."""

from __future__ import annotations

import argparse
import copy
import json
import os
import subprocess
import sys
from pathlib import Path

from .agents import create_puzzle, learn
from .artifacts import atomic_json, checkpoint, load_json
from .candidates import extract_candidates
from .learning import default_profile
from .learning import calibration_loss
from .news import fetch, from_dir
from .player import play_puzzle
from .validate import validate


def run_supplied_checker(path: Path) -> None:
    checker = Path(__file__).resolve().parent.parent / "tools" / "check_puzzle.py"
    result = subprocess.run([sys.executable, str(checker), str(path)], capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"Supplied checker failed for {path.name}: {result.stdout.strip()} {result.stderr.strip()}")


def load_or_extract_candidates(day: str, articles: list[dict], candidate_dir: Path) -> list[dict]:
    """Persist the profile-independent pool so learned and frozen runs share it exactly."""
    candidate_dir.mkdir(parents=True, exist_ok=True)
    path = candidate_dir / f"{day}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    pool = extract_candidates(day, articles)
    atomic_json(path, pool)
    return pool


def _requested_dates(args, days: dict[str, list[dict]]) -> list[str]:
    if args.dates:
        missing = [day for day in args.dates if day not in days]
        if missing:
            raise SystemExit(f"No input news for requested date(s): {', '.join(missing)}")
        requested = args.dates
    else:
        eligible = sorted(day for day, items in days.items() if len(items) >= 8)
        requested = eligible[-args.rounds:]
    if len(requested) != args.rounds:
        raise SystemExit(f"Expected {args.rounds} distinct dates, received {len(requested)}.")
    if len(set(requested)) != len(requested):
        raise SystemExit("Each round needs a different news date.")
    return requested


def run(args) -> int:
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    days = from_dir(Path(args.news_dir)) if args.news_dir else fetch(args.days_back)
    atomic_json(output / "coverage_report.json", {
        "dates": {day: {"article_count": len(items), "eligible_for_training": len(items) >= 8}
                  for day, items in sorted(days.items())},
        "selection_policy": "training skips dates below eight articles; explicit final dates fail rather than substitute",
    })
    requested = _requested_dates(args, days)
    profile_path = Path(args.profile) if args.profile else output / "profile.json"
    profile = load_json(profile_path, default_profile()) if not args.reset_profile else default_profile()
    log_path = output / "improvement_log.json"
    log = load_json(log_path, [])
    state_path = output / "run_state.json"
    previous_state = load_json(state_path, {})
    completed = set(previous_state.get("completed_artifact_ids", [])) if previous_state.get("dates") == requested else set()
    command = " ".join(sys.argv)
    for index, day in enumerate(requested, 1):
        puzzle_id = f"{args.puzzle_prefix}-{index}"
        if puzzle_id in completed and (output / f"{puzzle_id}.json").exists():
            continue
        try:
            checkpoint(state_path, command=command, dates=requested, stage="candidate_extraction",
                       completed=sorted(completed), retries={"round": index, "date": day})
            articles = days[day]
            if len(articles) < 8:
                raise ValueError(f"{day} has only {len(articles)} news items; eight are required.")
            pool = load_or_extract_candidates(day, articles, Path(args.candidate_dir))
            checkpoint(state_path, command=command, dates=requested, stage="grid_and_clues",
                       completed=sorted(completed), retries={"round": index, "date": day})
            puzzle = create_puzzle(day, articles, profile, puzzle_id, candidates=pool)
            errors = validate(puzzle)
            if errors:
                raise ValueError("Internal validation failed before player simulation: " + "; ".join(errors))
            checkpoint(state_path, command=command, dates=requested, stage="player_simulation",
                       completed=sorted(completed), retries={"round": index, "date": day})
            puzzle["plays"] = play_puzzle(puzzle)
            final_path = output / f"{puzzle_id}.json"
            atomic_json(final_path, puzzle)
            checkpoint(state_path, command=command, dates=requested, stage="supplied_checker",
                       completed=sorted(completed), retries={"round": index, "date": day})
            run_supplied_checker(final_path)
            errors = validate(puzzle, require_plays=True)
            if errors:
                raise ValueError("Internal play validation failed after supplied checker: " + "; ".join(errors))
            profile, entry = learn(profile, puzzle)
            profile.setdefault("training_dates", [])
            if day not in profile["training_dates"]:
                profile["training_dates"].append(day)
            entry["round"] = index
            log.append(entry)
            atomic_json(profile_path, profile)
            atomic_json(log_path, log)
            completed.add(puzzle_id)
            checkpoint(state_path, command=command, dates=requested, stage="round_complete",
                       completed=sorted(completed))
            print(f"{day}: " + ", ".join(f"{p['persona']}={p['words_solved']}/8" for p in puzzle["plays"]))
        except Exception as exc:
            checkpoint(state_path, command=command, dates=requested, stage="failed",
                       completed=sorted(completed), retries={"round": index, "date": day, "error": str(exc)})
            raise
    checkpoint(state_path, command=command, dates=requested, stage="complete", completed=sorted(completed))
    return 0


def run_baseline(args) -> int:
    """Run learned and frozen creators on the same three held-out dates."""
    if not args.dates or len(args.dates) != 3:
        raise SystemExit("baseline requires exactly three explicit held-out --dates")
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    days = from_dir(Path(args.news_dir)) if args.news_dir else fetch(args.days_back)
    atomic_json(output / "coverage_report.json", {
        "dates": {day: {"article_count": len(items), "eligible_for_final": len(items) >= 8}
                  for day, items in sorted(days.items())},
        "selection_policy": "held-out dates are predeclared; insufficient coverage is a recorded failure",
    })
    missing = [day for day in args.dates if day not in days]
    if missing:
        raise SystemExit(f"No input news for held-out date(s): {', '.join(missing)}")
    learned = load_json(Path(args.learned_profile), default_profile())
    overlap = sorted(set(args.dates) & set(learned.get("training_dates", [])))
    if overlap:
        raise SystemExit(f"Held-out dates overlap learned-profile training dates: {', '.join(overlap)}")
    frozen = default_profile()
    candidate_dir = Path(args.candidate_dir)
    rows = []
    for index, day in enumerate(args.dates, 1):
        articles = days[day]
        if len(articles) < 8:
            raise SystemExit(f"{day} has only {len(articles)} news items; final dates are not substituted.")
        pool = load_or_extract_candidates(day, articles, candidate_dir)
        for label, profile in (("learned", copy.deepcopy(learned)), ("frozen", copy.deepcopy(frozen))):
            puzzle_id = f"{label}-final-{index}"
            puzzle = create_puzzle(day, articles, profile, puzzle_id, candidates=pool)
            errors = validate(puzzle)
            if errors:
                raise RuntimeError(f"{label} internal validation failed: {'; '.join(errors)}")
            puzzle["plays"] = play_puzzle(puzzle)
            path = output / f"{puzzle_id}.json"
            atomic_json(path, puzzle)
            run_supplied_checker(path)
            errors = validate(puzzle, require_plays=True)
            if errors:
                raise RuntimeError(f"{label} play validation failed: {'; '.join(errors)}")
            scores = {play["persona"]: play["words_solved"] for play in puzzle["plays"]}
            rows.append({"date": day, "creator": label, "puzzle_id": puzzle_id,
                         "scores": scores, "loss": calibration_loss(scores),
                         "unattempted_words": {play["persona"]: play["unattempted_words"] for play in puzzle["plays"]}})
    learned_losses = [row["loss"] for row in rows if row["creator"] == "learned"]
    frozen_losses = [row["loss"] for row in rows if row["creator"] == "frozen"]
    results = {"version": 1, "dates": args.dates, "conditions": {
        "candidate_pool_shared": True, "profiles_frozen_during_evaluation": True,
        "player_policy": "fixed ordered attempts with persona miss limits",
        "attempt_selection": "puzzle word order", "model": os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")},
        "rows": rows, "aggregate": {
            "learned_mean_loss": sum(learned_losses) / len(learned_losses),
            "frozen_mean_loss": sum(frozen_losses) / len(frozen_losses),
            "learned_minus_frozen": (sum(learned_losses) / len(learned_losses)) - (sum(frozen_losses) / len(frozen_losses)),
        }}
    atomic_json(output / "baseline_results.json", results)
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
    baseline = sub.add_parser("baseline", help="compare learned and frozen creators on three held-out dates")
    baseline.add_argument("--dates", nargs=3, required=True)
    baseline.add_argument("--news-dir")
    baseline.add_argument("--days-back", type=int, default=14)
    baseline.add_argument("--learned-profile", required=True)
    baseline.add_argument("--candidate-dir", default="artifacts/candidates")
    baseline.add_argument("--output-dir", default="artifacts/final")
    baseline.set_defaults(func=run_baseline)
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
