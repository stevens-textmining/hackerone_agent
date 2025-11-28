import os
import json
import pandas as pd
from sklearn.model_selection import train_test_split

def load_reports(input_folder="../json"):
    data = []
    for filename in os.listdir(input_folder):
        if not filename.endswith(".json"):
            continue
        filepath = os.path.join(input_folder, filename)
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                report = json.load(f)
        except json.JSONDecodeError:
            print(f"⚠️ Cannot parse {filename}, skipping")
            continue

        # report id
        report_id = filename.replace(".json", "")

        # ground truth
        status = report.get("status", "")
        label = 1 if status == "Resolved" else 0

        # fields
        title = report.get("title", "")
        weakness = report.get("Weakness", "")
        summary = report.get("summary")
        timeline = report.get("timeline", [])
        timeline_first = timeline[0] if timeline else ""

        # 处理 summary: 可能是 str，也可能是 dict
        if isinstance(summary, dict):
            parts_summary = [f"[{k}] {v}" for k, v in summary.items() if v]
            summary = "\n".join(parts_summary)
        elif isinstance(summary, str):
            summary = summary.strip()
        else:
            summary = ""

        # 构造 text
        parts = []
        if title:
            parts.append(title)
        if weakness:
            parts.append(f"Weakness: {weakness}")
        if summary:
            parts.append(summary)
        elif timeline_first:
            parts.append(str(timeline_first))

        text = "\n\n".join(parts).strip()

        if text:
            data.append({"report_id": report_id, "text": text, "label": label})

    return pd.DataFrame(data)


if __name__ == "__main__":
    df = load_reports("../json")
    
    curl_df = pd.read_csv("/home/jzheng36/hackerone/curl_full_data.csv")
    curl_ids = set(curl_df["report_id"].astype(str))

    # A. curl 全部挑出来（test 必须包含）
    df_curl = df[df["report_id"].astype(str).isin(curl_ids)]

    # B. 非 curl 部分用于 split
    df_non_curl = df[~df["report_id"].astype(str).isin(curl_ids)]

    # 从非 curl 中 split
    train_df, test_non_curl = train_test_split(
        df_non_curl, test_size=0.2, stratify=df_non_curl["label"], random_state=42
    )

    # ⭐ 最终 test = 非 curl 的 20% + 全部 curl
    test_df = pd.concat([test_non_curl, df_curl], ignore_index=True)


    # print("总样本数:", len(df))
    # print("正样本数:", (df.label == 1).sum())
    # print("负样本数:", (df.label == 0).sum())

    # # 8:2 分层抽样
    # train_df, test_df = train_test_split(
    #     df, test_size=0.2, stratify=df["label"], random_state=42
    # )

    train_df.to_csv("train.csv", index=False)
    test_df.to_csv("test.csv", index=False)

    print("训练集:", len(train_df), "测试集:", len(test_df))
