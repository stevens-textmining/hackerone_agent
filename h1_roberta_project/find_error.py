import os
import json

def find_bad_summary(input_folder="../json"):
    bad_files = []
    for filename in os.listdir(input_folder):
        if not filename.endswith(".json"):
            continue
        filepath = os.path.join(input_folder, filename)
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                report = json.load(f)
        except json.JSONDecodeError:
            continue

        summary = report.get("summary")
        if summary is not None and not isinstance(summary, str):
            bad_files.append((filename, type(summary).__name__, summary))
    return bad_files

if __name__ == "__main__":
    bad = find_bad_summary("../json")
    if not bad:
        print("✅ 所有 summary 字段要么是字符串要么是 null")
    else:
        print("⚠️ 发现 summary 字段不是字符串的文件：")
        for filename, typ, val in bad:
            print(f"- {filename}: 类型={typ}, 内容示例={val}")
