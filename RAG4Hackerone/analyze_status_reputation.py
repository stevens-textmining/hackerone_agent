#!/usr/bin/env python3
"""Augment status mismatch pairs with reputation information and export to Excel."""

import json
from pathlib import Path
from typing import Dict, Optional

import pandas as pd


def load_reputation(report_id: str, json_dir: Path, cache: Dict[str, Optional[int]]) -> Optional[int]:
    """Return the integer reputation for a report_id from cached JSON data."""
    if report_id in cache:
        return cache[report_id]

    json_path = json_dir / f"{report_id}.json"
    if not json_path.exists():
        cache[report_id] = 0
        return 0

    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        cache[report_id] = 0
        return 0

    stats = data.get("stats_all_time") or {}
    reputation = stats.get("Reputation")

    value: Optional[int]
    if isinstance(reputation, (int, float)):
        value = int(reputation)
    elif isinstance(reputation, str):
        try:
            value = int(reputation.strip())
        except ValueError:
            value = 0
    else:
        value = 0

    cache[report_id] = value
    return value


def augment_status_with_reputation(
    input_path: Path,
    json_dir: Path,
    output_path: Path,
) -> None:
    """Read the mismatch Excel, append reputation details, and write a new Excel file."""
    if not input_path.exists():
        raise FileNotFoundError(f"Input Excel not found: {input_path}")
    if not json_dir.exists():
        raise FileNotFoundError(f"JSON directory not found: {json_dir}")

    df = pd.read_excel(input_path)

    expected_columns = {
        "report_id",
        "report_status",
        "group",
        "neighbor_id",
        "neighbor_status",
        "rank",
        "similarity",
    }
    if not expected_columns.issubset(df.columns):
        missing = expected_columns.difference(df.columns)
        raise ValueError(f"Input Excel missing columns: {', '.join(sorted(missing))}")

    cache: Dict[str, Optional[int]] = {}
    rows = []

    for _, row in df.iterrows():
        report_id = str(row.get("report_id", "")).strip()
        neighbor_id = str(row.get("neighbor_id", "")).strip()
        if not report_id or not neighbor_id:
            continue

        report_reputation = load_reputation(report_id, json_dir, cache)
        neighbor_reputation = load_reputation(neighbor_id, json_dir, cache)

        rows.append(
            {
                "report_id": report_id,
                "report_status": row.get("report_status"),
                "report_reputation": report_reputation,
                "neighbor_id": neighbor_id,
                "neighbor_status": row.get("neighbor_status"),
                "neighbor_reputation": neighbor_reputation,
                "similarity": row.get("similarity"),
            }
        )

    result_df = pd.DataFrame(rows)
    if result_df.empty:
        raise RuntimeError("No valid rows were processed. Check the input data.")

    result_df.to_excel(output_path, index=False)
    print(f"Wrote augmented data to {output_path} (rows: {len(result_df)})")


if __name__ == "__main__":
    BASE_DIR = Path(__file__).resolve().parent
    INPUT_XLSX = BASE_DIR / "status_mismatch_pairs_drop_duplicate.xlsx"
    JSON_DIR = BASE_DIR / "json"
    OUTPUT_XLSX = BASE_DIR / "status_reputation_analysis.xlsx"

    augment_status_with_reputation(INPUT_XLSX, JSON_DIR, OUTPUT_XLSX)
