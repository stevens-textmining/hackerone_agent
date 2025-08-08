import pandas as pd
from playwright.sync_api import sync_playwright, TimeoutError
import time
import os

def fetch_report_content(report_id, page, save_debug=True):
    url = f"https://hackerone.com/reports/{report_id}"
    print(f"⏳ 抓取报告 {report_id}...")
    try:
        page.goto(url, wait_until='networkidle', timeout=30000)
        time.sleep(5)  # 给 React 页面渲染时间
        page.wait_for_selector("div.markdown-body", timeout=30000)
        content = page.locator("div.markdown-body").inner_text()
        return content
    except TimeoutError:
        print(f"⚠️ 超时或无法定位 markdown-body：{report_id}")
        if save_debug:
            os.makedirs("debug_pages", exist_ok=True)
            with open(f"debug_pages/{report_id}.html", "w", encoding="utf-8") as f:
                f.write(page.content())
            print(f"📝 已保存 debug_pages/{report_id}.html")
        return "TIMEOUT_OR_NOT_FOUND"
    except Exception as e:
        print(f"❌ 报告 {report_id} 抓取异常: {e}")
        return "ERROR"

def main():
    input_csv = "hackerone.csv"
    output_csv = "hackerone_with_content.csv"

    # 加载 CSV
    df = pd.read_csv(input_csv)
    df = df.head(2) 
    if "url" not in df.columns:
        print("❌ CSV 中未找到 'url' 列")
        return

    # 提取 report ID
    df["report_id"] = df["url"].str.extract(r"reports/(\d+)")
    contents = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/125.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 800},
            locale="en-US"
        )
        context.add_init_script("Object.defineProperty(navigator, 'webdriver', { get: () => false });")
        page = context.new_page()

        for report_id in df["report_id"]:
            if pd.isna(report_id):
                contents.append("INVALID_URL")
                continue
            content = fetch_report_content(report_id, page)
            contents.append(content)
            time.sleep(1)

        browser.close()

    df["content"] = contents
    df.to_csv(output_csv, index=False)
    print(f"✅ 完成：已保存内容至 {output_csv}")

if __name__ == "__main__":
    main()
