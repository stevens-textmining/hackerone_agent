#!/usr/bin/env python3
"""Visualize relationship between report status priority and reputation."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Dict

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

STATUS_ORDER = ["resolved", "informative", "not applicable", "spam"]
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


def build_consistency_frame(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for _, row in df.iterrows():
        report_status = normalize_status(row.get("report_status"))
        neighbor_status = normalize_status(row.get("neighbor_status"))
        report_rep = int(row.get("report_reputation", 0))
        neighbor_rep = int(row.get("neighbor_reputation", 0))

        pr = priority(report_status)
        pn = priority(neighbor_status)

        if pr == pn or pr == 0 or pn == 0:
            consistency = "tie/unknown"
        else:
            if pr > pn:
                higher_rep = report_rep
                lower_rep = neighbor_rep
            else:
                higher_rep = neighbor_rep
                lower_rep = report_rep
            consistency = "consistent" if higher_rep > lower_rep else "inconsistent"

        rows.append(
            {
                "report_status": report_status,
                "neighbor_status": neighbor_status,
                "consistency": consistency,
                "report_reputation": report_rep,
                "neighbor_reputation": neighbor_rep,
            }
        )
    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("status_reputation_analysis.xlsx"),
        help="Input Excel produced by analyze_status_reputation.py",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("plots"),
        help="Directory to store generated figures",
    )
    args = parser.parse_args()

    if not args.input.exists():
        raise FileNotFoundError(f"Input file not found: {args.input}")

    args.output_dir.mkdir(parents=True, exist_ok=True)

    df = pd.read_excel(args.input)
    for col in ("report_reputation", "neighbor_reputation"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype(int)

    plot_df = build_consistency_frame(df)

    counts = plot_df[plot_df["consistency"].isin(["consistent", "inconsistent"])]
    summary = counts["consistency"].value_counts().reindex(["consistent", "inconsistent"], fill_value=0)

    plt.rcParams.update({"font.family": "Times New Roman"})
    # Build three-category summary
    records = []
    for _, row in df.iterrows():
        report_status = normalize_status(row.get('report_status'))
        neighbor_status = normalize_status(row.get('neighbor_status'))
        report_rep = int(row.get('report_reputation', 0))
        neighbor_rep = int(row.get('neighbor_reputation', 0))
        pr = priority(report_status)
        pn = priority(neighbor_status)
        if pr == pn or pr == 0 or pn == 0:
            continue
        if pr > pn:
            higher_rep, lower_rep = report_rep, neighbor_rep
        else:
            higher_rep, lower_rep = neighbor_rep, report_rep
        if higher_rep > lower_rep:
            category = 'Aligned'
        elif higher_rep == lower_rep:
            category = 'Equal'
        else:
            category = 'Reversed'
        records.append(category)

    summary = pd.Series(records).value_counts().reindex([
        'Aligned',
        'Reversed',
        'Equal'
    ], fill_value=0)

    total = summary.sum() if summary.sum() else 1
    percentages = (summary / total) * 100

    fig, ax = plt.subplots(figsize=(8, 6))
    spacing = 0.4  # 数字越小，柱子越靠近；1.0 为默认间隔
    positions = [i * spacing for i in range(len(percentages.index))]
    width = 0.23
    bars = []
    for idx, (label, value) in enumerate(percentages.items()):
        x_pos = positions[idx]
        if label == 'Aligned':
            bar = ax.bar(x_pos, value, width=width, color='black', edgecolor='black', linewidth=1.2)
        elif label == 'Reversed':
            bar = ax.bar(x_pos, value, width=width, color='white', edgecolor='black', linewidth=1.2, hatch='///')
        else:  # Equal
            bar = ax.bar(x_pos, value, width=width, color='white', edgecolor='black', linewidth=1.2)
        bars.append(bar)

    ax.set_ylabel('Percentage (%)', fontsize=16)
    ax.set_xlabel('')
    # ax.set_title('Reporter Reputation vs Review Outcome Consistency', fontsize=28, pad=40)
    ax.set_ylim(0, 100)
    ax.set_yticks([0, 20, 40, 60, 80, 100])
    ax.set_xticks(positions)
    ax.set_xticklabels([label.capitalize() for label in percentages.index], rotation=0, ha='center', fontsize=16)
    ax.get_xaxis().set_visible(False)
    ax.tick_params(axis='y', labelsize=16)
    ax.tick_params(axis='x', direction='out', length=4, width=1, colors='black')
    for spine in ax.spines.values():
        spine.set_color('black')
        spine.set_linewidth(1)
    legend_handles = [
        plt.Rectangle((0, 0), 1, 1, facecolor='black', edgecolor='black', linewidth=1.2, label='Aligned'),
        plt.Rectangle((0, 0), 1, 1, facecolor='white', edgecolor='black', linewidth=1.2, hatch='///', label='Reversed'),
        plt.Rectangle((0, 0), 1, 1, facecolor='white', edgecolor='black', linewidth=1.2, label='Equal'),
    ]
    ax.legend(handles=legend_handles, frameon=False, fontsize=20, loc='upper right')
    for group in bars:
        for rect in group:
            height = rect.get_height()
            ax.text(rect.get_x() + rect.get_width() / 2, height + 2, f"{height:.1f}%", ha='center', va='bottom', fontsize=15, color='black')
    fig.tight_layout(rect=[0, 0, 1, 0.92])
    consistency_path = args.output_dir / "status_reputation_consistency.png"
    plt.savefig(consistency_path, dpi=300)
    plt.close()

    # Heatmap of average reputation difference (higher priority minus lower priority)
    heat_data = []
    for r_status in STATUS_ORDER:
        row_vals = []
        for n_status in STATUS_ORDER:
            subset = plot_df[(plot_df["report_status"] == r_status) & (plot_df["neighbor_status"] == n_status)]
            if subset.empty:
                row_vals.append(float("nan"))
                continue
            diff = subset["report_reputation"] - subset["neighbor_reputation"]
            row_vals.append(diff.mean())
        heat_data.append(row_vals)

    heat_df = pd.DataFrame(heat_data, index=STATUS_ORDER, columns=STATUS_ORDER)

    plt.figure(figsize=(10, 9))
    sns.heatmap(heat_df, annot=True, fmt=".1f", cmap="RdBu", center=0)
    plt.title("Average Reputation Difference (Report - Neighbor)")
    plt.ylabel("Report Status")
    plt.xlabel("Neighbor Status")
    fig.tight_layout(rect=[0, 0, 1, 0.92])
    heatmap_path = args.output_dir / "status_reputation_heatmap.png"
    plt.savefig(heatmap_path, dpi=200)
    plt.close()

    print(f"Saved consistency bar chart to {consistency_path}")
    print(f"Saved status pair heatmap to {heatmap_path}")


if __name__ == "__main__":
    main()
