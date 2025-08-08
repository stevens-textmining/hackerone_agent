from pathlib import Path
from playwright.sync_api import sync_playwright
import re
import csv
import json
import time
import logging
from datetime import datetime
import random

def setup_logging():
    """设置日志记录"""
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler('hackerone_scraper.log'),
            logging.StreamHandler()
        ]
    )
    return logging.getLogger(__name__)


def create_browser_with_retry(playwright, max_retries=2):
    """创建浏览器实例，带重试机制和反检测配置"""
    
    
    for attempt in range(max_retries):
        try:
            browser = playwright.chromium.launch(
                headless=True,
                args=[
                    "--no-sandbox",
                    "--disable-dev-shm-usage",
                    
                    # "--disable-gpu",
                    # "--disable-software-rasterizer",
                    # "--disable-breakpad",
                    # "--disable-crash-reporter",
                    # "--disable-client-side-phishing-detection",
                    
                    # "--disable-extensions"

                ]
            )
            return browser
        except Exception as e:
            logging.warning(f"Browser launch attempt {attempt + 1} failed: {e}")
            if attempt < max_retries - 1:
                time.sleep(2 ** attempt)  # 指数退避
            else:
                raise


def detect_cloudflare_block(page):
    """检测是否遇到Cloudflare阻拦页面"""
    try:
        # 检查页面内容是否包含Cloudflare错误指标
        content = page.content()
        if any(indicator in content.lower() for indicator in [
            'cloudflare', 'error 1020', 'error 1015', 
            'access denied', 'blocked'
        ]):
            return True
    except:
        pass
    return False


def wait_with_random_delay(min_seconds=1, max_seconds=5):
    """随机延迟等待，避免过于规律的请求模式"""
    import random
    delay = random.uniform(min_seconds, max_seconds)
    time.sleep(delay)
    return delay


def fetch_hackerone_report(page, url: str, max_retries=1):
    """
    抓取 HackerOne 报告，带重试和错误恢复机制
    返回 (summaries, timeline_items, right_text) 三元组
    """
    logger = logging.getLogger(__name__)
    
    for attempt in range(max_retries):
        try:
            # 检查页面是否崩溃
            if page.is_closed():
                raise Exception("Page is closed")
            
            # 随机延迟，避免过于频繁的请求
            delay = wait_with_random_delay(2, 6)
            logger.debug(f"Waiting {delay:.1f}s before accessing {url}")
            
            # 导航到页面，使用domcontentloaded而不是networkidle
            page.goto(url, wait_until="domcontentloaded", timeout=300000)
            
            # # 检查是否遇到Cloudflare阻拦
            # if detect_cloudflare_block(page):
            #     logger.warning(f"Cloudflare block detected for {url}")
            #     raise Exception("Cloudflare blocked access")
            
            # 等待关键元素，增加超时时间
            try:
                page.wait_for_selector('div.report-card', timeout=600000)
            except Exception as e:
                # 如果report-card未找到，检查页面是否有其他内容
                title = page.title()
                logger.warning(f"Report card not found. Page title: {title}")
                if "error" in title.lower() or "not found" in title.lower():
                    raise Exception(f"Page error: {title}")
                raise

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
                items = timeline_wrapper.query_selector_all("div.timeline-item")
                logger.debug(f"Found {len(items)} timeline items")
                
                for i, item in enumerate(items):
                    timeline_content = item.inner_text().strip()
                    if timeline_content:
                        timeline_items.append(timeline_content)
                        logger.debug(f"Timeline item {i+1}: {timeline_content[:100]}...")
                
                logger.info(f"Extracted {len(timeline_items)} timeline items for {url}")
            else:
                timeline_items = []  # 保持空列表，后续写入 NO_TIMELINE_FOUND

            return summaries, timeline_items, right_text
            
        except Exception as e:
            error_msg = str(e)
            logger.warning(f"Attempt {attempt + 1} failed for {url}: {error_msg}")
            
            # 如果是Cloudflare相关错误，延长等待时间
            if "cloudflare" in error_msg.lower() or "blocked" in error_msg.lower():
                if attempt < max_retries :
                    wait_time = 30 + (attempt * 15)  # 30, 45秒等待
                    logger.info(f"Cloudflare detected, waiting {wait_time}s before retry...")
                    time.sleep(wait_time)
                else:
                    raise Exception(f"Blocked by Cloudflare after {max_retries} attempts")
            else:
                if attempt < max_retries - 1:
                    wait_time = 3 + (2 ** attempt)  # 5, 7秒等待
                    logger.info(f"Waiting {wait_time}s before retry...")
                    time.sleep(wait_time)
                    
                    # 尝试刷新页面
                    try:
                        if not page.is_closed():
                            page.reload(wait_until="domcontentloaded", timeout=45000)
                    except Exception as reload_error:
                        logger.warning(f"Page reload failed: {reload_error}")
                else:
                    raise


def save_markdown(report_id: str, summaries, timeline_items, right_text):
    """
    生成并写入 markdown 文件到 extracted 文件夹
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
    out_path = Path("extracted") / f"report_{report_id}.md"
    out_path.write_text(md_text, encoding="utf-8")
    print(f"✅ Saved markdown to {out_path.absolute()}")
    return md_text


def parse_metadata(right_text):
    """
    从右侧元数据文本中提取各个字段
    """
    metadata = {}
    
    # 提取各个字段的正则表达式
    patterns = {
        "Reported on": r"Reported on\s*(.+?)(?:\n|$)",
        "Reported by": r"Reported by\s*(.+?)(?:\n|$)",
        "Reported to": r"Reported to\s*(.+?)(?:\n|$)",
        "Severity": r"Severity\s*(.+?)(?:\n|$)",
        "Disclosed": r"Disclosed\s*(.+?)(?:\n|$)",
        "Weakness": r"Weakness\s*(.+?)(?:\n|$)",
        "CVE ID": r"CVE ID\s*(.+?)(?:\n|$)",
        "Bounty": r"Bounty\s*(.+?)(?:\n|$)",
        "Account details": r"Account details\s*(.+?)(?:\n|$)"
    }
    
    for field, pattern in patterns.items():
        match = re.search(pattern, right_text, re.MULTILINE | re.IGNORECASE)
        if match:
            metadata[field] = match.group(1).strip()
        else:
            metadata[field] = None
    
    return metadata


def parse_summaries(summaries):
    """
    解析 summaries 为所需的字典格式
    """
    if not summaries:
        return None
    
    if len(summaries) == 1:
        return summaries[0][1]  # 如果只有一个summary，直接返回内容
    
    # 多个 summaries，构建字典
    summary_dict = {}
    for title, body in summaries:
        # 提取组织名称，如 "Summary By GitLab" -> "GitLab"
        if "summary by" in title.lower():
            org_name = title.lower().replace("summary by", "").strip()
            org_name = org_name.title()
        else:
            org_name = title
        summary_dict[org_name] = body
    
    return summary_dict


def save_json(report_id: str, csv_row, md_content, summaries, timeline_items, right_text):
    """
    保存为 JSON 格式到 json 文件夹
    """
    # 解析元数据
    metadata = parse_metadata(right_text)
    
    # 解析 summaries
    parsed_summaries = parse_summaries(summaries)
    
    # 构建最终的 JSON 数据
    json_data = {
        "title": csv_row["title"],
        # "md": md_content,
        "Reported on": metadata.get("Reported on"),
        "Reported by": metadata.get("Reported by"),
        "Reported to": metadata.get("Reported to"),
        "Severity": metadata.get("Severity"),
        "Disclosed": metadata.get("Disclosed"),
        "Weakness": metadata.get("Weakness"),
        "CVE ID": metadata.get("CVE ID"),
        "Bounty": metadata.get("Bounty"),
        "Account details": metadata.get("Account details"),
        "summary": parsed_summaries,
        "timeline": timeline_items if timeline_items else []
    }
    
    # 保存到 json 文件夹
    json_path = Path("json") / f"{report_id}.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(json_data, f, ensure_ascii=False, indent=2)
    
    print(f"✅ Saved JSON to {json_path.absolute()}")


def save_progress(report_id, status, error_msg=None):
    """保存处理进度"""
    progress_file = Path("progress.log")
    timestamp = datetime.now().isoformat()
    with open(progress_file, "a", encoding="utf-8") as f:
        f.write(f"{timestamp},{report_id},{status},{error_msg or ''}\n")


def validate_content(summaries, timeline_items, right_text):
    """
    验证内容是否有效，如果summary和timeline都没找到就跳过
    """
    has_valid_summary = False
    has_valid_timeline = False
    
    # 检查summary
    if summaries:
        for title, body in summaries:
            if body and body.strip() and "NO_SUMMARY_FOUND" not in body:
                has_valid_summary = True
                break
    
    # 检查timeline
    if timeline_items:
        valid_items = [item for item in timeline_items if item.strip()]
        if len(valid_items) >= 3:
            has_valid_timeline = True
    
    # 如果summary和timeline都没有有效内容，跳过
    if not has_valid_summary and not has_valid_timeline:
        return False
    
    return True


def cleanup_invalid_files():
    """清理现有的无效文件（包含NO_SUMMARY_FOUND和NO_TIMELINE_FOUND的）"""
    logger = logging.getLogger(__name__)
    extracted_dir = Path("extracted")
    json_dir = Path("json")
    
    if not extracted_dir.exists():
        return
    
    removed_count = 0
    
    for md_file in extracted_dir.glob("*.md"):
        try:
            content = md_file.read_text(encoding="utf-8")
            
            # 检查是否包含无效标记
            if ("NO_SUMMARY_FOUND" in content and "NO_TIMELINE_FOUND" in content):
                # 提取report_id
                report_id = md_file.stem.replace("report_", "")
                json_file = json_dir / f"{report_id}.json"
                
                # 删除md文件
                md_file.unlink()
                logger.info(f"🗑️  Removed invalid MD file: {md_file.name}")
                
                # 删除对应的json文件
                if json_file.exists():
                    json_file.unlink()
                    logger.info(f"🗑️  Removed corresponding JSON file: {json_file.name}")
                
                removed_count += 1
                
        except Exception as e:
            logger.warning(f"Error checking file {md_file}: {e}")
    
    if removed_count > 0:
        logger.info(f"🧹 Cleaned up {removed_count} invalid files")
    else:
        logger.info("✅ No invalid files found to clean up")


def process_with_browser_recovery(playwright, csv_data, start_index=0):
    """带浏览器恢复机制的处理函数"""
    logger = logging.getLogger(__name__)
    browser = None
    page = None
    
    try:
        browser = create_browser_with_retry(playwright)
        # page = browser.new_page()
        context = browser.new_context()
        page = context.new_page()
        
        # 设置页面错误处理
        page.on("crash", lambda: logger.error("Page crashed"))
        page.on("pageerror", lambda error: logger.error(f"Page error: {error}"))
        
        processed_count = 0
        recovered_count = 0
        
        for i, row in enumerate(csv_data[start_index:], start_index):
            report_id = None
            try:
                title = row["title"]
                url_path = row["url"]
                
                if url_path.startswith("reports/"):
                    full_url = f"https://hackerone.com/{url_path}"
                else:
                    full_url = url_path
                
                report_id = full_url.rstrip("/").split("/")[-1]
                
                extracted_dir = Path("extracted")
                json_dir = Path("json")
                json_path = json_dir / f"{report_id}.json"
                md_path = extracted_dir / f"report_{report_id}.md"
                
                md_exists = md_path.exists()
                json_exists = json_path.exists()
                
                if md_exists and json_exists:
                    # logger.info(f"⏭️  Skipping {report_id}: both files exist")
                    continue
                
                if md_exists and not json_exists:
                    logger.info(f"🔁 Recovering from markdown for {report_id}")
                    try:
                        md_content = md_path.read_text(encoding="utf-8")
                        
                        # 提取右侧元数据块
                        right_text_match = re.search(
                            r"## 🧾 Metadata Sidebar \(Right Panel\)\n(.+?)\n---", md_content, re.DOTALL
                        )
                        right_text = right_text_match.group(1).strip() if right_text_match else "RIGHT_CONTENT_NOT_FOUND"
                        
                        # 提取 summary 段
                        summary_blocks = re.findall(
                            r"#### (Summary By [^\n]+)\n(.+?)(?=\n####|\n###|\Z)", md_content, re.DOTALL
                        )
                        summaries = [(t.strip(), b.strip()) for t, b in summary_blocks]
                        
                        # timeline 段
                        timeline_match = re.search(r"### Timeline\n(.+)", md_content, re.DOTALL)
                        timeline_text = timeline_match.group(1).strip() if timeline_match else ""
                        timeline_items = [t.strip() for t in re.split(r"\n---\n", timeline_text)] if timeline_text else []
                        
                        save_json(report_id, row, md_content, summaries, timeline_items, right_text)
                        save_progress(report_id, "recovered")
                        recovered_count += 1
                    except Exception as e:
                        logger.error(f"❌ Failed to recover {report_id} from markdown: {e}")
                        save_progress(report_id, "recover_failed", str(e))
                    continue
                
                # 正常抓取流程
                logger.info(f"🔄 Processing report {report_id}: {title}")
                
                # 检查页面状态，如果有问题就重新创建
                if page.is_closed():
                    logger.warning("Page is closed, recreating...")
                    # page = browser.new_page()
                    context = browser.new_context()
                    page = context.new_page()
                    page.on("crash", lambda: logger.error("Page crashed"))
                    page.on("pageerror", lambda error: logger.error(f"Page error: {error}"))
                
                summaries, timeline_items, right_text = fetch_hackerone_report(page, full_url)
                
                # 验证内容是否有效
                if not validate_content(summaries, timeline_items, right_text):
                    logger.warning(f"⏭️  Skipping {report_id}: no valid summary or timeline found")
                    save_progress(report_id, "skipped_invalid", "No valid summary or timeline")
                    continue
                
                md_content = save_markdown(report_id, summaries, timeline_items, right_text)
                save_json(report_id, row, md_content, summaries, timeline_items, right_text)
                save_progress(report_id, "completed")
                processed_count += 1
                
                # 每处理10个报告休息一下，防止过载
                if processed_count % 10 == 0:
                    logger.info(f"Processed {processed_count} reports, taking a short break...")
                    time.sleep(10)  # 增加休息时间
                
                # 每处理50个报告后更长时间休息
                if processed_count % 50 == 0 and processed_count > 0:
                    logger.info(f"Processed {processed_count} reports, taking a longer break...")
                    time.sleep(60)  # 1分钟休息
                
            except Exception as e:
                error_msg = str(e)
                logger.error(f"❌ Error processing {report_id or 'unknown'}: {error_msg}")
                if report_id:
                    save_progress(report_id, "failed", error_msg)
                
                # 如果是浏览器崩溃相关错误，重启浏览器
                if any(keyword in error_msg.lower() for keyword in ['crashed', 'closed', 'disconnected']):
                    logger.warning("Browser issue detected, restarting browser...")
                    try:
                        if browser:
                            browser.close()
                    except:
                        pass
                    
                    # 递归重新开始处理剩余的报告
                    return process_with_browser_recovery(playwright, csv_data, i + 1)
                
                continue
        
        return processed_count, recovered_count
        
    finally:
        if browser:
            try:
                browser.close()
            except:
                pass


def process_csv():
    """
    读取 hackerone.csv 并处理每一行，支持防重复、错误恢复和浏览器崩溃恢复
    """
    logger = setup_logging()
    logger.info("Starting HackerOne report processing...")
    
    # 首先清理无效文件
    logger.info("🧹 Cleaning up invalid files...")
    cleanup_invalid_files()
    
    csv_path = Path("hackerone.csv")
    if not csv_path.exists():
        logger.error("❌ hackerone.csv not found!")
        return

    extracted_dir = Path("extracted")
    json_dir = Path("json")
    extracted_dir.mkdir(exist_ok=True)
    json_dir.mkdir(exist_ok=True)

    # 读取所有CSV数据
    with open(csv_path, "r", encoding="utf-8") as f:
        csv_data = list(csv.DictReader(f))

    total_reports = len(csv_data)
    logger.info(f"Found {total_reports} reports to process")

    error_count = 0
    skipped_invalid_count = 0
    
    try:
        with sync_playwright() as p:
            processed_count, recovered_count = process_with_browser_recovery(p, csv_data)
            
            # 统计各种结果
            skipped_count = 0
            for row in csv_data:
                url_path = row.get("url", "")
                if url_path.startswith("reports/"):
                    full_url = f"https://hackerone.com/{url_path}"
                else:
                    full_url = url_path
                
                if not full_url or "reports/" not in full_url:
                    continue
                    
                report_id = full_url.rstrip("/").split("/")[-1]
                json_path = json_dir / f"{report_id}.json"
                md_path = extracted_dir / f"report_{report_id}.md"
                
                if json_path.exists() and md_path.exists():
                    skipped_count += 1

            # 从进度日志统计错误和跳过的报告
            progress_file = Path("progress.log")
            if progress_file.exists():
                with open(progress_file, "r", encoding="utf-8") as f:
                    for line in f:
                        if ",failed," in line:
                            error_count += 1
                        elif ",skipped_invalid," in line:
                            skipped_invalid_count += 1

            logger.info(f"\n📊 Final Summary:")
            logger.info(f"✅ Processed from scratch: {processed_count}")
            logger.info(f"🔁 Recovered from existing markdown: {recovered_count}")
            logger.info(f"⏭️  Already completed: {skipped_count}")
            logger.info(f"⚠️  Skipped (invalid content): {skipped_invalid_count}")
            logger.info(f"❌ Failed with errors: {error_count}")
            logger.info(f"📁 Total reports: {total_reports}")
            
            # 实时错误监控提示
            if error_count > 0:
                logger.warning(f"⚠️  {error_count} reports failed - check progress.log for details")
                
    except KeyboardInterrupt:
        logger.info("\n🛑 Processing interrupted by user")
        logger.info("Progress has been saved. You can resume by running the script again.")
    except Exception as e:
        logger.error(f"❌ Fatal error: {e}")
        raise



if __name__ == "__main__":
    process_csv()
