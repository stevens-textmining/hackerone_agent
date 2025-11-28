#!/usr/bin/env python3
import json
import csv
from pathlib import Path

def normalize_name(s: str) -> str:
    """统一格式（忽略大小写、空格、标点）"""
    import re
    return re.sub(r'[^a-z0-9]', '', s.lower().strip())

def find_reported_to_in_json(json_dir: Path):
    """返回 {reported_to_original -> [report_ids]}"""
    mapping = {}
    for p in json_dir.iterdir():
        if p.suffix == ".json" and p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                name = (data.get("Reported to") or "").strip()
                if name:
                    mapping.setdefault(name, []).append(p.stem)
            except Exception as e:
                print(f"[WARN] Failed to parse {p}: {e}")
    return mapping

def main():
    json_dir = Path("/home/jzheng36/code/hackerone/json")   # 你的json路径
    csv_path = Path("/home/jzheng36/code/hackerone/assets_csv/report_map.csv")

    json_map = find_reported_to_in_json(json_dir)
    print(f"🔍 JSON reports: {len(json_map)} unique 'Reported to' entries")

    csv_names = set()
    with open(csv_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            csv_names.add(row["Reported_to_original"].strip())

    print(f"📄 CSV entries: {len(csv_names)} vendors recorded")

    # 归一化对比（避免大小写、空格差异）
    csv_norm = {normalize_name(x): x for x in csv_names}

    missing = []
    for name in json_map.keys():
        if normalize_name(name) not in csv_norm:
            missing.append(name)

    print(f"\n❗ Missing vendors ({len(missing)}):")
    for name in sorted(missing):
        ids = ", ".join(json_map[name][:21])
        more = "..." if len(json_map[name]) > 5 else ""
        print(f"- {name} ({len(json_map[name])} reports: {ids}{more})")

if __name__ == "__main__":
    main()
