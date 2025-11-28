import os
import json
import csv
from glob import glob
from multiprocessing import Pool, cpu_count

# 路径
neighbors_dir = "../neighbors_output"
reports_dir = "../json"
output_csv = "status_mismatch_pairs.csv"


def load_report_data(report_id, cache):
    """加载某个 report_id 的 status 和 stats_all_time，带缓存"""
    if report_id in cache:
        return cache[report_id]

    filepath = os.path.join(reports_dir, f"{report_id}.json")
    if not os.path.exists(filepath):
        cache[report_id] = {"status": None, "stats_all_time": None}
        return cache[report_id]

    try:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
            status = data.get("status")
            stats_all_time = data.get("stats_all_time", None)
            cache[report_id] = {
                "status": status,
                "stats_all_time": stats_all_time
            }
            return cache[report_id]
    except Exception as e:
        print(f"❌ 解析失败 {report_id}: {e}")
        cache[report_id] = {"status": None, "stats_all_time": None}
        return cache[report_id]


def is_duplicate_status(status: str) -> bool:
    """判断 status 是否含有 Duplicate"""
    if not status:
        return False
    return "duplicate" in status.lower()


def process_file(file):
    """处理单个 neighbors_{group}.jsonl 文件"""
    group = os.path.basename(file).replace("neighbors_", "").replace(".jsonl", "")
    cache = {}
    results = []

    with open(file, "r", encoding="utf-8") as f:
        for line in f:
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue

            report_id = obj.get("report_id")
            neighbors = obj.get("neighbors", [])

            report_data = load_report_data(report_id, cache)
            report_status = report_data.get("status")
            report_stats = report_data.get("stats_all_time")

            # 跳过 Duplicate 的主 report
            if not report_status or is_duplicate_status(report_status):
                continue

            # Step1: 找 similarity > 0.8 且 status 不同的
            selected = []
            for rank, nb in enumerate(neighbors, start=1):
                nb_id = nb["report_id"]
                similarity = nb.get("similarity", None)
                nb_data = load_report_data(nb_id, cache)
                nb_status = nb_data.get("status")
                nb_stats = nb_data.get("stats_all_time")

                # 跳过 Duplicate 的 neighbor
                if not nb_status or is_duplicate_status(nb_status):
                    continue

                if nb_status != report_status and similarity and similarity > 0.8:
                    selected.append({
                        "report_id": report_id,
                        "report_status": report_status,
                        "report_stats": report_stats,
                        "group": group,
                        "neighbor_id": nb_id,
                        "neighbor_status": nb_status,
                        "neighbor_stats": nb_stats,
                        "rank": rank,
                        "similarity": similarity
                    })

            # Step2: 如果没有符合条件的，就保留第一个 neighbor（只要 status 不同，且不是 Duplicate）
            if not selected and neighbors:
                nb = neighbors[0]
                nb_id = nb["report_id"]
                similarity = nb.get("similarity", None)
                nb_data = load_report_data(nb_id, cache)
                nb_status = nb_data.get("status")
                nb_stats = nb_data.get("stats_all_time")

                if nb_status and not is_duplicate_status(nb_status) and nb_status != report_status:
                    selected.append({
                        "report_id": report_id,
                        "report_status": report_status,
                        "report_stats": report_stats,
                        "group": group,
                        "neighbor_id": nb_id,
                        "neighbor_status": nb_status,
                        "neighbor_stats": nb_stats,
                        "rank": 1,
                        "similarity": similarity
                    })

            results.extend(selected)
    return results


def main():
    files = glob(os.path.join(neighbors_dir, "neighbors_*.jsonl"))

    # 并行处理
    with Pool(processes=cpu_count()) as pool:
        all_results = pool.map(process_file, files)

    # 展平成单一列表
    rows = [item for sublist in all_results for item in sublist]

    # 去重 (A,B) vs (B,A)
    seen = set()
    unique_rows = []
    for row in rows:
        pair = tuple(sorted([row["report_id"], row["neighbor_id"]]))
        if pair not in seen:
            seen.add(pair)
            unique_rows.append(row)

    # 保存为 CSV
    with open(output_csv, "w", newline="", encoding="utf-8") as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=[
            "report_id", "report_status", "report_stats",
            "group", "neighbor_id", "neighbor_status", "neighbor_stats",
            "rank", "similarity"
        ])
        writer.writeheader()
        for row in unique_rows:
            writer.writerow({
                "report_id": row["report_id"],
                "report_status": row["report_status"],
                "report_stats": json.dumps(row["report_stats"], ensure_ascii=False),
                "group": row["group"],
                "neighbor_id": row["neighbor_id"],
                "neighbor_status": row["neighbor_status"],
                "neighbor_stats": json.dumps(row["neighbor_stats"], ensure_ascii=False),
                "rank": row["rank"],
                "similarity": row["similarity"]
            })

    print(f"✅ 已保存 {len(unique_rows)} 条去重结果到 {output_csv}")


if __name__ == "__main__":
    main()
