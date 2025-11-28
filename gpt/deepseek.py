import os
import json
import csv
import time
import re
from batch import build_prompt
from openai import OpenAI

# 用 DeepSeek 的 base_url + api_key
client = OpenAI(
    api_key="sk-1c55197eb7494c51ad47423fb09aa269",
    base_url="https://api.deepseek.com"
)

def classify_report(prompt: str, retries: int = 6, delay: int = 5):
    """
    调用 DeepSeek 分类，返回 (label, output)。
    - label: int, 1/0/-1
    - output: str, 模型原始输出
    """
    for attempt in range(1, retries + 1):
        try:
            resp = client.chat.completions.create(
                model="deepseek-chat",   # DeepSeek 的聊天模型
                messages=[
                    {"role": "system", "content": "You are a helpful assistant"},
                    {"role": "user", "content": prompt},
                ],
                max_tokens=32,
                stream=False,
            )

            output = (resp.choices[0].message.content or "").strip()

            # 结果有效
            if output in {"0", "1"}:
                return int(output), output

            # 结果无效 → 触发重试
            print(f"⚠️ Unexpected output (attempt {attempt}/{retries}): {repr(output)}")

        except Exception as e:
            print(f"⚠️ Error (attempt {attempt}/{retries}): {e}")

        # 第3次失败后 sleep 一会
        if attempt == 3:
            print("⏸️ Sleeping before retry...")
            time.sleep(delay)

        # 达到最大次数 → 放弃
        if attempt == retries:
            print("❌ Failed after max retries")
            return -1, output if 'output' in locals() else ""




if __name__ == "__main__":
    input_folder = "../json"
    input_folder = "../organized_reports/Information_Disclosure"
    output_csv = "deepseek_taxonomy_results.csv"

    # 已完成的report_id集合
    done_ids = set()
    if os.path.exists(output_csv):
        with open(output_csv, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            next(reader, None)  # 跳过表头
            for row in reader:
                if row:
                    done_ids.add(row[0])

    with open(output_csv, "a", newline="", encoding="utf-8") as csvfile:
        writer = csv.writer(csvfile)
        # 如果是新文件 → 写表头
        if not done_ids:
            writer.writerow(["report_id", "gt", "output", "label"])

        for filename in os.listdir(input_folder):
            if not filename.endswith(".json"):
                continue

            report_id = filename.replace(".json", "")
            if report_id in done_ids:  # 跳过已处理
                continue

            filepath = os.path.join(input_folder, filename)
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except json.JSONDecodeError:
                print(f"⚠️ Cannot parse {filename}, skipping")
                continue

            # ground truth
            status = data.get("status", "")
            gt = 1 if status == "Resolved" else 0

            # report text
            summary = data.get("summary")
            title = data.get("title", "")
            timeline = data.get("timeline", [])
            timeline_first = timeline[0] if timeline else ""

            prompt = build_prompt(title, summary, timeline_first)

            # 调用 GPT 分类
            label, output = classify_report(prompt)

            print(f"{report_id}: gt={gt}, label={label}, output={output}")

            writer.writerow([report_id, gt, output, label])
            csvfile.flush()
