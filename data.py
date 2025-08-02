from playwright.sync_api import sync_playwright
import time
import os

def fetch_hackerone_overview_batch(pages=500, delay=5):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/125.0.0.0 Safari/537.36"
            ),
            viewport={'width': 1280, 'height': 800},
            locale='en-US'
        )

        context.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {
                get: () => false
            });
        """)

        page = context.new_page()

        for i in range(0, pages + 1):
            url = f"https://hackerone.com/hacktivity/overview?queryString=disclosed%3Atrue&sortField=latest_disclosable_activity_at&sortDirection=DESC&pageIndex={i}"
            print(f"正在加载第 {i} 页...")
            try:
                page.goto(url, wait_until="networkidle")
                time.sleep(delay)
                html_content = page.content()
                with open(f"h1_page_{i:04}.html", "w", encoding="utf-8") as f:
                    f.write(html_content)
                print(f"第 {i} 页保存完成。")
            except Exception as e:
                print(f"第 {i} 页出错：{e}")
                continue

        browser.close()

# 调用
fetch_hackerone_overview_batch(pages=1, delay=5)
