import os
import json
from multiprocessing import Pool, cpu_count

# 文件夹路径
folder = "json"


keyword = "Resolved"

def contains_keyword(obj, word):
    """递归检查 JSON 对象里是否有包含指定关键字的字符串"""
    if isinstance(obj, dict):
        return any(contains_keyword(v, word) for v in obj.values())
    elif isinstance(obj, list):
        return any(contains_keyword(i, word) for i in obj)
    elif isinstance(obj, str):
        return word.lower() in obj.lower()
    return False

def process_file(filename):
    """处理单个 JSON 文件，返回符合条件的结果或 None"""
    if not filename.endswith(".json"):
        return None

    filepath = os.path.join(folder, filename)
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError:
        print(f"跳过无法解析的文件: {filename}")
        return None

    if (
        data.get("status") != "Resolved"
        and data.get("Weakness") == "Information Disclosure"
        # and data.get("Reported to") == "U.S. Dept Of Defense"
        # and contains_keyword(data, keyword)
    ):
        return {
            "file": filename,
            "title": data.get("title"),
            "Reported on": data.get("Reported on"),
            "Reported by": data.get("Reported by"),
            "Weakness": data.get("Weakness"),
            "status": data.get("status"),
        }

    return None


if __name__ == "__main__":
    files = os.listdir(folder)

    # 使用 CPU 核心数并行
    with Pool(processes=cpu_count()) as pool:
        results = pool.map(process_file, files)

    # 去掉 None
    results = [r for r in results if r]

    print(f"符合条件的报告共 {len(results)} 个：\n")
    # for r in results:
    #     print(json.dumps(r, indent=2, ensure_ascii=False))