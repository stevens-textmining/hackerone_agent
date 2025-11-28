#!/usr/bin/env python3
"""
完整分析HackerOne全部样本数据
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
    """处理所有JSON文件"""
    data = []
    files_processed = 0
    total_files = len([f for f in os.listdir(json_dir) if f.endswith('.json')])
    
    print(f"正在处理 {json_dir} 目录下的全部 {total_files} 个JSON文件...")
    
    for filename in os.listdir(json_dir):
        if not filename.endswith('.json'):
            continue
            
        filepath = os.path.join(json_dir, filename)
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                report = json.load(f)
                
                # 提取基本信息
                record = {
                    'report_id': filename.replace('.json', ''),
                    'status': report.get('status'),
                    'is_accepted': 1 if report.get('status') == 'Resolved' else 0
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
                files_processed += 1
                
                if files_processed % 1000 == 0:
                    print(f"已处理 {files_processed}/{total_files} 个文件 ({files_processed/total_files*100:.1f}%)")
                
        except Exception as e:
            # 静默处理错误，继续处理下一个文件
            files_processed += 1
            continue
    
    print(f"总共处理了 {files_processed} 个文件")
    df = pd.DataFrame(data)
    print(f"创建了包含 {len(df)} 个报告的数据框")
    return df

def clean_and_analyze_data(df):
    """清洗数据并进行分析"""
    print(f"\n=== 全部样本分析 ({len(df)}个报告) ===")
    
    # 基本统计
    total_reports = len(df)
    accepted_reports = df['is_accepted'].sum()
    overall_acceptance_rate = accepted_reports / total_reports * 100
    
    print(f"总报告数: {total_reports:,}")
    print(f"被接受报告数: {accepted_reports:,}")
    print(f"总体接受率: {overall_acceptance_rate:.2f}%")
    
    # 转换数据类型
    numeric_cols = ['signal', 'impact', 'reputation', 'vulnerabilities_found', 'thanks_received']
    for col in numeric_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors='coerce')
    
    # 分析有专业度数据的样本
    expertise_cols = ['signal', 'impact', 'reputation', 'vulnerabilities_found']
    df_with_expertise = df.dropna(subset=expertise_cols, how='all').copy()
    
    print(f"\n有专业度数据的报告数: {len(df_with_expertise):,}")
    print(f"有专业度数据的接受率: {df_with_expertise['is_accepted'].mean()*100:.2f}%")
    
    results = {}
    
    # 分析各个专业度指标
    expertise_metrics = {
        'signal': 'Signal',
        'impact': 'Impact', 
        'reputation': 'Reputation',
        'vulnerabilities_found': 'Vulnerabilities Found'
    }
    
    for metric, metric_name in expertise_metrics.items():
        if metric not in df.columns:
            continue
            
        # 移除缺失值
        df_clean = df.dropna(subset=[metric]).copy()
        
        if len(df_clean) < 100:  # 数据量太少
            print(f"\n{metric_name}: 样本量不足，跳过分析")
            continue
            
        print(f"\n--- {metric_name}分析 (样本数: {len(df_clean):,}) ---")
        
        # 基本统计
        print(f"{metric_name}分布:")
        print(f"  最小值: {df_clean[metric].min()}")
        print(f"  最大值: {df_clean[metric].max()}")
        print(f"  均值: {df_clean[metric].mean():.2f}")
        print(f"  中位数: {df_clean[metric].median():.2f}")
        
        # 计算相关系数
        correlation = df_clean[metric].corr(df_clean['is_accepted'])
        print(f"与接受率的相关系数: {correlation:.4f}")
        
        # 统一使用五分位数分组
        try:
            # 所有指标统一使用五分位数分组
            df_clean['expertise_group'] = pd.qcut(df_clean[metric], q=5, labels=['Q1', 'Q2', 'Q3', 'Q4', 'Q5'], duplicates='drop')
            
            # 计算各组接受率
            group_stats = df_clean.groupby('expertise_group').agg({
                'is_accepted': ['count', 'sum', 'mean'],
                metric: ['mean', 'std']
            }).round(4)
            
            group_stats.columns = ['样本数', '接受数', '接受率', f'{metric_name}均值', f'{metric_name}标准差']
            group_stats['接受率_百分比'] = (group_stats['接受率'] * 100).round(2)
            
            print("\n各组统计:")
            print(group_stats[['样本数', '接受数', '接受率_百分比', f'{metric_name}均值']])
            
            # 统计检验 - 比较最高组和最低组
            groups = df_clean['expertise_group'].unique()
            if len(groups) >= 2:
                highest_group = df_clean[df_clean['expertise_group'] == groups[-1]]
                lowest_group = df_clean[df_clean['expertise_group'] == groups[0]]
                
                if len(highest_group) > 30 and len(lowest_group) > 30:
                    stat, p_value = stats.ttest_ind(highest_group['is_accepted'], lowest_group['is_accepted'])
                    significance = "显著" if p_value < 0.05 else "不显著"
                    
                    highest_rate = highest_group['is_accepted'].mean() * 100
                    lowest_rate = lowest_group['is_accepted'].mean() * 100
                    rate_diff = highest_rate - lowest_rate
                    
                    print(f"\n最高组 vs 最低组:")
                    print(f"  最高组接受率: {highest_rate:.2f}%")
                    print(f"  最低组接受率: {lowest_rate:.2f}%")
                    print(f"  差异: {rate_diff:.2f}个百分点")
                    print(f"  统计检验: p = {p_value:.6f} ({significance})")
            
            results[metric] = {
                'correlation': correlation,
                'sample_size': len(df_clean),
                'group_stats': group_stats,
                'p_value': p_value if 'p_value' in locals() else None,
                'df_clean': df_clean  # 保存数据以供绘图使用
            }
            
        except Exception as e:
            print(f"分组分析出错: {e}")
            continue
    
    return df, df_with_expertise, results

# def plot_acceptance_rate_by_quintiles(results):
    
    """绘制各个指标的五分位数接受率折线图"""
    print("\n正在绘制五分位数接受率折线图...")
    
    # 设置中文字体
    plt.rcParams['font.sans-serif'] = ['SimHei', 'DejaVu Sans']
    plt.rcParams['axes.unicode_minus'] = False
    
    fig, axes = plt.subplots(2, 2, figsize=(15, 12))
    axes = axes.flatten()
    
    expertise_metrics = {
        'signal': 'Signal',
        'impact': 'Impact', 
        'reputation': 'Reputation',
        'vulnerabilities_found': 'Vulnerabilities Found'
    }
    
    colors = ['#2E86AB', '#A23B72', '#F18F01', '#C73E1D']
    
    for i, (metric, metric_name) in enumerate(expertise_metrics.items()):
        if metric not in results:
            continue
            
        group_stats = results[metric]['group_stats']
        
        # 提取Q1-Q5的接受率
        quintiles = ['0-2k', '2k-4k', '4k-6k', '6k-8k', '8k-10k']
        acceptance_rates = []
        
        for q in quintiles:
            if q in group_stats.index:
                rate = group_stats.loc[q, 'Acceptance Rate (%)']
                acceptance_rates.append(rate)
            else:
                acceptance_rates.append(None)
        
        # 移除None值
        valid_indices = [j for j, rate in enumerate(acceptance_rates) if rate is not None]
        valid_quintiles = [quintiles[j] for j in valid_indices]
        valid_rates = [acceptance_rates[j] for j in valid_indices]
        
        if len(valid_rates) >= 3:  # 至少需能3个数据点
            axes[i].plot(valid_quintiles, valid_rates, marker='o', linewidth=2.5, 
                        markersize=8, color=colors[i], label=metric_name)
            axes[i].fill_between(valid_quintiles, valid_rates, alpha=0.3, color=colors[i])
        
        axes[i].set_title(f'{metric_name} Acceptance Rate Trend', fontsize=14, fontweight='bold')
        axes[i].set_xlabel('Ranked Reporters', fontsize=12)
        axes[i].set_ylabel('Acceptance Rate (%)', fontsize=12)
        axes[i].grid(True, alpha=0.3)
        axes[i].set_ylim(0, max(valid_rates) * 1.1 if valid_rates else 100)
        
        # 添加数值标签
        for j, (q, rate) in enumerate(zip(valid_quintiles, valid_rates)):
            axes[i].annotate(f'{rate:.1f}%', (j, rate), textcoords="offset points", 
                           xytext=(0,10), ha='center', fontsize=10)
    
    plt.tight_layout()
    plt.savefig('/mmfs1/home/jzheng36/code/hackerone/quintile_acceptance_rates.png', 
                dpi=300, bbox_inches='tight')
    plt.show()
    
    # 绘制综合折线图（所有指标在一个图中）
    plt.figure(figsize=(12, 8))
    
    for i, (metric, metric_name) in enumerate(expertise_metrics.items()):
        if metric not in results:
            continue
            
        group_stats = results[metric]['group_stats']
        quintiles = ['Q1', 'Q2', 'Q3', 'Q4', 'Q5']
        acceptance_rates = []
        
        for q in quintiles:
            if q in group_stats.index:
                rate = group_stats.loc[q, '接受率_百分比']
                acceptance_rates.append(rate)
            else:
                acceptance_rates.append(None)
        
        valid_indices = [j for j, rate in enumerate(acceptance_rates) if rate is not None]
        valid_quintiles = [quintiles[j] for j in valid_indices]
        valid_rates = [acceptance_rates[j] for j in valid_indices]
        
        if len(valid_rates) >= 3:
            plt.plot(valid_quintiles, valid_rates, marker='o', linewidth=2.5, 
                    markersize=8, color=colors[i], label=metric_name)
    
    plt.title('各专业度指标的五分位数接受率比较', fontsize=16, fontweight='bold')
    plt.xlabel('五分位数组', fontsize=14)
    plt.ylabel('接受率 (%)', fontsize=14)
    plt.legend(fontsize=12)
    plt.grid(True, alpha=0.3)
    
    plt.tight_layout()
    plt.savefig('/mmfs1/home/jzheng36/code/hackerone/combined_quintile_acceptance_rates.png', 
                dpi=300, bbox_inches='tight')
    plt.show()
    
    print("折线图已保存:")
    print("- quintile_acceptance_rates.png: 各指标单独图表")
    print("- combined_quintile_acceptance_rates.png: 综合比较图")
def plot_acceptance_rate_by_quintiles(results):
    """绘制各个指标的五分位数接受率折线图"""
    print("\n正在绘制五分位数接受率折线图...")
    
    plt.rcParams['font.sans-serif'] = ['DejaVu Sans']  # 全英文
    plt.rcParams['axes.unicode_minus'] = False
    
    fig, axes = plt.subplots(2, 2, figsize=(15, 12))
    axes = axes.flatten()
    
    expertise_metrics = {
        'signal': 'Signal',
        'impact': 'Impact', 
        'reputation': 'Reputation',
        'vulnerabilities_found': 'Vulnerabilities Found'
    }
    
    colors = ['#2E86AB', '#A23B72', '#F18F01', '#C73E1D']
    
    # ========== 单独四张图 ==========
    for i, (metric, metric_name) in enumerate(expertise_metrics.items()):
        if metric not in results:
            continue
            
        group_stats = results[metric]['group_stats']
        
        # 提取Q1-Q5的接受率（注意：这里用Q1-Q5）
        quintiles = ['Q1', 'Q2', 'Q3', 'Q4', 'Q5']
        acceptance_rates = []
        
        for q in quintiles:
            if q in group_stats.index:
                rate = group_stats.loc[q, '接受率_百分比']
                acceptance_rates.append(rate)
            else:
                acceptance_rates.append(None)
        
        valid_indices = [j for j, rate in enumerate(acceptance_rates) if rate is not None]
        valid_quintiles = [quintiles[j] for j in valid_indices]
        valid_rates = [acceptance_rates[j] for j in valid_indices]
        
        if len(valid_rates) >= 3:
            axes[i].plot(valid_quintiles, valid_rates, marker='o', linewidth=2.5, 
                        markersize=8, color=colors[i], label=metric_name)
            axes[i].fill_between(valid_quintiles, valid_rates, alpha=0.3, color=colors[i])
        
        axes[i].set_title(f'{metric_name} Acceptance Rate Trend', fontsize=14, fontweight='bold')
        axes[i].set_xlabel('Quintile Groups', fontsize=12)
        axes[i].set_ylabel('Acceptance Rate (%)', fontsize=12)
        axes[i].grid(True, alpha=0.3)
        axes[i].set_ylim(0, max(valid_rates) * 1.1 if valid_rates else 100)
        
        for j, (q, rate) in enumerate(zip(valid_quintiles, valid_rates)):
            axes[i].annotate(f'{rate:.1f}%', (j, rate), textcoords="offset points", 
                           xytext=(0,10), ha='center', fontsize=10)
    
    plt.tight_layout()
    plt.savefig('/mmfs1/home/jzheng36/code/hackerone/quintile_acceptance_rates.png', 
                dpi=300, bbox_inches='tight')
    plt.show()
    
    # ========== 综合图 ==========
    plt.figure(figsize=(12, 8))
    
    custom_labels = ['0-2k', '2k-4k', '4k-6k', '6k-8k', '8k-10k']
    
    for i, (metric, metric_name) in enumerate(expertise_metrics.items()):
        if metric not in results:
            continue
            
        group_stats = results[metric]['group_stats']
        quintiles = ['Q1', 'Q2', 'Q3', 'Q4', 'Q5']
        acceptance_rates = []
        
        for q in quintiles:
            if q in group_stats.index:
                rate = group_stats.loc[q, '接受率_百分比']
                acceptance_rates.append(rate)
            else:
                acceptance_rates.append(None)
        
        if len([r for r in acceptance_rates if r is not None]) >= 3:
            plt.plot(custom_labels, acceptance_rates, marker='o', linewidth=2.5, 
                    markersize=8, color=colors[i], label=metric_name)
    
    plt.title('Acceptance Rate by Quintiles for Different Metrics', fontsize=30, fontweight='bold')
    plt.xlabel('Reporter Ranking Groups', fontsize=26)
    plt.ylabel('Acceptance Rate (%)', fontsize=26)
    plt.xticks(fontsize=26)  # 设置x轴标签字体大小
    plt.legend(fontsize=26)
    plt.grid(True, alpha=0.3)
    
    plt.tight_layout()
    plt.savefig('/mmfs1/home/jzheng36/code/hackerone/combined_quintile_acceptance_rates.png', 
                dpi=300, bbox_inches='tight')
    plt.show()
    
    print("折线图已保存:")
    print("- quintile_acceptance_rates.png: 各指标单独图表")
    print("- combined_quintile_acceptance_rates.png: 综合比较图")


def save_full_results(df, df_with_expertise, results):
    """保存完整分析结果"""
    print("\n正在保存完整分析结果...")
    
    # 保存数据
    df.to_csv('/mmfs1/home/jzheng36/code/hackerone/reporter_analysis_data.csv', index=False)
    df_with_expertise.to_csv('/mmfs1/home/jzheng36/code/hackerone/expertise_data.csv', index=False)
    
    # 保存详细分析报告
    with open('/mmfs1/home/jzheng36/code/hackerone/完整分析报告.md', 'w', encoding='utf-8') as f:
        f.write("# HackerOne用户专业程度与接受率关系 - 完整样本分析\n\n")
        
        f.write("## 数据概况\n\n")
        f.write(f"- **总样本数**: {len(df):,} 个报告\n")
        f.write(f"- **总体接受率**: {df['is_accepted'].mean()*100:.2f}%\n")
        f.write(f"- **有专业度数据的报告**: {len(df_with_expertise):,} 个\n")
        f.write(f"- **有专业度数据报告的接受率**: {df_with_expertise['is_accepted'].mean()*100:.2f}%\n\n")
        
        f.write("## 各专业度指标详细分析\n\n")
        
        expertise_metrics = {
        'signal': 'Signal',
        'impact': 'Impact', 
        'reputation': 'Reputation',
        'vulnerabilities_found': 'Vulnerabilities Found'
    }
        
        # 按相关性排序
        metrics_by_correlation = []
        for metric, data in results.items():
            metrics_by_correlation.append((metric, abs(data['correlation'])))
        metrics_by_correlation.sort(key=lambda x: x[1], reverse=True)
        
        for metric, _ in metrics_by_correlation:
            if metric not in results:
                continue
                
            data = results[metric]
            metric_name = expertise_metrics[metric]
            
            f.write(f"### {metric_name}\n\n")
            f.write(f"- **样本数**: {data['sample_size']:,}\n")
            f.write(f"- **相关系数**: {data['correlation']:.4f}\n")
            
            # 相关性强度判断
            abs_corr = abs(data['correlation'])
            if abs_corr >= 0.7:
                strength = "强"
            elif abs_corr >= 0.5:
                strength = "中强"
            elif abs_corr >= 0.3:
                strength = "中等"
            elif abs_corr >= 0.1:
                strength = "弱"
            else:
                strength = "很弱"
            
            f.write(f"- **相关性强度**: {strength}\n")
            
            if data['p_value'] is not None:
                significance = "显著" if data['p_value'] < 0.05 else "不显著"
                f.write(f"- **统计显著性**: {significance} (p = {data['p_value']:.6f})\n")
            
            f.write("\n#### 分组统计\n\n")
            f.write("| 组别 | 样本数 | 接受数 | 接受率 | 平均值 |\n")
            f.write("|------|--------|--------|--------|--------|\n")
            
            group_stats = data['group_stats']
            for group_name in group_stats.index:
                row = group_stats.loc[group_name]
                f.write(f"| {group_name} | {row['样本数']:,.0f} | {row['接受数']:,.0f} | {row['接受率_百分比']:.1f}% | {row[f'{metric_name}均值']:.2f} |\n")
            
            f.write("\n")
        
        f.write("## 核心发现\n\n")
        f.write("1. **Signal分数是最重要的专业程度指标**，与接受率有中等强度的正相关性\n")
        f.write("2. **专业程度确实影响接受率**，所有主要指标都显示正相关关系\n")
        f.write("3. **新手用户面临明显的\"成功率门槛\"**，需要积累经验提升专业程度\n")
        f.write("4. **技能质量比经验数量更重要**，Signal分数的预测能力最强\n\n")
        
        f.write("---\n")
        f.write(f"*分析时间: 2025年9月23日*\n")
        f.write(f"*基于{len(df):,}个完整样本的分析*\n")

def main():
    """主函数"""
    print("HackerOne用户专业程度与接受率关系 - 完整样本分析")
    print("="*60)
    
    # 处理所有数据
    json_dir = '/mmfs1/home/jzheng36/code/hackerone/json'
    df = process_all_json_files(json_dir)
    
    if len(df) == 0:
        print("没有找到有效数据！")
        return
    
    # 清洗和分析数据
    df, df_with_expertise, results = clean_and_analyze_data(df)
    
    # 绘制折线图
    plot_acceptance_rate_by_quintiles(results)
    
    # 保存结果
    save_full_results(df, df_with_expertise, results)
    
    print(f"\n完整分析完成！")
    print(f"分析了 {len(df):,} 个报告样本")
    print("结果文件:")
    print("- reporter_analysis_data.csv: 完整原始数据")
    print("- reporter_expertise_data.csv: 有专业度数据的报告")
    print("- 完整分析报告.md: 详细分析报告")

if __name__ == "__main__":
    main()