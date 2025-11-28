#!/usr/bin/env python3
import json, re, sys
from pathlib import Path

# ROOT = Path("/home/jzheng36/code/hackerone/json")
ROOT = Path("/home/jzheng36/code/hackerone/organized_reports/Information_Disclosure")

STATUS_RE = re.compile(
    r"changed\s+the\s+status\s+to\s+(.+?)(?=\s*[.\u3002!]|$)",
    re.IGNORECASE
)

def clean_status(s: str) -> str:
    s = s.strip()
    # 去掉类似 "(#4701)" / "(duplicate of #4701)" 及其它尾注
    s = re.sub(r"\s*\(.*?#\d+.*?\)\s*$", "", s)
    # 去掉像 "Duplicate :" 或多余的尾部标点
    s = re.sub(r"[:\)\]\.]+$", "", s)
    # 合并多空格
    s = re.sub(r"\s+", " ", s)
    return s.strip()

def extract_last_status(timeline):
    """
    Return the last status mentioned in timeline entries, or None if not found.
    Accepts a list of strings.
    """
    last = None
    for entry in timeline or []:
        if not isinstance(entry, str):
            continue
        # 捕获该 entry 中所有 "changed the status to ..."，取最后一个
        matches = STATUS_RE.findall(entry)
        if matches:
            candidate = matches[-1]
            candidate = clean_status(candidate)
            if candidate:
                last = candidate
    return last

def process_file(p: Path, dry_run=False):
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"[skip] {p.name}: failed to parse JSON: {e}")
        return

    tl = data.get("timeline")
    if not isinstance(tl, list):
        print(f"[skip] {p.name}: no timeline list")
        return

    status = extract_last_status(tl)
    if not status:
        print(f"[noop] {p.name}: no status change found")
        return

    # If already set and identical, do nothing
    if isinstance(data.get("status"), str) and data["status"] == status:
        # print(f"[ok]   {p.name}: status already '{status}'")
        return

    data["status"] = status
    if dry_run:
        print(f"[dry]  {p.name}: would set status -> '{status}'")
        return

    # Backup and write
    backup = p.with_suffix(p.suffix + ".bak")
    try:
        if not backup.exists():
            backup.write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[set]  {p.name}: status -> '{status}'")
    except Exception as e:
        print(f"[err]  {p.name}: failed to write: {e}")

def main():
    dry = "--dry-run" in sys.argv
    if not ROOT.is_dir():
        print(f"Folder not found: {ROOT}")
        sys.exit(1)

    files = sorted(ROOT.glob("*.json"))
    # use test files
    # files = [f for f in files if f.name in {"186317.json", "293593.json", "348168.json", "350432.json"}]
    if not files:
        print("No *.json files found.")
        return

    for f in files:
        process_file(f, dry_run=dry)

if __name__ == "__main__":
    main()
