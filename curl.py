#!/usr/bin/env python3
"""
只分析 Target Program = curl 的 HackerOne 样本数据
"""

import json
import os
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from scipy import stats
import warnings
warnings.filterwarnings('ignore')

def process_all_json_files(json_dir):
    """处理所有JSON文件，并只保留 Reported to = curl 的报告"""
    data = []
    files_processed = 0
    total_files = len([f for f in os.listdir(json_dir) if f.endswith('.json')])

    print(f"正在处理 {json_dir} 目录下的全部 {total_files} 个JSON文件...")
    
    curl_reports = 0  # 用于统计找到多少 curl 报告

    for filename in os.listdir(json_dir):
        if not filename.endswith('.json'):
            continue

        filepath = os.path.join(json_dir, filename)
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                report = json.load(f)

                # 🔥 过滤：只保留 Reported to 包含 curl 的报告
                program = report.get("Reported to", "")
                if not isinstance(program, str) or "curl" not in program.lower():
                    continue  # Skip 非 curl 报告

                curl_reports += 1

                # 提取基本信息
                record = {
                    'report_id': filename.replace('.json', ''),
                    'status': report.get('status'),
                    'is_accepted': 1 if report.get('status') == 'Resolved' else 0,
                    'reported_to': program
                }

                # 提取用户专业度指标
                stats_all_time = report.get('stats_all_time')
                if stats_all_time and isinstance(stats_all_time, dict):
                    record['signal'] = stats_all_time.get('Signal')
                    record['impact'] = stats_all_time.get('Impact')
                    record['reputation'] = stats_all_time.get('Reputation')

                credits = report.get('credits')
                if credits and isinstance(credits, dict):
                    record['vulnerabilities_found'] = credits.get('Vulnerabilities found')
                    record['thanks_received'] = credits.get('Thanks received')

                data.append(record)

        except Exception:
            continue

        files_processed += 1
        if files_processed % 2000 == 0:
            print(f"已扫描 {files_processed}/{total_files} 个文件...")

    print(f"\n扫描完成，共发现 curl 报告 {curl_reports} 条\n")

    df = pd.DataFrame(data)
    print(f"创建了包含 {len(df)} 个 curl 报告的数据框")
    return df

# ------------- 下面代码保持不变（你原来的分析逻辑） ----------------
# ------------- 我只把开头插入 curl 过滤，其他完全复用你的分析 ----------

def clean_and_analyze_data(df):
    """清洗数据并进行分析（仅 curl）"""
    print(f"\n=== curl 程序样本分析 ({len(df)} 份报告) ===")

    total_reports = len(df)
    accepted_reports = df['is_accepted'].sum()
    overall_acceptance_rate = accepted_reports / total_reports * 100

    print(f"curl 总报告数: {total_reports:,}")
    print(f"curl 被接受报告数: {accepted_reports:,}")
    print(f"curl 总体接受率: {overall_acceptance_rate:.2f}%")

    # 转换数据类型
    numeric_cols = ['signal', 'impact', 'reputation', 'vulnerabilities_found', 'thanks_received']
    for col in numeric_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors='coerce')

    df_with_expertise = df.dropna(subset=['signal', 'impact', 'reputation', 'vulnerabilities_found'], how='all')
    print(f"\n有专业度数据的 curl 报告数: {len(df_with_expertise):,}")
    print(f"这些报告的接受率: {df_with_expertise['is_accepted'].mean()*100:.2f}%")

    results = {}

    # 专业度指标
    expertise_metrics = {
        'signal': 'Signal',
        'impact': 'Impact',
        'reputation': 'Reputation',
        'vulnerabilities_found': 'Vulnerabilities Found'
    }

    # 五分位分析（与你原逻辑一致）
    for metric, metric_name in expertise_metrics.items():
        if metric not in df.columns:
            continue

        df_clean = df.dropna(subset=[metric])
        if len(df_clean) < 50:
            print(f"\n{metric_name} 样本量不足（{len(df_clean)} 条），跳过分析")
            continue

        print(f"\n--- {metric_name} 分析 (curl-only, 样本数 {len(df_clean)} ) ---")
        correlation = df_clean[metric].corr(df_clean['is_accepted'])
        print(f"{metric_name} 与接受率相关性: {correlation:.4f}")

        # 五分位分组
        try:
            # 第一次 qcut：获取实际分箱数量
            _, bin_edges = pd.qcut(
                df_clean[metric],
                q=5,
                retbins=True,
                duplicates='drop'
            )
            
            num_bins = len(bin_edges) - 1
            labels = [f"Q{i+1}" for i in range(num_bins)]
            
            df_clean['expertise_group'] = pd.qcut(
                df_clean[metric],
                q=num_bins,
                labels=labels,
                duplicates='drop'
            )

        except Exception as e:
            print(f"{metric_name} 五分位分箱失败: {e}")
            continue



        group_stats = df_clean.groupby('expertise_group').agg({
            'is_accepted': ['count', 'sum', 'mean'],
            metric: ['mean', 'std']
        }).round(4)

        group_stats.columns = ['样本数', '接受数', '接受率', f'{metric_name}均值', f'{metric_name}STD']
        group_stats['接受率_百分比'] = group_stats['接受率'] * 100

        results[metric] = {
            'correlation': correlation,
            'sample_size': len(df_clean),
            'group_stats': group_stats,
        }

        print(group_stats[['样本数','接受率_百分比',f'{metric_name}均值']])

    return df, df_with_expertise, results


def save_full_results(df, df_with_expertise, results):
    """保存所有输出"""
    print("\n正在保存 curl 完整分析结果...")

    df.to_csv('/home/jzheng36/hackerone/curl_full_data.csv', index=False)
    df_with_expertise.to_csv('/home/jzheng36/hackerone/curl_expertise_data.csv', index=False)

    with open('/home/jzheng36/hackerone/curl分析报告.md','w',encoding='utf-8') as f:
        f.write("# curl 程序漏洞报告 - 分析报告\n\n")
        f.write(f"- curl 报告数: {len(df):,}\n")
        f.write(f"- curl 接受率: {df['is_accepted'].mean()*100:.2f}%\n\n")

        for metric, r in results.items():
            f.write(f"## {metric}\n")
            f.write(f"- 样本数: {r['sample_size']}\n")
            f.write(f"- 相关性: {r['correlation']:.4f}\n\n")
            f.write(r['group_stats'].to_markdown())
            f.write("\n\n")

    print("已保存 curl-specific 分析结果！")


def main():
    print("HackerOne 专业度分析（curl-only）")
    print("="*60)

    json_dir = '/home/jzheng36/hackerone/json'

    # 只加载 curl 报告
    df = process_all_json_files(json_dir)

    if len(df) == 0:
        print("未发现任何 curl 报告！")
        return

    # 清洗 + 分析
    df, df_with_expertise, results = clean_and_analyze_data(df)

    # 绘图
    # plot_acceptance_rate_by_quintiles(results)

    # 保存
    save_full_results(df, df_with_expertise, results)

    print("\n分析完成！输出均已保存。")


if __name__ == "__main__":
    main()
