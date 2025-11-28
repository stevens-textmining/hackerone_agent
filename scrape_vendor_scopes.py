#!/usr/bin/env python3
import argparse
import json
import re
import requests
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import time
from typing import Dict, Tuple

# Playwright (sync) import
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

def normalize_team_name(s: str) -> str:
    """Convert 'Reported to' -> team handle."""
    if not s:
        return ""
    s = s.strip().lower()
    return re.sub(r'[^a-z0-9]', '', s)

def find_reported_to_with_ids(json_dir):
    """Return list of tuples (report_id, reported_to)."""
    results = []
    for p in Path(json_dir).iterdir():
        if p.is_file() and p.suffix == ".json":
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                rid = p.stem
                reported_to = (data.get("Reported to") or "").strip()
                if reported_to:
                    results.append((rid, reported_to))
            except Exception as e:
                print(f"[WARN] Failed to parse {p}: {e}")
    return results

def build_team_map_with_ids(reported_items, skip_list):
    """Return dict[team_handle] = list of (report_id, original_name)."""
    mapping = {}
    for rid, v in reported_items:
        if not v:
            continue
        if any(skip.lower() in v.lower() for skip in skip_list):
            continue
        team = normalize_team_name(v)
        if not team:
            continue
        mapping.setdefault(team, []).append((rid, v))
    return mapping

def download_csv_for_team(team, url, out_path, session, timeout=20):
    """Try downloading CSV, handle 429 with retry+sleep."""
    headers = {"User-Agent": "h1-scope-scraper/1.0", "Accept": "text/csv,*/*"}
    try:
        resp = session.get(url, headers=headers, timeout=timeout)
    except Exception as e:
        return f"error: {e}"

    if resp.status_code == 429:
        print(f"[{team}] 429 Too Many Requests → sleep 60s")
        time.sleep(60)
        try:
            resp = session.get(url, headers=headers, timeout=timeout)
        except Exception as e:
            return f"error_after_429: {e}"

    if resp.status_code == 200:
        out_path.write_bytes(resp.content)
        return "200 OK"
    elif resp.status_code == 404:
        return "404 Not Found"
    elif resp.status_code == 403:
        return "403 Forbidden"
    elif resp.status_code == 429:
        return "429 Too Many Requests (after retry)"
    else:
        return f"{resp.status_code} {resp.reason}"

def fetch_vendor_from_report_with_playwright(report_id: str, browser, timeout_ms: int = 30000) -> str | None:
    """
    Use Playwright to open the report page and extract vendor handle from sidebar link href.
    Returns vendor_handle (e.g., '1password') or None if not found.
    """
    page = None
    try:
        page = browser.new_page()
        url = f"https://hackerone.com/reports/{report_id}"
        # use domcontentloaded to be faster; if essential elements not present we'll wait explicitly
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        # Wait for an element that indicates report loaded. Try multiple options with generous timeout.
        try:
            page.wait_for_selector("div.spec-report-timeline, div.report-card, div.sc-aXZVg", timeout=60000)
        except PlaywrightTimeoutError:
            # Continue even if wait times out — try to extract what we can
            pass

        # Try a few selector fallbacks to find the vendor link inside sidebar
        selectors = [
            "div.sc-aXZVg a.ahref.daisy-link",  # your example
            "div.spec-profile-name-with-tooltip a",
            "div.spec-report-meta-sidebar a.ahref",
            "div.metadata-item-value a",
            "a.ahref.daisy-link"
        ]
        href = None
        for sel in selectors:
            try:
                el = page.query_selector(sel)
                if el:
                    href = el.get_attribute("href")
                    if href:
                        break
            except Exception:
                continue

        # fallback: try to get inner HTML of sidebar and regex
        if not href:
            try:
                sidebar = page.query_selector("div.spec-report-meta-sidebar") or page.query_selector("div.sc-aXZVg")
                if sidebar:
                    html = sidebar.inner_html()
                    m = re.search(r'href=["\']\/([^"\/\']+)["\']', html)
                    if m:
                        href = "/" + m.group(1)
            except Exception:
                pass

        if not href:
            # final fallback: whole page regex
            body = page.content()
            m = re.search(r'href=["\']\/([^"\/\']+)["\']', body)
            if m:
                href = "/" + m.group(1)

        if href:
            vendor_handle = href.strip("/").split("/")[0]
            return vendor_handle
        else:
            return None
    except Exception as e:
        print(f"[playwright][{report_id}] error: {e}")
        return None
    finally:
        if page:
            try:
                page.close()
            except Exception:
                pass

def resolve_404_with_playwright(
    failed_404: Dict[str, Tuple[str, str]],
    out_dir: Path,
    session: requests.Session,
    map_path: Path,
    pause_between: float = 1.0,
):
    """
    使用 Playwright 解析 404 项。
    避免重复跑已存在于 report_map.csv 或已下载 CSV 的 vendor。
    """

    if not failed_404:
        print("[playwright] no 404 entries, skip.")
        return {}, {}

    # ==== 载入已存在记录 ====
    existing_vendors = set()
    if map_path.exists():
        with open(map_path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                existing_vendors.add(row["Team_handle"])

    print(f"\n[playwright] Starting resolution for {len(failed_404)} 404 vendors...")
    print(f"[playwright] {len(existing_vendors)} existing vendors loaded from {map_path.name}")

    resolved = {}
    still_failed = {}
    with open(map_path, "a", newline="", encoding="utf-8") as f_map:
        writer = csv.writer(f_map)

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, args=["--no-sandbox"])
            try:
                for orig_team, (reported_to_original, report_id) in failed_404.items():
                    # === 跳过已存在 ===
                    if orig_team in existing_vendors:
                        print(f"[playwright] ⏩ skip {reported_to_original} ({orig_team}) — already in CSV")
                        continue
                    csv_path = out_dir / f"{orig_team}.csv"
                    if csv_path.exists():
                        print(f"[playwright] ⏩ skip {reported_to_original} ({orig_team}) — CSV already exists")
                        continue

                    # === 爬取 ===
                    print(f"[playwright] {reported_to_original} (report {report_id}) -> fetching vendor handle ...")
                    vendor = fetch_vendor_from_report_with_playwright(report_id, browser)
                    time.sleep(pause_between)

                    if vendor:
                        retry_url = f"https://hackerone.com/teams/{vendor}/assets/download_csv.csv"
                        out_file = out_dir / f"{vendor}.csv"
                        retry_status = download_csv_for_team(vendor, retry_url, out_file, session)
                        print(f"[playwright] ✅ {reported_to_original} -> {vendor}: {retry_status}")

                        # 实时写入
                        writer.writerow((reported_to_original, vendor, retry_url, f"retry: {retry_status}"))
                        f_map.flush()

                        if retry_status.startswith("200"):
                            resolved[vendor] = (reported_to_original, retry_status)
                            existing_vendors.add(vendor)
                        else:
                            still_failed[orig_team] = f"{reported_to_original}, {report_id}"
                    else:
                        print(f"[playwright] ❌ {reported_to_original} (report {report_id}) -> vendor not found")
                        still_failed[orig_team] = f"{reported_to_original}, {report_id}"
            finally:
                browser.close()

    return resolved, still_failed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--json-dir", default="json")
    parser.add_argument("--out-dir", default="assets_csv")
    parser.add_argument("--skip", default="HackerOne,U.S. Dept Of Defense")
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()

    skip_list = [s.strip() for s in args.skip.split(",")]
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    failed_txt = out_dir / "failed.txt"
    failed_txt.unlink(missing_ok=True)

    items = find_reported_to_with_ids(args.json_dir)
    team_map = build_team_map_with_ids(items, skip_list)
    print(f"Found {len(team_map)} unique vendor teams.")

    session = requests.Session()
    results = []
    failed_lines = {}   # team_handle -> "orig_name" or "orig_name, report_id"
    failed_404 = {}     # team_handle -> (orig_name, report_id)  (for Playwright resolution)

    # Phase 1: concurrent downloads using requests
    with ThreadPoolExecutor(max_workers=args.threads) as ex:
        futures = {}
        for team, entries in team_map.items():
            out_file = out_dir / f"{team}.csv"
            if out_file.exists():
                print(f"[{team}] ✅ already exists, skip")
                results.append((entries[0][1], team, "", "already exists"))
                continue

            url = f"https://hackerone.com/teams/{team}/assets/download_csv.csv"
            futures[ex.submit(download_csv_for_team, team, url, out_file, session)] = (team, entries, url)

        for fut in as_completed(futures):
            team, entries, url = futures[fut]
            try:
                status = fut.result()
            except Exception as e:
                status = f"exception: {e}"

            orig_name = entries[0][1]
            rid = entries[0][0]
            print(f"[{team}] {status}")
            results.append((orig_name, team, url, status))

            if status.startswith("404"):
                # queue for Playwright resolution
                failed_404[team] = (orig_name, rid)
            elif not status.startswith("200") and "exists" not in status:
                failed_lines[team] = orig_name

    # Phase 2: resolve 404s using Playwright (sequential)
    resolved, still_failed = resolve_404_with_playwright(
        failed_404, out_dir, session, out_dir / "report_map.csv", pause_between=1.0
    )

    # incorporate resolved into results and remove from failed if any
    for vendor_handle, (orig_name, retry_status) in resolved.items():
        results.append((orig_name, vendor_handle, f"https://hackerone.com/teams/{vendor_handle}/assets/download_csv.csv", f"retry: {retry_status}"))
    for k, v in still_failed.items():
        failed_lines[k] = v

    # write report_map.csv
    with open(out_dir / "report_map.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Reported_to_original", "Team_handle", "URL", "Status"])
        writer.writerows(results)

    # write failed.txt
    if failed_lines:
        with open(failed_txt, "w", encoding="utf-8") as f:
            for line in sorted(failed_lines.values()):
                f.write(line + "\n")
        print(f"\n❌ {len(failed_lines)} vendors failed, saved to {failed_txt}")
    else:
        print("\n✅ All vendor CSVs downloaded successfully.")

if __name__ == "__main__":
    main()
