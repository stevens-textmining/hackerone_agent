#!/usr/bin/env python3
"""Analyze consistency between status priority and reputation values."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Dict

import pandas as pd

STATUS_PRIORITY: Dict[str, int] = {
    "resolved": 4,
    "informative": 3,
    "not applicable": 2,
    "spam": 1,
}


def normalize_status(value: object) -> str:
    if not isinstance(value, str):
        return ""
    text = value.strip().lower()
    aliases = {
        "not applocable": "not applicable",
        "not applicable?": "not applicable",
    }
    return aliases.get(text, text)


def priority(value: str) -> int:
    return STATUS_PRIORITY.get(value, 0)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("status_reputation_analysis.xlsx"),
        help="Path to the Excel produced by analyze_status_reputation.py",
    )
    parser.add_argument(
        "--export-inconsistent",
        type=Path,
        default=None,
        help="Optional path to export rows where priority expectation fails (CSV)",
    )
    args = parser.parse_args()

    if not args.input.exists():
        raise FileNotFoundError(f"Input file not found: {args.input}")

    df = pd.read_excel(args.input)

    for col in ("report_reputation", "neighbor_reputation"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype(int)

    consistent = 0
    inconsistent = 0
    tie_or_unknown = 0
    rows = []

    for _, row in df.iterrows():
        report_status = normalize_status(row.get("report_status"))
        neighbor_status = normalize_status(row.get("neighbor_status"))
        report_rep = int(row.get("report_reputation", 0))
        neighbor_rep = int(row.get("neighbor_reputation", 0))

        pr = priority(report_status)
        pn = priority(neighbor_status)

        if pr == pn or pr == 0 or pn == 0:
            tie_or_unknown += 1
            continue

        if pr > pn:
            higher_rep = report_rep
            lower_rep = neighbor_rep
            higher_role = "report"
        else:
            higher_rep = neighbor_rep
            lower_rep = report_rep
            higher_role = "neighbor"

        if higher_rep > lower_rep:
            consistent += 1
        else:
            inconsistent += 1
            rows.append(
                {
                    "report_id": row.get("report_id"),
                    "neighbor_id": row.get("neighbor_id"),
                    "report_status": report_status,
                    "neighbor_status": neighbor_status,
                    "report_reputation": report_rep,
                    "neighbor_reputation": neighbor_rep,
                    "similarity": row.get("similarity"),
                    "higher_priority_role": higher_role,
                }
            )

    total_comparable = consistent + inconsistent
    ratio = consistent / total_comparable if total_comparable else 0.0

    print(f"总记录数: {len(df)}")
    print(f"状态优先级相同或无效的记录: {tie_or_unknown}")
    print(f"可比较记录数: {total_comparable}")
    print(f"符合优先级 (声誉递增): {consistent}")
    print(f"不符合优先级: {inconsistent}")
    print(f"符合比例: {ratio:.4f}")

    if args.export_inconsistent and rows:
        out_df = pd.DataFrame(rows)
        out_df.to_csv(args.export_inconsistent, index=False)
        print(f"不符合记录已导出至 {args.export_inconsistent} (共 {len(rows)} 条)")


if __name__ == "__main__":
    main()
