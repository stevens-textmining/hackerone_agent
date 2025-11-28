#!/usr/bin/env python3
"""Summarize classification metrics (TP/TN/FP/FN, accuracy, precision, recall, F1)."""

import csv
from collections import Counter
from pathlib import Path


def main() -> None:
    output_path = Path('coverage-false.csv')
    if not output_path.exists():
        print(f"未找到 {output_path}, 请先运行分类脚本生成该文件。")
        return

    counts = Counter()
    total_rows = 0
    invalid_rows = 0

    with output_path.open('r', encoding='utf-8', newline='') as handle:
        reader = csv.DictReader(handle)
        required = {'ground_truth', 'prediction'}
        if not required.issubset(reader.fieldnames or set()):
            missing = required.difference(reader.fieldnames or set())
            print(f"CSV 缺少必要列: {', '.join(sorted(missing))}")
            return

        for row in reader:
            total_rows += 1
            gt = (row.get('ground_truth') or '').strip()
            pred = (row.get('prediction') or '').strip()
            if gt not in {'0', '1'} or pred not in {'0', '1'}:
                invalid_rows += 1
                continue
            counts[(gt, pred)] += 1

    tp = counts[('1', '1')]
    tn = counts[('0', '0')]
    fp = counts[('0', '1')]
    fn = counts[('1', '0')]

    total_valid = tp + tn + fp + fn
    accuracy = (tp + tn) / total_valid if total_valid else 0.0
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    if precision + recall:
        f1 = 2 * precision * recall / (precision + recall)
    else:
        f1 = 0.0

    print(f"总记录数: {total_rows}")
    if invalid_rows:
        print(f"其中 {invalid_rows} 行因标签非法已忽略。")
    print(f"有效统计数: {total_valid}")
    print(f"TP: {tp}")
    print(f"TN: {tn}")
    print(f"FP: {fp}")
    print(f"FN: {fn}")
    print(f"Accuracy: {accuracy:.4f}")
    print(f"Precision: {precision:.4f}")
    print(f"Recall: {recall:.4f}")
    print(f"F1-score: {f1:.4f}")


if __name__ == '__main__':
    main()
