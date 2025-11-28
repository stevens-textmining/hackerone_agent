import pandas as pd

# 读取两个文件
demo = pd.read_csv("/home/jzheng36/code/hackerone/gpt/rag_gpt.csv")
cls = pd.read_csv("/home/jzheng36/code/hackerone/gpt/classification_results.csv")

# #  找出 classification_results 中的 TP（gt=1, label=1）
# tp_ids = cls.loc[(cls["gt"] == 1) & (cls["label"] == 1), "report_id"]

# 找出 classification_results 中结果不一致的
tp_ids = cls.loc[cls["gt"] != cls["label"], "report_id"]

#  找出 demo_gpt 中的
fn_ids = demo.loc[(demo["gt"] == 1) & (demo["label"] == 1), "report_id"]

# 找出交集
intersection = set(fn_ids).intersection(set(tp_ids))
# save to csv, id, label, gt
result = demo[demo["report_id"].isin(intersection)][["report_id", "label", "gt"]]
result.to_csv("debug_rag.csv", index=False)

