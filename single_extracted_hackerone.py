from pathlib import Path
from playwright.sync_api import sync_playwright
import re


def fetch_hackerone_report(url: str):
    """
    抓取 HackerOne 报告，将左侧主体拆分为 summary(列表) 和 timeline(列表)，以及右侧元数据栏。
    返回 (summaries, timeline_items, right_text) 三元组
    """
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",  # 避免 /dev/shm 容量不足
                "--disable-gpu",            # 禁用 GPU 加速
                "--disable-software-rasterizer",
                "--disable-features=site-per-process",
                "--disable-extensions",
                # "--single-process",         # 降低崩溃风险
            ]
            
        )
        # page = browser.new_page()
        context = browser.new_context()
        page = context.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=300000)

        page.wait_for_selector('div.report-card', timeout=600000)

        # ========= 抽取右侧元数据 =========
        sidebar = page.query_selector(
            "div.sc-aXZVg.gA-DtUp.spec-report-meta-sidebar"
        )
        right_text = sidebar.inner_text().strip() if sidebar else "RIGHT_CONTENT_NOT_FOUND"

        # ========= 抽取左侧 Summary =========
        summary_selectors = [
            "div.spec-team-summary.team-summary.report-summary",
            "div.spec-researcher-summary.researcher-summary.report-summary",
        ]
        summaries = []
        for sel in summary_selectors:
            div = page.query_selector(sel)
            if div:
                raw = div.inner_text().strip()
                # 提取 "Summary by XXX" 之类的标题
                m = re.match(r"(?i)(summary by[^:\n]*):?\s*(.*)", raw, flags=re.DOTALL)
                if m:
                    title = m.group(1).strip().title()  # 例如 "Summary By GitLab"
                    body = m.group(2).strip()
                    summaries.append((title, body))
                else:
                    # fallback：整块内容
                    summaries.append(("Summary", raw))

        # ======== Timeline（限定容器） ========
        timeline_items = []
        timeline_wrapper = page.query_selector("div.spec-report-timeline.timeline")
        if timeline_wrapper:
            for item in timeline_wrapper.query_selector_all("div.timeline-item"):
                timeline_items.append(item.inner_text().strip())
        else:
            timeline_items = []  # 保持空列表，后续写入 NO_TIMELINE_FOUND

        browser.close()
        return summaries, timeline_items, right_text


def save_markdown(report_id: str, summaries, timeline_items, right_text):
    """
    生成并写入 markdown 文件
    """
    md_parts = [
        f"# HackerOne Report {report_id}",
        "",
        "## 🧾 Metadata Sidebar (Right Panel)",
        right_text or "NOT_FOUND",
        "",
        "---",
        "",
        "## 📝 Main Content (Left Panel)",
    ]

    # ---- Summary ----
    if summaries:
        md_parts.append("### Summary")
        for title, body in summaries:
            md_parts.append(f"#### {title}")
            md_parts.append(body)
            md_parts.append("")  # 空行分隔
    else:
        md_parts.append("### Summary")
        md_parts.append("NO_SUMMARY_FOUND")
        md_parts.append("")

    # ---- Timeline ----
    md_parts.append("### Timeline")
    if timeline_items:
        md_parts.append("\n---\n".join(timeline_items))
    else:
        md_parts.append("NO_TIMELINE_FOUND")

    md_text = "\n".join(md_parts)
    # out_path = Path(f"report_{report_id}.md")
    out_path = Path("extracted") / f"report_{report_id}.md"

    out_path.write_text(md_text, encoding="utf-8")
    print(f"✅ Saved to {out_path.absolute()}")


if __name__ == "__main__":
    
    report_ids = ['1034257', '1065500', '1073565',
                '1075827', '1113559', '1167608', '1235008', '1286332','1435392', '146278', '1467044']

    for report_id in report_ids:
        url = f"https://hackerone.com/reports/{report_id}"
        try:
            summaries, timeline_items, right_text = fetch_hackerone_report(url)
            save_markdown(report_id, summaries, timeline_items, right_text)
            print(f"[✓] Saved report {report_id}")
        except Exception as e:
            print(f"[✗] Failed to process {report_id}: {e}")
        
    # url = "https://hackerone.com/reports/2315026"
    # report_id = url.rstrip("/").split("/")[-1]
    # summaries, timeline_items, right_text = fetch_hackerone_report(url)
    # save_markdown(report_id, summaries, timeline_items, right_text)
    
    #----------------------------------------------------------------------------------
    # import csv

    # extracted_dir = Path("extracted")
    # extracted_dir.mkdir(exist_ok=True)

    # # 读取CSV
    # with open("hackerone.csv", newline="", encoding="utf-8") as f:
    #     reader = csv.DictReader(f)
    #     for row in reader:
    #         title = row.get("title")
    #         url_path = row.get("url")

    #         if not url_path or "reports/" not in url_path:
    #             continue

    #         full_url = f"https://hackerone.com/{url_path}" if url_path.startswith("reports/") else url_path
    #         report_id = full_url.rstrip("/").split("/")[-1]
    #         md_path = extracted_dir / f"report_{report_id}.md"

    #         if md_path.exists():
    #             # print(f"⏭️  Skipping {report_id} (already exists)")
    #             continue

    #         print(f"🔍 Processing {report_id}: {title}")
    #         try:
    #             summaries, timeline_items, right_text = fetch_hackerone_report(full_url)
    #             save_markdown(report_id, summaries, timeline_items, right_text)
    #         except Exception as e:
    #             print(f"❌ Failed to process {report_id}: {e}")
