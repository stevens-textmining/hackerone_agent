from hackerone_json import (
    create_browser_with_retry,
    fetch_hackerone_report,
    save_markdown,
    save_json,
    setup_logging,
    parse_metadata,
    parse_summaries,
    save_progress,
    validate_content
)

from pathlib import Path
from playwright.sync_api import sync_playwright
from multiprocess import Pool, Lock
import csv
import re
import json
import time

logger = setup_logging()
csv_path = Path("hackerone.csv")
extracted_dir = Path("extracted")
json_dir = Path("json")

lock = Lock()


def process_single_report(row):
    report_id = None
    title = row["title"]
    url_path = row["url"]

    if url_path.startswith("reports/"):
        full_url = f"https://hackerone.com/{url_path}"
    else:
        full_url = url_path

    report_id = full_url.rstrip("/").split("/")[-1]
    md_path = extracted_dir / f"report_{report_id}.md"
    json_path = json_dir / f"{report_id}.json"

    # 跳过已完成
    if md_path.exists() and json_path.exists():
        return

    try:
        with sync_playwright() as p:
            browser = create_browser_with_retry(p)
            context = browser.new_context()
            page = context.new_page()

            summaries, timeline_items, right_text = fetch_hackerone_report(page, full_url)

            if not validate_content(summaries, timeline_items, right_text):
                with lock:
                    save_progress(report_id, "skipped_invalid", "No valid summary or timeline")
                return

            md_content = save_markdown(report_id, summaries, timeline_items, right_text)
            save_json(report_id, row, md_content, summaries, timeline_items, right_text)
            with lock:
                save_progress(report_id, "completed")
            return f"✅ Completed {report_id}"

    except Exception as e:
        with lock:
            save_progress(report_id, "failed", str(e))
        return f"❌ Failed {report_id}: {e}"


def run_multiprocess(worker_count=4, start_index=0):
    extracted_dir.mkdir(exist_ok=True)
    json_dir.mkdir(exist_ok=True)

    if not csv_path.exists():
        logger.error("❌ hackerone.csv not found.")
        return

    with open(csv_path, newline='', encoding="utf-8") as f:
        reader = list(csv.DictReader(f))

    rows = reader[start_index:]
    logger.info(f"🚀 Starting multiprocessing with {worker_count} workers on {len(rows)} reports...")

    with Pool(worker_count) as pool:
        for i, result in enumerate(pool.imap_unordered(process_single_report, rows), 1):
            if result:
                print(f"[{i}/{len(rows)}] {result}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Run parallel HackerOne report extraction.")
    parser.add_argument("--workers", type=int, default=4, help="Number of parallel workers.")
    parser.add_argument("--start", type=int, default=0, help="Start index in CSV.")
    args = parser.parse_args()

    run_multiprocess(worker_count=args.workers, start_index=args.start)
    # python multiprocess_hackerone_json.py --workers 2 --start 0
    # --workers 8：使用 8 个进程
    # --start 0：从第 0 行开始

