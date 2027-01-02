"""Validate and publish real crossword experiment artifacts to the static site.

The builder never inserts the test fixture. Incomplete runs are published with an
explicit blocked status and no baseline claim, so an old dashboard cannot masquerade
as a completed experiment.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sys
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "docs"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from crossword_engine.validate import validate


def _read(path: Path, errors: list[str]):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        errors.append(f"Missing {path.name}")
    except (OSError, ValueError) as exc:
        errors.append(f"Cannot read {path.name}: {exc}")
    return None


def _real_source_urls(puzzle: dict, errors: list[str], label: str) -> None:
    for word in puzzle.get("words", []):
        source = word.get("source") or {}
        url = source.get("url", "")
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            errors.append(f"{label} {word.get('id', '?')} has no valid article URL")
        elif parsed.hostname == "example.com" or parsed.hostname.endswith(".example.com"):
            errors.append(f"{label} {word.get('id', '?')} still has an illustrative example.com URL")


def _load_puzzles(folder: Path, prefix: str, errors: list[str]) -> list[tuple[Path, dict]]:
    found = []
    for path in sorted(folder.glob("*.json")) if folder.exists() else []:
        if path.name in {"profile.json", "improvement_log.json", "run_state.json", "coverage_report.json",
                         "baseline_results.json"} or path.name.startswith("candidates"):
            continue
        data = _read(path, errors)
        if not isinstance(data, dict) or not {"grid", "words", "news_date"} <= data.keys():
            continue
        issues = validate(data, require_plays=True)
        if issues:
            errors.append(f"{path.name} failed puzzle validation: {'; '.join(issues)}")
            continue
        _real_source_urls(data, errors, path.name)
        found.append((path, data))
    return found


def _copy_artifact(source: Path, site: Path, relative: str) -> str:
    destination = site / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    return relative


def build_manifest(root: Path = ROOT, site: Path = SITE) -> dict:
    training = root / "artifacts" / "training"
    final = root / "artifacts" / "final"
    errors: list[str] = []
    training_puzzles = _load_puzzles(training, "training", errors)
    final_puzzles = _load_puzzles(final, "held-out", errors)
    log = _read(training / "improvement_log.json", errors)
    profile = _read(training / "profile.json", errors)
    baseline = _read(final / "baseline_results.json", errors)

    training_dates = [data.get("news_date") for _, data in training_puzzles]
    if len(training_puzzles) != 5 or len(set(training_dates)) != 5:
        errors.append(f"Expected five validated training puzzles on distinct dates; found {len(training_puzzles)}")
    if not isinstance(log, list) or len(log) != 5:
        errors.append("Expected exactly five recorded training rounds in improvement_log.json")
    elif [entry.get("round") for entry in log] != [1, 2, 3, 4, 5]:
        errors.append("Training log must contain rounds 1 through 5 in order")
    elif {entry.get("news_date") for entry in log} != set(training_dates):
        errors.append("Training log dates do not match the published training puzzles")
    if not isinstance(profile, dict) or int(profile.get("rounds_seen", -1)) != 5:
        errors.append("Learned profile must record exactly five training rounds")
    elif set(profile.get("training_dates", [])) != set(training_dates):
        errors.append("Learned profile training_dates do not match the published training puzzles")

    heldout_dates = baseline.get("dates", []) if isinstance(baseline, dict) else []
    if len(heldout_dates) != 3 or len(set(heldout_dates)) != 3:
        errors.append("Expected exactly three distinct predeclared held-out dates")
    if set(heldout_dates) & set(training_dates):
        errors.append("Held-out dates overlap training dates")
    rows = baseline.get("rows", []) if isinstance(baseline, dict) else []
    expected = {(day, creator) for day in heldout_dates for creator in ("learned", "frozen")}
    actual = {(row.get("date"), row.get("creator")) for row in rows if isinstance(row, dict)}
    if len(rows) != 6 or actual != expected:
        errors.append("Held-out results must contain one learned and one frozen row for each of three dates")
    conditions = baseline.get("conditions", {}) if isinstance(baseline, dict) else {}
    if conditions.get("candidate_pool_shared") is not True or conditions.get("profiles_frozen_during_evaluation") is not True:
        errors.append("Held-out comparison is missing shared-pool or frozen-profile controls")
    if conditions.get("player_policy") != "fixed ordered attempts with persona miss limits" or conditions.get("attempt_selection") != "puzzle word order":
        errors.append("Held-out comparison does not record the fixed player and attempt-selection policy")

    actual_final_ids = {data.get("puzzle_id") for _, data in final_puzzles}
    expected_ids = {row.get("puzzle_id") for row in rows if isinstance(row, dict)}
    if expected_ids and not expected_ids <= actual_final_ids:
        errors.append("Held-out result rows reference puzzle files that are not present and validated")

    complete = not errors
    manifest = {
        "version": 2,
        "experiment": {
            "status": "complete" if complete else "blocked",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "training_rounds": len(log) if isinstance(log, list) else 0,
            "held_out_dates": heldout_dates if complete else [],
            "errors": errors,
            "limitations": "Five training rounds and three held-out dates provide a small exploratory comparison, not strong evidence of generalisation.",
        },
        "puzzles": [],
        "improvement_log": None,
        "baseline_results": None,
        "profile": None,
    }

    if complete:
        for folder_name, collection, label in (
            ("training", training_puzzles, "Training"),
            ("final", final_puzzles, "Held-out"),
        ):
            for source, data in collection:
                relative = f"data/{folder_name}/{source.name}"
                path = _copy_artifact(source, site, relative)
                manifest["puzzles"].append({
                    "id": str(data.get("puzzle_id", source.stem)),
                    "label": f"{label} · {data['news_date']} · {data.get('puzzle_id', source.stem)}",
                    "kind": folder_name,
                    "path": path,
                    "news_date": data["news_date"],
                })
        manifest["improvement_log"] = _copy_artifact(training / "improvement_log.json", site, "data/improvement_log.json")
        manifest["profile"] = _copy_artifact(training / "profile.json", site, "data/profile.json")
        manifest["baseline_results"] = _copy_artifact(final / "baseline_results.json", site, "data/baseline_results.json")

    site.mkdir(parents=True, exist_ok=True)
    temporary = site / "manifest.json.tmp"
    temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(site / "manifest.json")
    return manifest


def main() -> None:
    manifest = build_manifest()
    print(f"Experiment bundle: {manifest['experiment']['status']}")
    print(f"Published {len(manifest['puzzles'])} validated puzzle artifacts")
    for error in manifest["experiment"]["errors"]:
        print(f"BLOCKED: {error}")


if __name__ == "__main__":
    main()

