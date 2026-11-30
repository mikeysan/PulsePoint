"""
Gazetteer loading utilities for PulsePoint.
Loads country names and matching terms from JSON.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_GAZETTEER_FILE = BASE_DIR / "data" / "gazetteer.json"

REQUIRED_FIELDS = ("iso_numeric", "atlas_name", "display_name", "terms")


def load_gazetteer(gazetteer_file: Path | None = None) -> list[dict[str, Any]]:
    """
    Load country entries from a JSON file.

    Args:
        gazetteer_file: Optional custom path to gazetteer.json

    Returns:
        List of country dictionaries, each with iso_numeric, atlas_name,
        display_name and terms

    Raises:
        FileNotFoundError: If the gazetteer file does not exist
        ValueError: If the JSON is invalid, is not a list, or an entry is
            missing a required field
    """
    gazetteer_path = gazetteer_file or DEFAULT_GAZETTEER_FILE

    if not gazetteer_path.exists():
        raise FileNotFoundError(f"Gazetteer file not found: {gazetteer_path}")

    try:
        with gazetteer_path.open("r", encoding="utf-8") as f:
            entries = json.load(f)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in gazetteer file: {gazetteer_path}") from exc

    if not isinstance(entries, list):
        raise ValueError("Gazetteer JSON must contain a list of country objects")

    for index, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict):
            raise ValueError(f"Gazetteer entry #{index} is not an object")

        missing = [field for field in REQUIRED_FIELDS if not entry.get(field)]
        if missing:
            raise ValueError(
                f"Gazetteer entry #{index} is missing: {', '.join(missing)}"
            )

    return entries
