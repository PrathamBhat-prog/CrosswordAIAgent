"""Publish recorded experiment JSON into the static viewer's manifest.

Run after training and held-out evaluation. Copies only explicit artifact files;
never reads or publishes environment variables or credentials.
"""

import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "docs"
DATA = SITE / "data"
TRAINING = ROOT / "artifacts" / "training"
FINAL = ROOT / "artifacts" / "final"


def copy_json(source: Path, destination: Path) -> str:
    destination.parent.mkdir(parents=True, exist_ok=True)
    json.loads(source.read_text(encoding="utf-8"))
    shutil.copyfile(source, destination)
    return destination.relative_to(SITE).as_posix()


def main() -> None:
    manifest = {
        "version": 1,
        "puzzles": [{"id": "sample", "label": "Sample puzzle · illustrative fixture",
                     "kind": "sample", "path": "sample_puzzle.json"}],
        "improvement_log": None, "baseline_results": None, "profile": None,
    }
    for folder, label in ((TRAINING, "Training"), (FINAL, "Held-out")):
        if not folder.exists():
            continue
        for source in sorted(folder.glob("*.json")):
            try:
                data = json.loads(source.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                continue
            if not isinstance(data, dict) or not {"grid", "words", "news_date"} <= data.keys():
                continue
            path = copy_json(source, DATA / folder.name / source.name)
            manifest["puzzles"].append({"id": f"{folder.name}/{source.stem}",
                                        "label": f"{label} · {data['news_date']} · {data.get('puzzle_id', source.stem)}",
                                        "kind": "recorded", "path": path})
    for key, source in (("improvement_log", TRAINING / "improvement_log.json"),
                        ("profile", TRAINING / "profile.json"),
                        ("baseline_results", FINAL / "baseline_results.json")):
        if source.exists():
            manifest[key] = copy_json(source, DATA / source.name)
    (SITE / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Published {len(manifest['puzzles'])} manifest entries")


if __name__ == "__main__":
    main()
