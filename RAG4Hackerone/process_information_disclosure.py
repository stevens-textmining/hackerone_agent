#!/usr/bin/env python3
"""Classify bug bounty reports using GPT-5 with Information Disclosure references."""

from __future__ import annotations

import csv
import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd
from openai import OpenAI

logger = logging.getLogger(__name__)


def configure_logging(log_path: Path) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)

    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)

    for handler in list(root_logger.handlers):
        root_logger.removeHandler(handler)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)

    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(formatter)
    root_logger.addHandler(file_handler)


PROMPT_TEMPLATE = """
You are an expert bug bounty assistant.

Vendor's in-scope assets and policies:
{vendor_scope}

Below are example reports retrieved from the knowledge base that are semantically similar 
to the current report. Each example includes the report content, type, desc.

Use them as reasoning references — do not classify them again.

Retrieved reference reports:
{rag_reports}

Now, determine whether the following new report is VALID (1) or INVALID (0).

Report to evaluate:
{report_text}

Output only:
1 = VALID
0 = INVALID
""".strip()


LEGEND_TEXT = """Legend:
 - Identifier: Asset or endpoint name (e.g., URL, wildcard, or repo).
 - Type: Asset type such as SOURCE_CODE, WEBSITE, WILDCARD, etc.
 - Coverage: Whether this asset is in program scope (True = In Scope, False = Out of Scope).
"""

@dataclass
class ReferenceReport:
    report_id: str
    title: str
    content: str
    report_type: str
    desc: str


def load_api_key(env_path: Path) -> str:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if api_key:
        return api_key
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            if key.strip() == "OPENAI_API_KEY":
                api_key = value.strip()
                if api_key:
                    os.environ["OPENAI_API_KEY"] = api_key
                    return api_key
    raise RuntimeError("OPENAI_API_KEY not found in environment or .env file")


def load_neighbors(neighbors_path: Path) -> Dict[str, List[Dict[str, float]]]:
    mapping: Dict[str, List[Dict[str, float]]] = {}
    with neighbors_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            record = json.loads(line)
            neighbors = record.get("neighbors", [])
            neighbors.sort(key=lambda item: item.get("similarity", 0.0), reverse=True)
            mapping[record["report_id"]] = neighbors
    return mapping


def load_reports(json_dir: Path) -> Dict[str, Dict]:
    reports: Dict[str, Dict] = {}
    for path in sorted(json_dir.glob("*.json")):
        try:
            reports[path.stem] = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"Failed to parse {path}") from exc
    return reports


def extract_report_text(report: Dict) -> Optional[str]:
    summary = report.get("summary")
    if isinstance(summary, str) and summary.strip():
        return summary.strip()
    timeline = report.get("timeline") or []
    for entry in timeline:
        if isinstance(entry, str) and entry.strip():
            return entry.strip()
    return None


def load_reference_metadata(xlsx_path: Path) -> Dict[str, Dict[str, str]]:
    if not xlsx_path.exists():
        logger.warning("找不到参考元数据文件 %s，type/desc 将留空", xlsx_path)
        return {}
    df = pd.read_excel(xlsx_path)
    mapping: Dict[str, Dict[str, str]] = {}
    for _, row in df.iterrows():
        file_name = str(row.get("File", "")).strip()
        if not file_name:
            continue
        report_id = Path(file_name).stem
        mapping[report_id] = {
            "type": _clean_metadata_field(row.get("type")),
            "desc": _clean_metadata_field(row.get("desc")),
        }
    return mapping


def _clean_metadata_field(value: object) -> str:
    if value is None:
        return ""
    if pd.isna(value):
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def load_report_map(report_map_path: Path) -> Dict[str, str]:
    mapping: Dict[str, str] = {}
    if not report_map_path.exists():
        logger.warning("找不到 report_map.csv 文件 %s", report_map_path)
        return mapping
    with report_map_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            name = (row.get("Reported_to_original") or "").strip()
            handle_value = (row.get("Team_handle") or "").strip()
            if not name or not handle_value:
                continue
            mapping[name.lower()] = handle_value
    return mapping


def read_scope_csv(team_handle: str, assets_dir: Path, max_lines: int = 50) -> Optional[str]:
    """读取 vendor scope CSV 并生成带说明的文本。"""
    if not team_handle:
        return None

    csv_path = assets_dir / f"{team_handle}.csv"
    if not csv_path.exists():
        logger.info("团队 %s 的资产文件不存在: %s", team_handle, csv_path)
        return None

    lines: List[str] = []
    try:
        with csv_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            fieldnames = reader.fieldnames or []
            if not fieldnames:
                return None

            lines.append(LEGEND_TEXT)
            lines.append("")

            count = 0
            for row in reader:
                if count >= max_lines:
                    break

                identifier = (row.get("identifier") or "").strip()
                asset_type = (row.get("asset_type") or "").strip()
                instr = (row.get("instruction") or "").strip()
                coverage = (row.get("eligible_for_submission") or "").strip()
                coverage_norm = "True" if coverage.lower() in {"true", "1", "yes", "y"} else "False"

                if not (identifier or asset_type or instr or coverage):
                    continue
                if coverage_norm != "False":
                    continue

                note = instr or "(no instruction)"
                lines.append(
                    f"- Identifier: {identifier or '(no id)'} | Type: {asset_type or '?'} | Coverage: {coverage_norm}"
                )
                count += 1

            if count == 0:
                return None
            return chr(10).join(lines)
    except Exception as exc:
        logger.warning("读取 %s 时失败: %s", csv_path, exc)
        return None



def resolve_team_handle(reported_to: str, report_map: Dict[str, str]) -> Optional[str]:
    if not reported_to:
        return None
    key = reported_to.strip().lower()
    if not key:
        return None
    return report_map.get(key)


def determine_ground_truth(status: Optional[str]) -> int:
    if not status:
        return 0
    status_norm = status.strip().lower()
    return 1 if status_norm.startswith("resolved") else 0


def build_reference_reports(
    neighbor_ids: List[str],
    reports: Dict[str, Dict],
    metadata: Dict[str, Dict[str, str]],
) -> List[ReferenceReport]:
    references: List[ReferenceReport] = []
    for neighbor_id in neighbor_ids:
        report = reports.get(neighbor_id)
        if not report:
            logger.warning("邻居报告 %s 未在 json 目录中找到，跳过", neighbor_id)
            continue
        if report.get("Weakness") != "Information Disclosure":
            logger.info("邻居报告 %s 的 Weakness 不是 Information Disclosure，跳过", neighbor_id)
            continue
        content = extract_report_text(report) or "[No summary or timeline content available]"
        meta = metadata.get(neighbor_id, {})
        references.append(
            ReferenceReport(
                report_id=neighbor_id,
                title=(report.get("title") or "").strip() or "[No Title]",
                content=content,
                report_type=meta.get("type", "") or "[Unknown Type]",
                desc=meta.get("desc", "") or "[No Description]",
            )
        )
    return references


def format_reference_reports(references: List[ReferenceReport]) -> str:
    if not references:
        return "None"
    blocks: List[str] = []
    for index, ref in enumerate(references, start=1):
        block = (
            f"Reference Report {index} (ID: {ref.report_id})\n"
            f"Title: {ref.title}\n"
            f"Type: {ref.report_type}\n"
            f"Desc: {ref.desc}\n"
            f"Content:\n{ref.content}"
        )
        blocks.append(block)
    return "\n\n".join(blocks)


def build_report_text(
    report_id: str,
    report: Dict,
    metadata: Dict[str, Dict[str, str]],
) -> str:
    title = (report.get("title") or "").strip() or "[No Title]"
    status = (report.get("status") or "").strip() or "[Unknown Status]"
    content = extract_report_text(report) or "[No summary or timeline content available]"
    meta = metadata.get(report_id, {})
    report_type = meta.get("type", "") or "[Unknown Type]"
    desc = meta.get("desc", "") or "[No Description]"
    return (
        f"Report ID: {report_id}\n"
        f"Title: {title}\n"
        f"Status: {status}\n"
        f"Type: {report_type}\n"
        f"Desc: {desc}\n"
        f"Content:\n{content}"
    )


def call_gpt(client: OpenAI, prompt: str) -> str:
    completion = client.chat.completions.create(
        model="gpt-5",
        messages=[
            {"role": "system", "content": "Classify bug bounty reports as VALID (1) or INVALID (0)."},
            {"role": "user", "content": prompt},
        ],
    )
    return completion.choices[0].message.content.strip()


def normalize_prediction(raw_output: str) -> str:
    text = raw_output.strip()
    if not text:
        logger.warning("模型返回空输出，默认判定为 0")
        return "0"
    first_char = text[0]
    if first_char in {"0", "1"}:
        return first_char
    upper = text.upper()
    if "INVALID" in upper and "VALID" not in upper:
        return "0"
    if "VALID" in upper and "INVALID" not in upper:
        return "1"
    digits = [ch for ch in text if ch in {"0", "1"}]
    if digits:
        logger.warning("模型输出 %s 不符合规范，选取第一个数字 %s", text, digits[0])
        return digits[0]
    logger.warning("无法解析模型输出 %s，默认判定为 0", text)
    return "0"


def main() -> None:
    base_dir = Path(__file__).resolve().parent
    log_path = base_dir / "logs" / "coverage-false.log"
    configure_logging(log_path)
    logger.info("日志将写入 %s", log_path)
    json_dir = base_dir / "json"
    neighbors_path = base_dir / "neighbors_Information_Disclosure.jsonl"
    metadata_path = base_dir / "information disclosure.xlsx"
    report_map_path = base_dir / "report_map.csv"
    assets_dir = base_dir / "assets_csv"
    env_path = base_dir / ".env"

    if not json_dir.exists():
        raise FileNotFoundError(f"Missing json directory at {json_dir}")
    if not neighbors_path.exists():
        raise FileNotFoundError(f"Missing neighbors file at {neighbors_path}")
    if not assets_dir.exists():
        logger.warning("assets_csv 目录不存在: %s", assets_dir)

    load_api_key(env_path)

    reports = load_reports(json_dir)
    logger.info("共加载 %d 份报告", len(reports))

    neighbors = load_neighbors(neighbors_path)
    logger.info("邻居索引包含 %d 个报告", len(neighbors))

    metadata = load_reference_metadata(metadata_path)
    logger.info("元数据中包含 %d 条 type/desc 信息", len(metadata))

    report_map = load_report_map(report_map_path)
    logger.info("报告映射表载入 %d 个键", len(report_map))

    client = OpenAI()
    output_path = base_dir / "coverage-false.csv"
    logger.info("开始写入分类结果到 %s", output_path)

    with output_path.open("w", encoding="utf-8", newline="") as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(["report_id", "ground_truth", "prediction"])

        report_items = sorted(reports.items(), key=lambda item: item[0])
        total = len(report_items)
        vendor_cache: Dict[str, Optional[str]] = {}

        for index, (report_id, report) in enumerate(report_items, start=1):
            title = (report.get("title") or "").strip()
            weakness = (report.get("Weakness") or "").strip()
            if weakness != "Information Disclosure":
                logger.info("[%d/%d] 报告 %s 标题《%s》，Weakness=%s，跳过", index, total, report_id, title, weakness or '[None]')
                continue

            status = report.get("status")
            ground_truth = determine_ground_truth(status)
            neighbor_meta = neighbors.get(report_id, [])[:3]
            neighbor_ids = [item.get("report_id") for item in neighbor_meta if item.get("report_id")]

            if neighbor_ids:
                logger.info("[%d/%d] 报告 %s 标题《%s》，邻居: %s", index, total, report_id, title, ", ".join(neighbor_ids))
            else:
                logger.info("[%d/%d] 报告 %s 标题《%s》，没有找到邻居", index, total, report_id, title)

            reported_to = (report.get("Reported to") or "").strip()
            team_handle = resolve_team_handle(reported_to, report_map)
            if team_handle:
                logger.info("[%d/%d] 报告 %s 的 Reported to='%s' 映射到团队 %s", index, total, report_id, reported_to, team_handle)
                if team_handle in vendor_cache:
                    vendor_scope_text = vendor_cache[team_handle]
                else:
                    vendor_scope_text = read_scope_csv(team_handle, assets_dir)
                    vendor_cache[team_handle] = vendor_scope_text
            else:
                if reported_to:
                    logger.info("[%d/%d] 报告 %s 的 Reported to='%s' 未匹配任何团队", index, total, report_id, reported_to)
                else:
                    logger.info("[%d/%d] 报告 %s 缺少 Reported to 信息", index, total, report_id)
                vendor_scope_text = None

            if vendor_scope_text:
                asset_count = vendor_scope_text.count('\n')
                logger.info("[%d/%d] 报告 %s 获取到团队资产信息，共 %d 行", index, total, report_id, asset_count)
            else:
                logger.info("[%d/%d] 报告 %s 未获取到团队资产信息", index, total, report_id)

            references = build_reference_reports(neighbor_ids, reports, metadata)
            rag_reports = format_reference_reports(references)
            report_text = build_report_text(report_id, report, metadata)
            vendor_scope_for_prompt = vendor_scope_text or "(No specific scope found)"

            prompt = PROMPT_TEMPLATE.format(
                vendor_scope=vendor_scope_for_prompt,
                rag_reports=rag_reports,
                report_text=report_text,
            )

            # print(prompt)
            logger.info("[%d/%d] 调用 gpt-5 判定报告 %s", index, total, report_id)
            raw_output = call_gpt(client, prompt)
            prediction = normalize_prediction(raw_output)
            writer.writerow([report_id, ground_truth, prediction])
            logger.info("[%d/%d] 报告 %s ground truth=%s, prediction=%s", index, total, report_id, ground_truth, prediction)

    logger.info("全部报告处理完成")


if __name__ == "__main__":
    main()
