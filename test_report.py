from pathlib import Path
from playwright.sync_api import sync_playwright
from bs4 import BeautifulSoup, NavigableString
import re


BLOCK_TAGS = {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6"}

def html_to_md(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")

    # ---------- 1. 删掉 data-testid ----------
    for tag in soup.find_all(attrs={"data-testid": True}):
        if tag.name == "div":
            # <div data-testid=...>  整块丢弃
            tag.decompose()
        else:
            # 其它标签 (span、a …) 去掉外壳但保留内文本
            tag.unwrap()

    # ---------- 2. 处理外链  ----------
    for a in soup.find_all("a", class_=re.compile(r"\bdaisy-link\b")):
        href = a.get("href", "")
        text = a.get_text(" ", strip=False)
        if href.startswith(("http://", "https://")):
            a.replace_with(f"[{text}]({href})")
        else:
            a.replace_with(NavigableString(text))

    # ---------- 3. 处理图片 ----------
    for img in soup.find_all("img", class_=re.compile(r"\binteractive_markdown__inline-media\b")):
        src, alt = img.get("src", ""), img.get("alt", "")
        img.replace_with(f"![{alt}]({src})" if alt else f"![]({src})")


    # ---------- 5. 组装文本，段落留空行 ----------
    parts = []
    for child in soup.contents:
        if isinstance(child, NavigableString):
            txt = str(child).strip()
            if txt:
                parts.append(txt)
        elif child.name in BLOCK_TAGS:
            txt = child.get_text(" ", strip=True)
            if txt:
                parts.append(txt)
        else:
            txt = child.get_text(" ", strip=True)
            if txt:
                parts.append(txt)

    markdown = "\n\n".join(parts)            # 段落之间双换行
    # markdown = re.sub(r"[ \t]{2,}", " ", markdown)         # 压连续空格
    markdown = re.sub(r" *\n *", "\n", markdown)           # 换行前后去空格
    markdown = re.sub(r"\s+([.,!?;:])", r"\1", markdown)   # 标点前多余空格
    return markdown.strip()

def fetch_hackerone_report(url: str):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = browser.new_page()
        page.goto(url, wait_until="networkidle")
        page.wait_for_selector("div.report-card", timeout=30_000)

        # 右侧元数据
        sidebar = page.query_selector("div.sc-aXZVg.gA-DtUp.spec-report-meta-sidebar")
        right_text = sidebar.inner_text().strip() if sidebar else "RIGHT_CONTENT_NOT_FOUND"

        # Summary（保留链接）
        summary_selectors = [
            "div.spec-team-summary.team-summary.report-summary",
            "div.spec-researcher-summary.researcher-summary.report-summary",
        ]
        summaries = []
        for sel in summary_selectors:
            div = page.query_selector(sel)
            if not div:
                continue
            raw_html = div.inner_html().strip()
            raw_text = html_to_md(raw_html)

            m = re.match(r"(?i)(summary by[^:\n]*):?\s*(.*)", raw_text, flags=re.DOTALL)
            if m:
                title, body = m.group(1).strip().title(), m.group(2).strip()
            else:
                title, body = "Summary", raw_text
            summaries.append((title, body))

        # Timeline（保留链接）
        timeline_items = []
        wrapper = page.query_selector("div.spec-report-timeline.timeline")
        if wrapper:
            for item in wrapper.query_selector_all("div.timeline-item"):
                timeline_items.append(html_to_md(item.inner_html()))

        browser.close()
        return summaries, timeline_items, right_text


def save_markdown(report_id: str, summaries, timeline_items, right_text):
    md_parts = [
        f"# HackerOne Report {report_id}",
        "",
        "## 🧾 Metadata Sidebar (Right Panel)",
        right_text or "NOT_FOUND",
        "",
        "---",
        "",
        "## 📝 Main Content (Left Panel)",
        "### Summary",
    ]

    if summaries:
        for title, body in summaries:
            md_parts += [f"#### {title}", body, ""]
    else:
        md_parts.append("NO_SUMMARY_FOUND\n")

    md_parts.append("### Timeline")
    md_parts.append("\n---\n".join(timeline_items) if timeline_items else "NO_TIMELINE_FOUND")

    Path(f"report_{report_id}.md").write_text("\n".join(md_parts), encoding="utf-8")
    print(f"✅ Saved to report_{report_id}.md")


if __name__ == "__main__":
    url = "https://hackerone.com/reports/2293343"
    rid = url.rstrip("/").split("/")[-1]
    sums, tl, meta = fetch_hackerone_report(url)
    save_markdown(rid, sums, tl, meta)
