import json
import re
from pathlib import Path

ROOT = Path("/home/jzheng36/code/hackerone/json")
status_re = re.compile(r"changed\s+the\s+status\s+to\s+([A-Za-z0-9 /&\-\:_]+)", re.IGNORECASE)

files = sorted(ROOT.glob("*.json"))
print(f"Found {len(files)} files\n")

count_with_status = 0
no_status_files = []

for f in files:
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"[parse error] {f.name}: {e}")
        continue

    tl = data.get("timeline", [])
    found = any(
        isinstance(entry, str) and status_re.search(entry)
        for entry in tl
    )

    if found:
        count_with_status += 1
    else:
        no_status_files.append(f.name)

print(f"\nFiles with status mention: {count_with_status}/{len(files)}")
if no_status_files:
    print("\nExample without status:", no_status_files[:10])
