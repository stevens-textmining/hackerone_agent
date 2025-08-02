#!/usr/bin/env python3
"""
长时间运行的批量提取脚本 - 适合处理大量报告
只保留Summary部分内容
"""

import pandas as pd
import os
import time
import logging
from datetime import datetime
from playwright.sync_api import sync_playwright, TimeoutError
from bs4 import BeautifulSoup
import glob

# 设置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('extraction.log'),
        logging.StreamHandler()
    ]
)



def extract_content_from_html(html_content, report_id=None):
    """提取页面所有内容：通过CSS padding信息来恢复缩进"""
    soup = BeautifulSoup(html_content, 'html.parser')
    
    # 移除不需要的元素，但保留style信息
    for element in soup(['script', 'noscript', 'nav', 'header', 'footer']):
        element.decompose()
    
    # 查找主要内容区域
    main_element = soup.find('body') or soup.find('html')
    
    if not main_element:
        logging.error("未找到body或html元素")
        return "EXTRACTION_FAILED"
    
    # 使用基于padding的提取方法
    extracted_lines = []
    
    def process_element_recursively(element, context="main"):
        """递归处理元素，保持样式信息"""
        nonlocal extracted_lines
        
        # 跳过不需要的元素
        if element.name in ['style', 'script']:
            return
        
        # 获取元素的样式信息
        style = element.get('style', '') if hasattr(element, 'get') else ''
        class_names = element.get('class', []) if hasattr(element, 'get') else []
        
        # 计算缩进级别
        indent_level = 0
        
        # 从style中提取padding-left
        import re
        padding_match = re.search(r'padding-left:\s*(\d+)px', style)
        if padding_match:
            indent_level = int(padding_match.group(1)) // 20  # 每20px一个缩进级别
        
        # 从class中提取缩进信息（HackerOne使用Spacing-module格式）
        if isinstance(class_names, list):
            for cls in class_names:
                if 'ml-spacing-' in cls:  # HackerOne margin-left spacing
                    num_match = re.search(r'ml-spacing-(\d+)', cls)
                    if num_match:
                        spacing_px = int(num_match.group(1))
                        indent_level = max(indent_level, spacing_px // 16)  # 每16px一个缩进级别
                elif 'pl-spacing-' in cls:  # HackerOne padding-left spacing
                    num_match = re.search(r'pl-spacing-(\d+)', cls)
                    if num_match:
                        spacing_px = int(num_match.group(1))
                        indent_level = max(indent_level, spacing_px // 16)
                elif 'ml-spacing-' in cls and ('xs' in cls or 'sm' in cls or 'md' in cls or 'lg' in cls or 'xl' in cls):
                    # 处理HackerOne的响应式spacing类
                    if 'xs' in cls:
                        indent_level = max(indent_level, 1)
                    elif 'sm' in cls:
                        indent_level = max(indent_level, 2)
                    elif 'md' in cls:
                        indent_level = max(indent_level, 3)
                    elif 'lg' in cls:
                        indent_level = max(indent_level, 4)
                    elif 'xl' in cls:
                        indent_level = max(indent_level, 5)
        
        # 处理代码块
        if element.name in ['pre', 'code']:
            code_text = element.get_text()
            if code_text.strip():
                # 添加代码块标识
                if context == "main":
                    extracted_lines.append("Code 106 BytesUnwrap lines Copy Download")
                
                # 处理代码内容，保持原始缩进
                code_lines = code_text.split('\n')
                for i, line in enumerate(code_lines):
                    if line.strip():
                        # 根据内容类型决定缩进
                        if line.strip().startswith(('{', '}', '[', ']')):
                            extracted_lines.append(f" {line.strip()}")
                        elif line.strip().startswith('"') and ':' in line:
                            extracted_lines.append(f"     {line.strip()}")
                        else:
                            # 如果是纯代码行，保持适当缩进
                            base_indent = ' ' * (indent_level * 4)
                            extracted_lines.append(f"{base_indent}{line.strip()}")
            return
        
        # 处理文本内容
        if hasattr(element, 'string') and element.string:
            text = element.string.strip()
            if text and text not in ['Copy report id', 'Menu', 'Share:', 'Copy', 'Download', 'Unwrap lines', 'Bytes']:
                indent_str = ' ' * (indent_level * 4)
                extracted_lines.append(f"{indent_str}{text}")
        
        # 递归处理子元素
        if hasattr(element, 'children'):
            for child in element.children:
                if hasattr(child, 'name'):
                    process_element_recursively(child, context)
                elif hasattr(child, 'strip'):
                    # 处理纯文本节点
                    text = child.strip()
                    if text and text not in ['Copy report id', 'Menu', 'Share:', 'Copy', 'Download', 'Unwrap lines', 'Bytes']:
                        indent_str = ' ' * (indent_level * 4)
                        extracted_lines.append(f"{indent_str}{text}")
    
    # 开始处理主要内容
    process_element_recursively(main_element)
    
    # 清理和整理提取的内容
    cleaned_lines = []
    seen_content = set()
    
    # 关键词用于识别不同区域
    timeline_keywords = ['Timeline', 'submitted a report', 'posted a comment', 'changed the status', 'rewarded', 'updated the severity', 'closed the report', 'requested to disclose', 'agreed to disclose']
    metadata_keywords = ['Reported on', 'Reported by', 'Reported to', 'Report Id', 'Severity', 'Disclosed', 'Weakness', 'CVE ID', 'Bounty', 'Account details']
    
    main_content_section = True
    timeline_started = False
    metadata_started = False
    
    for line in extracted_lines:
        stripped_line = line.strip()
        
        # 跳过空行和单字符行
        if not stripped_line or (len(stripped_line) == 1 and not stripped_line.isdigit()):
            continue
        
        # 检测Timeline区域
        if any(keyword in stripped_line for keyword in timeline_keywords) and not timeline_started:
            if main_content_section and cleaned_lines:
                cleaned_lines.append("")
                cleaned_lines.append("Timeline")
                timeline_started = True
                main_content_section = False
        
        # 检测Metadata区域  
        elif any(keyword in stripped_line for keyword in metadata_keywords) and not metadata_started:
            if not main_content_section and cleaned_lines:
                cleaned_lines.append("")
                cleaned_lines.append("=" * 50 + " REPORT " + "=" * 50)
                metadata_started = True
        
        # 增强的去重逻辑
        if len(stripped_line) > 5:  # 对较短的行也进行去重
            # 对于重要内容，使用更严格的去重
            if stripped_line in seen_content:
                continue
            seen_content.add(stripped_line)
        
        # 跳过明显的重复数字行
        if stripped_line.isdigit() and len(stripped_line) < 5:
            continue
        
        # 保持原始缩进
        cleaned_lines.append(line)
    
    # 合并所有处理过的行
    content = '\n'.join(cleaned_lines)
    
    # 去除连续的空行
    import re
    content = re.sub(r'\n\s*\n\s*\n+', '\n\n', content)
    
    logging.info(f"提取的内容长度: {len(content)} 字符")
    
    if content and len(content) > 50:
        logging.info(f"✅ 内容提取成功: {len(content)} 字符")
        return content
    
    # 保存调试信息
    if report_id:
        os.makedirs("debug", exist_ok=True)
        with open(f"debug/debug_html_{report_id}.html", "w", encoding="utf-8") as f:
            f.write(html_content)
        if content:
            with open(f"debug/debug_content_{report_id}.txt", "w", encoding="utf-8") as f:
                f.write(content)
        logging.info(f"调试文件已保存: debug/debug_html_{report_id}.html")
    
    return "EXTRACTION_FAILED"

def fetch_single_report(report_id, context, max_retries=2):
    """抓取单个报告，增加重试机制"""
    url = f"https://hackerone.com/reports/{report_id}"
    
    for attempt in range(max_retries):
        page = context.new_page()
        
        try:
            logging.info(f"🔗 抓取报告 {report_id} (尝试 {attempt + 1}/{max_retries})")
            page.goto(url, wait_until='networkidle', timeout=60000)  # 等待网络空闲
            
            # 等待关键元素加载
            try:
                # 等待报告内容区域出现
                page.wait_for_selector('[data-testid="vulnerability-information"], .report-card, .markdown', timeout=30000)
                logging.info("✅ 关键元素已加载")
            except:
                logging.warning("⚠️ 关键元素加载超时，继续尝试")
            
            # 增加等待时间确保JavaScript内容充分加载
            # time.sleep(15)
            
            # # 滚动页面确保内容加载
            # page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            # time.sleep(3)
            
            # # 再次滚动到顶部
            # page.evaluate("window.scrollTo(0, 0)")
            # time.sleep(2)
            
            # 获取HTML并提取内容
            html_content = page.content()
            # save html for debugging
            # os.makedirs("html_test", exist_ok=True)
            # with open(f"html_test/report_{report_id}.html", "w", encoding="utf-8") as f:
            #     f.write(html_content)
            page.screenshot(path=f"screenshots/failure_{report_id}.png", full_page=True)
            content = extract_content_from_html(html_content, report_id)
            
            if content != "EXTRACTION_FAILED":
                # 保存提取的内容到两个位置
                os.makedirs("extracted", exist_ok=True)
                
                # 保存到本地目录
                local_file = f"extracted/extracted_content_{report_id}.txt"
                with open(local_file, "w", encoding="utf-8") as f:
                    f.write(content)
                
                # 保存到备份目录
                backup_dir = "/projects/stevens_text_mining/hackerone/extracted"
                try:
                    os.makedirs(backup_dir, exist_ok=True)
                    backup_file = f"{backup_dir}/extracted_content_{report_id}.txt"
                    with open(backup_file, "w", encoding="utf-8") as f:
                        f.write(content)
                    logging.info(f"✅ 报告 {report_id}: {len(content)} 字符 (已保存到本地和备份目录)")
                except Exception as e:
                    logging.warning(f"⚠️ 保存到备份目录失败: {e}")
                    logging.info(f"✅ 报告 {report_id}: {len(content)} 字符 (仅保存到本地)")
                
                return content
            else:
                logging.warning(f"❌ 报告 {report_id}: 内容提取失败")
                
        except Exception as e:
            logging.error(f"❌ 报告 {report_id} 尝试 {attempt + 1} 失败: {str(e)[:200]}...")
            if attempt == max_retries - 1:
                return "ERROR"
            time.sleep(5)  # 失败后等待30秒再重试
        finally:
            try:
                page.close()
            except:
                pass
    
    return "ERROR"


def get_remaining_reports():
    """获取需要处理的报告列表"""
    try:
        # csv_path = "hackerone.csv"
        csv_path = "test.csv"
        df = pd.read_csv(csv_path)
        df['report_id'] = df['url'].str.extract(r'reports/(\d+)')
        
        if csv_path == "test.csv":
            logging.info("🔬 使用 test.csv，将全部报告视为待处理")
            return df['report_id'].dropna().astype(str).tolist()
        
        # 获取已经提取的报告ID
        extracted_files = glob.glob("extracted/extracted_content_*.txt")
        extracted_ids = set()
        for file_path in extracted_files:
            filename = os.path.basename(file_path)
            report_id = filename.replace('extracted_content_', '').replace('.txt', '')
            extracted_ids.add(report_id)
        
        # 找出还没处理的报告
        remaining_reports = []
        for _, row in df.iterrows():
            report_id = str(row['report_id'])
            if pd.notna(row['report_id']) and report_id not in extracted_ids:
                remaining_reports.append(report_id)
        
        return remaining_reports
    except Exception as e:
        logging.error(f"读取CSV文件失败: {e}")
        return []

def long_running_extraction():
    """长时间运行的批量提取"""
    
    start_time = datetime.now()
    logging.info("🚀 开始长时间批量提取HackerOne报告...")
    
    while True:
        remaining_reports = get_remaining_reports()
        
        if not remaining_reports:
            logging.info("✅ 所有报告都已处理完成！")
            break
        
        logging.info(f"📋 发现 {len(remaining_reports)} 个待处理报告")
        
        # 每次处理10个报告，避免内存问题
        batch_size = 10
        batch_size = 1
        batch = remaining_reports[:batch_size]
        
        with sync_playwright() as p:
            # 优化浏览器启动参数
            browser = p.chromium.launch(
                headless=True,
                args=[
                    '--no-sandbox',
                    '--disable-dev-shm-usage',
                    '--disable-gpu',
                    '--disable-web-security',
                    '--disable-extensions',
                    '--disable-plugins',
                    '--disable-images',  # 不加载图片，提高速度
                ]
            )
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
                viewport={"width": 1280, "height": 720}  # 减小视口
            )
            
            processed = 0
            successful = 0
            
            try:
                for i, report_id in enumerate(batch):
                    logging.info(f"🔄 处理 {i+1}/{len(batch)}: 报告{report_id}")
                    
                    content = fetch_single_report(report_id, context)
                    processed += 1
                    
                    if content not in ['ERROR', 'EXTRACTION_FAILED']:
                        successful += 1
                    
                    # 减少报告之间的休息时间
                    time.sleep(2)
                    
                    # 每10个报告更新一次CSV
                    if processed % 10 == 0:
                        logging.info(f"💾 已处理 {processed} 个报告，成功 {successful} 个，更新CSV...")
                        os.system("python update_csv_with_extracted.py")
                        time.sleep(5)
                        
            except KeyboardInterrupt:
                logging.info("⚠️ 用户中断处理...")
                break
            except Exception as e:
                logging.error(f"批处理出错: {e}")
            finally:
                browser.close()
        
        # 批次完成后休息15秒
        time.sleep(15)
        
        # 每处理一批后显示进度
        total_extracted = len(glob.glob("extracted/extracted_content_*.txt"))
        elapsed = datetime.now() - start_time
        logging.info(f"📊 进度报告: 已提取 {total_extracted} 个报告，运行时间 {elapsed}")
    
    # 最终更新CSV
    logging.info("🔄 最终更新CSV文件...")
    os.system("python update_csv_with_extracted.py")
    
    total_time = datetime.now() - start_time
    total_extracted = len(glob.glob("extracted/extracted_content_*.txt"))
    logging.info(f"🎉 全部完成！总共提取 {total_extracted} 个报告，总运行时间 {total_time}")


if __name__ == "__main__":
    long_running_extraction()