import pandas as pd

# 读取两个文件
deepseek = pd.read_csv("deepseek_results.csv")
gpt = pd.read_csv("classification_results.csv")
test = pd.read_csv("../h1_roberta_project/test.csv")

# 只保留 deepseek 中出现在 test 的 report_id
filtered_ds = deepseek[deepseek["report_id"].isin(test["report_id"])]
filtered_ds.to_csv("deepseek_test.csv", index=False)

# 只保留 gpt 中出现在 test 的 report_id
filtered_gpt = gpt[gpt["report_id"].isin(test["report_id"])]
filtered_gpt.to_csv("gpt_test.csv", index=False)
