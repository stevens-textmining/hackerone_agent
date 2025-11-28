from pathlib import Path
import json
import pandas as pd
from datetime import datetime
import csv

# 设置路径
json_folder = Path("./json")  # 你的 JSON 文件夹
output_csv = Path("./hackerone_reports_full.csv")

# 数据收集
data = []

# 工具函数：解析时间字符串
def parse_datetime(dt_str):
    try:
        return datetime.strptime(dt_str, "%B %d, %Y, %I:%M%p %Z")
    except Exception:
        return dt_str  # 保留原始字符串

# 处理所有 JSON 文件
for json_file in json_folder.glob("*.json"):
    try:
        report_id = json_file.stem
        content = json.loads(json_file.read_text(encoding="utf-8"))

        # 处理 summary 字段（有的为字符串，有的是 dict）
        summary = content.get("summary")
        if isinstance(summary, dict):
            summary_text = "\n".join(f"{k}: {v}" for k, v in summary.items())
        elif isinstance(summary, str):
            summary_text = summary
        else:
            summary_text = ""

        # timeline 合并为一段纯文本
        timeline = content.get("timeline", [])
        if isinstance(timeline, list):
            timeline_text = "\n".join(timeline)
        else:
            timeline_text = ""

        # 从 disclosed 字段提取年份
        disclosed_date = content.get("Disclosed", "")
        year = ""
        if disclosed_date and disclosed_date != "None":
            try:
                # 从日期字符串中提取年份，格式如 "October 7, 2016, 5:09am UTC"
                if "," in disclosed_date:
                    year_part = disclosed_date.split(",")[1].strip()
                    year = year_part.split(",")[0].strip()
            except:
                year = ""

        data.append({
            "report_id": report_id,
            "title": content.get("title"),
            "reported_on": content.get("Reported on"),
            "reported_by": content.get("Reported by"),
            "reported_to": content.get("Reported to"),
            "severity": content.get("Severity"),
            "disclosed": content.get("Disclosed"),
            "weakness": content.get("Weakness"),
            "cve_id": content.get("CVE ID"),
            "bounty": content.get("Bounty"),
            "account_details": content.get("Account details"),
            "status": content.get("status"),
            "year": year,
            "summary_text": summary_text,
            "timeline_text": timeline_text,
        })
    except Exception as e:
        print(f"[ERROR] {json_file.name}: {e}")

# 转为 DataFrame 并保存
df = pd.DataFrame(data)
df.to_csv(output_csv, index=False, quoting=csv.QUOTE_ALL, escapechar='\\')
print(f"[✓] 导出完成: {output_csv}")
