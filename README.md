# News Crossword Engine

A small, reproducible Python project for the dubdub crossword assignment. It extracts a profile-independent news candidate pool, uses deterministic constrained search to build a 9x9 crossword, simulates three fixed reader personas, and updates a persistent creator profile after every training round.

## Requirements

- Python 3.11+
- `GROQ_API_KEY` in the environment for generation and play
- Network access for the built-in RSS news collector; alternatively provide a JSON news bundle

No third-party Python packages are needed. The assignment checker is included in the starter files under `tools/check_puzzle.py`.

The optional local viewer uses FastAPI and Uvicorn. Install `requirements.txt`, then start it with `python -m uvicorn viewer:app --reload`; open `http://127.0.0.1:8000` to inspect puzzle JSON files in `artifacts/` and `tests/fixtures/`.

The public viewer is a static site. Render and GitHub Pages can publish the `docs/` directory; neither needs FastAPI to display precomputed artifacts. Render currently hosts the public frontend. The Python engine runs as a separate local experiment workflow.

The public viewer puts **How Agents Learn** first, then Interactive Gameplay and Agent Simulation. It does not seed a sample puzzle. After running five training rounds and the three-date frozen baseline comparison, run `python tools/build_site_manifest.py`. The builder validates all puzzle files, source URLs, the learned profile, the five-round update log and six held-out rows before publishing. If anything is incomplete, it writes a blocked manifest with the specific reasons and no performance claims.

## Start

```powershell
$env:GROQ_API_KEY = "..."
python -m crossword_engine run --rounds 5
```

For controlled runs, pass one news JSON file per date. Each file is a JSON array of objects with `title`, `url`, `published_date`, `topic`, and full article `text`. An optional `summary` may be retained as metadata; it does not replace article text for persona access.

```powershell
python -m crossword_engine run --rounds 5 --news-dir data/news
```

The runner writes puzzles and a machine-authored improvement log to `artifacts/training/`. Use `baseline` for final held-out evaluation. It uses exactly three predeclared dates, freezes the learned profile, compares against a frozen default profile, and rejects training-date overlap:

```powershell
python -m crossword_engine baseline --dates 2026-12-27 2026-12-28 2026-12-29 `
  --news-dir data/final-news --learned-profile artifacts/training/profile.json
```

For learned-versus-frozen comparisons, pass the same `--candidate-dir` to both runs. Candidate extraction is profile-independent and cached by news date so both creators see identical candidate pools.

Each input date must have enough same-day news to support eight distinct answers. Keep the input files and generated artifacts with the submission so the run can be reproduced.

## Design

- Candidate extraction runs from the normalized news bundle alone. The same candidate pool can be shared by learned and frozen creators for a fair comparison.
- Grid geometry is deterministic backtracking over a bounded 30-50+ candidate pool; the LLM writes clues only after the eight-word layout is fixed.
- A deterministic structural validator runs before player simulation; the supplied checker runs after plays and before the learning update.
- The player receives an allowlisted view: blank cells, clues, lengths, coordinates, legitimate letters from accepted crossing answers, and only the news access allowed for its persona. Final submission JSON still contains answers because the supplied schema requires them.
- The player has no state between puzzles. The creator updates smoothed persona-topic success probabilities from attempted words only and keeps the player policy fixed.
- Learning is deliberately inspectable: `profile.json` stores versioned hyperparameters and current preferences, `run_state.json` enables atomic resume, and `improvement_log.json` records observed scores, target-interval loss, unattempted words, and each update.
- The creator starts each persona-topic success estimate at 0.55 and applies bounded exponential smoothing (alpha 0.25, bounds 0.10–0.90) to attempted words only. The player policy stays fixed. Learned estimates influence subsequent candidate ranking and shared clue-mode selection; the creator does not update the player's private memory.

The player is a language-model simulation, not a human study. Its knowledge can exceed what a headline or persona should imply, and model randomness can affect scores. The log therefore reports observed scores without claiming human validity.

## Validation

Run the supplied checker against generated puzzle files:

```powershell
python tools/check_puzzle.py artifacts/training/*.json
```


