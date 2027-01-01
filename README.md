# News Crossword Engine

A small, reproducible Python project for the dubdub crossword assignment. It builds a 9x9 crossword from same-day news items, simulates three fixed reader personas, and updates a persistent creator profile after every training round.

## Requirements

- Python 3.11+
- `GROQ_API_KEY` in the environment for generation and play
- Network access for the built-in RSS news collector; alternatively provide a JSON news bundle

No third-party Python packages are needed. The assignment checker is included in the starter files under `tools/check_puzzle.py`.

## Start

```powershell
$env:GROQ_API_KEY = "..."
python -m crossword_engine run --rounds 5
```

For controlled runs, pass one news JSON file per date. Each file is a JSON array of objects with `title`, `url`, `published_date`, `topic`, and `text` (or `summary`).

```powershell
python -m crossword_engine run --rounds 5 --news-dir data/news
```

The runner writes puzzles and a machine-authored improvement log to `artifacts/training/`. A final unseen-news run can be made with:

```powershell
python -m crossword_engine run --rounds 3 --news-dir data/final-news --output-dir artifacts/final --puzzle-prefix final
```

To carry the learned training profile into the final run, point `--profile` at the training profile:

```powershell
python -m crossword_engine run --rounds 3 --news-dir data/final-news --output-dir artifacts/final --puzzle-prefix final --profile artifacts/training/profile.json
```

For learned-versus-frozen comparisons, pass the same `--candidate-dir` to both runs. Candidate extraction is profile-independent and cached by news date so both creators see identical candidate pools.

Each input date must have enough same-day news to support eight distinct answers. Keep the input files and generated artifacts with the submission so the run can be reproduced.

## Design

- Candidate extraction runs from the normalized news bundle alone. The same candidate pool can be shared by learned and frozen creators for a fair comparison.
- A deterministic structural validator runs before player simulation; the supplied checker runs after plays and before the learning update.
- The player receives a blank grid, clues, lengths, coordinates, legitimate crossing letters, and only the news access allowed for its persona. Final submission JSON still contains answers because the supplied schema requires them.
- The player has no state between puzzles. The creator updates smoothed persona-topic success probabilities from attempted words only and keeps the player policy fixed.
- Learning is deliberately inspectable: `profile.json` stores the current preferences, and `improvement_log.json` records observed scores and each update.

The player is a language-model simulation, not a human study. Its knowledge can exceed what a headline or persona should imply, and model randomness can affect scores. The log therefore reports observed scores without claiming human validity.

## Validation

Run the supplied checker against generated puzzle files:

```powershell
python tools/check_puzzle.py artifacts/training/*.json
```
