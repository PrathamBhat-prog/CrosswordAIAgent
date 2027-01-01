"""Atomic, resumable artifact writes."""

from __future__ import annotations

import json
import os
from pathlib import Path


def atomic_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def load_json(path: Path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def checkpoint(path: Path, *, command: str, dates: list[str], stage: str,
               completed: list[str], retries: dict | None = None) -> dict:
    state = {"version": 1, "command": command, "dates": dates, "stage": stage,
             "completed_artifact_ids": completed, "retry_status": retries or {}}
    atomic_json(path, state)
    return state

