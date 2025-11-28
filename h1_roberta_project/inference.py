import pandas as pd
import torch
from torch.utils.data import DataLoader, Dataset
from transformers import RobertaTokenizer, RobertaForSequenceClassification
from sklearn.metrics import classification_report, confusion_matrix
from tqdm import tqdm

# 参数
BATCH_SIZE = 32
MAX_LEN = 128
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"

# 加载模型和 tokenizer
model_path = "./roberta-h1"
tokenizer = RobertaTokenizer.from_pretrained(model_path)
model = RobertaForSequenceClassification.from_pretrained(model_path)
model.to(DEVICE)
model.eval()

# 定义 Dataset
class ReportDataset(Dataset):
    def __init__(self, df, tokenizer, max_len):
        self.ids = df["report_id"].tolist()   # 保存 report_id
        self.texts = df["text"].tolist()
        self.labels = df["label"].tolist()
        self.tokenizer = tokenizer
        self.max_len = max_len

    def __len__(self):
        return len(self.texts)

    def __getitem__(self, idx):
        text = str(self.texts[idx])
        enc = self.tokenizer(
            text,
            truncation=True,
            padding="max_length",
            max_length=self.max_len,
            return_tensors="pt"
        )
        item = {key: val.squeeze(0) for key, val in enc.items()}
        item["labels"] = torch.tensor(self.labels[idx], dtype=torch.long)
        item["report_id"] = self.ids[idx]   # 也返回 id
        return item

# 加载数据
test_df = pd.read_csv("test.csv")
test_dataset = ReportDataset(test_df, tokenizer, MAX_LEN)
test_loader = DataLoader(test_dataset, batch_size=BATCH_SIZE, shuffle=False)

# 推理
results = []
y_true, y_pred = [], []

with torch.no_grad():
    for batch in tqdm(test_loader, desc="Evaluating"):
        input_ids = batch["input_ids"].to(DEVICE)
        attention_mask = batch["attention_mask"].to(DEVICE)
        labels = batch["labels"].to(DEVICE)
        report_ids = batch["report_id"]

        outputs = model(input_ids=input_ids, attention_mask=attention_mask)
        probs = torch.softmax(outputs.logits, dim=1)
        preds = torch.argmax(probs, dim=1)

        y_true.extend(labels.cpu().tolist())
        y_pred.extend(preds.cpu().tolist())

        for rid, gt, pr, prob in zip(report_ids, labels.cpu().tolist(), preds.cpu().tolist(), probs.cpu().tolist()):
            results.append({
                "report_id": rid,
                "ground_truth": gt,
                "prediction": pr,
                "prob_0": float(prob[0]),
                "prob_1": float(prob[1]),
            })

# 输出评估结果
print("📊 分类报告:")
print(classification_report(y_true, y_pred, digits=4))

print("🔍 混淆矩阵:")
print(confusion_matrix(y_true, y_pred))

# 保存结果到 CSV
results_df = pd.DataFrame(results)
results_df.to_csv("predictions.csv", index=False, encoding="utf-8")
print("✅ 已保存到 predictions.csv")
