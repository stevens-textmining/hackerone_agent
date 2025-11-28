#!/usr/bin/env python3
"""
分析HackerOne用户专业程度与接受率的关系
"""

import json
import os
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
from scipy import stats
import warnings
warnings.filterwarnings('ignore')

# 设置中文字体
plt.rcParams['font.sans-serif'] = ['SimHei', 'Arial Unicode MS', 'DejaVu Sans']
plt.rcParams['axes.unicode_minus'] = False

def load_report_data(json_dir):
    """加载所有JSON报告数据"""
    data = []
    
    print(f"正在加载 {json_dir} 目录下的JSON文件...")
    json_files = [f for f in os.listdir(json_dir) if f.endswith('.json')]
    
    for i, filename in enumerate(json_files):
        if i % 1000 == 0:
            print(f"已处理 {i}/{len(json_files)} 个文件...")
            
        filepath = os.path.join(json_dir, filename)
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                report = json.load(f)
                
                # 提取需要的字段
                record = {
                    'report_id': filename.replace('.json', ''),
                    'status': report.get('status'),
                    'bounty': report.get('Bounty', '0').replace('$', '').replace(',', '') if report.get('Bounty') else '0'
                }
                
                # 处理stats_all_time字段
                stats_all_time = report.get('stats_all_time', {})
                if stats_all_time:
                    record.update({
                        'signal': stats_all_time.get('Signal'),
                        'signal_percentile': stats_all_time.get('Signal Percentile', '0th').replace('th', '').replace('st', '').replace('nd', '').replace('rd', ''),
                        'impact': stats_all_time.get('Impact'),
                        'impact_percentile': stats_all_time.get('Impact Percentile', '0th').replace('th', '').replace('st', '').replace('nd', '').replace('rd', ''),
                        'reputation': stats_all_time.get('Reputation'),
                        'rank': stats_all_time.get('Rank')
                    })
                
                # 处理credits字段
                credits = report.get('credits', {})
                if credits:
                    record.update({
                        'vulnerabilities_found': credits.get('Vulnerabilities found'),
                        'thanks_received': credits.get('Thanks received')
                    })
                
                data.append(record)
                
        except Exception as e:
            print(f"处理文件 {filename} 时出错: {e}")
            continue
    
    print(f"总共加载了 {len(data)} 个报告")
    return pd.DataFrame(data)

def clean_data(df):
    """清洗数据"""
    print("正在清洗数据...")
    
    # 转换数据类型
    numeric_columns = ['signal', 'signal_percentile', 'impact', 'impact_percentile', 
                      'reputation', 'vulnerabilities_found', 'thanks_received']
    
    for col in numeric_columns:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors='coerce')
    
    # 处理bounty字段
    df['bounty'] = df['bounty'].astype(str).str.replace('$', '').str.replace(',', '')
    df['bounty_numeric'] = pd.to_numeric(df['bounty'], errors='coerce').fillna(0)
    
    # 创建接受率字段 (status为Resolved表示接受)
    df['is_accepted'] = (df['status'] == 'Resolved').astype(int)
    
    # 移除完全缺失专业度指标的记录
    expertise_cols = ['signal', 'impact', 'reputation', 'vulnerabilities_found']
    df_clean = df.dropna(subset=expertise_cols, how='all').copy()
    
    print(f"清洗后剩余 {len(df_clean)} 个报告")
    return df_clean

def analyze_expertise_acceptance(df):
    """分析专业程度与接受率的关系"""
    print("\n=== 用户专业程度与接受率关系分析 ===")
    
    # 基本统计
    total_reports = len(df)
    accepted_reports = df['is_accepted'].sum()
    overall_acceptance_rate = accepted_reports / total_reports * 100
    
    print(f"总报告数: {total_reports}")
    print(f"被接受报告数: {accepted_reports}")
    print(f"总体接受率: {overall_acceptance_rate:.2f}%")
    
    # 按不同专业度指标分组分析
    expertise_metrics = {
        'signal': 'Signal分数',
        'impact': 'Impact分数', 
        'reputation': '声誉值',
        'vulnerabilities_found': '发现的漏洞数量'
    }
    
    results = {}
    
    for metric, metric_name in expertise_metrics.items():
        if metric not in df.columns or df[metric].isna().all():
            continue
            
        print(f"\n--- {metric_name}与接受率分析 ---")
        
        # 移除该指标的缺失值
        df_metric = df.dropna(subset=[metric]).copy()
        
        # 按指标值分组
        if metric == 'vulnerabilities_found':
            # 对于漏洞数量，使用分组
            df_metric['expertise_group'] = pd.cut(df_metric[metric], 
                                                bins=[0, 1, 5, 20, 100, float('inf')], 
                                                labels=['新手(0-1)', '初级(1-5)', '中级(5-20)', '高级(20-100)', '专家(100+)'])
        else:
            # 对于其他指标，使用四分位数分组
            df_metric['expertise_group'] = pd.qcut(df_metric[metric], 
                                                 q=4, 
                                                 labels=['低', '中低', '中高', '高'])
        
        # 计算每组的接受率
        group_stats = df_metric.groupby('expertise_group').agg({
            'is_accepted': ['count', 'sum', 'mean'],
            metric: 'mean'
        }).round(3)
        
        group_stats.columns = ['报告数', '接受数', '接受率', f'平均{metric_name}']
        group_stats['接受率'] = group_stats['接受率'] * 100
        
        print(group_stats)
        
        # 相关性分析
        correlation = df_metric[metric].corr(df_metric['is_accepted'])
        print(f"{metric_name}与接受率的相关系数: {correlation:.4f}")
        
        # 统计显著性检验
        high_expertise = df_metric[df_metric[metric] > df_metric[metric].median()]
        low_expertise = df_metric[df_metric[metric] <= df_metric[metric].median()]
        
        stat, p_value = stats.ttest_ind(high_expertise['is_accepted'], low_expertise['is_accepted'])
        print(f"高{metric_name}组与低{metric_name}组接受率差异检验 p值: {p_value:.6f}")
        
        results[metric] = {
            'correlation': correlation,
            'p_value': p_value,
            'group_stats': group_stats
        }
    
    return results

def create_visualizations(df, results):
    """创建可视化图表"""
    print("\n正在创建可视化图表...")
    
    # 设置图表样式
    plt.style.use('seaborn-v0_8')
    fig = plt.figure(figsize=(20, 16))
    
    expertise_metrics = {
        'signal': 'Signal分数',
        'impact': 'Impact分数', 
        'reputation': '声誉值',
        'vulnerabilities_found': '发现的漏洞数量'
    }
    
    plot_idx = 1
    
    for metric, metric_name in expertise_metrics.items():
        if metric not in df.columns or df[metric].isna().all():
            continue
            
        df_metric = df.dropna(subset=[metric]).copy()
        
        # 散点图 - 专业度指标 vs 接受率
        plt.subplot(3, 3, plot_idx)
        
        # 为了更好的可视化，添加一些随机噪声
        y_jitter = df_metric['is_accepted'] + np.random.normal(0, 0.05, len(df_metric))
        
        plt.scatter(df_metric[metric], y_jitter, alpha=0.3, s=20)
        
        # 添加趋势线
        z = np.polyfit(df_metric[metric], df_metric['is_accepted'], 1)
        p = np.poly1d(z)
        plt.plot(df_metric[metric], p(df_metric[metric]), "r--", alpha=0.8, linewidth=2)
        
        plt.xlabel(metric_name)
        plt.ylabel('是否接受 (1=接受, 0=拒绝)')
        plt.title(f'{metric_name} vs 接受情况\n相关系数: {results[metric]["correlation"]:.4f}')
        plt.ylim(-0.2, 1.2)
        
        # 分组柱状图 - 接受率
        plt.subplot(3, 3, plot_idx + 4)
        
        if metric == 'vulnerabilities_found':
            df_metric['expertise_group'] = pd.cut(df_metric[metric], 
                                                bins=[0, 1, 5, 20, 100, float('inf')], 
                                                labels=['新手(0-1)', '初级(1-5)', '中级(5-20)', '高级(20-100)', '专家(100+)'])
        else:
            df_metric['expertise_group'] = pd.qcut(df_metric[metric], 
                                                 q=4, 
                                                 labels=['低', '中低', '中高', '高'])
        
        group_acceptance = df_metric.groupby('expertise_group')['is_accepted'].mean() * 100
        
        bars = plt.bar(range(len(group_acceptance)), group_acceptance.values)
        plt.xlabel(f'{metric_name}水平')
        plt.ylabel('接受率 (%)')
        plt.title(f'不同{metric_name}水平的接受率')
        plt.xticks(range(len(group_acceptance)), group_acceptance.index, rotation=45)
        
        # 在柱子上添加数值标签
        for bar, value in zip(bars, group_acceptance.values):
            plt.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 1, 
                    f'{value:.1f}%', ha='center', va='bottom')
        
        plot_idx += 1
        
        if plot_idx > 4:  # 只显示前4个指标
            break
    
    # 总体统计摘要
    plt.subplot(3, 3, 8)
    plt.axis('off')
    
    summary_text = f"""
    === 分析摘要 ===
    
    总报告数: {len(df):,}
    总体接受率: {df['is_accepted'].mean()*100:.2f}%
    
    相关性分析:
    """
    
    for metric, metric_name in expertise_metrics.items():
        if metric in results:
            corr = results[metric]['correlation']
            p_val = results[metric]['p_value']
            significance = "显著" if p_val < 0.05 else "不显著"
            summary_text += f"\n{metric_name}: r={corr:.3f} ({significance})"
    
    plt.text(0.1, 0.9, summary_text, transform=plt.gca().transAxes, 
             verticalalignment='top', fontsize=12, fontfamily='monospace')
    
    plt.tight_layout()
    plt.savefig('/mmfs1/home/jzheng36/code/hackerone/expertise_acceptance_analysis.png', 
                dpi=300, bbox_inches='tight')
    plt.show()

def main():
    """主函数"""
    print("HackerOne用户专业程度与接受率关系分析")
    print("="*50)
    
    # 加载数据
    json_dir = '/mmfs1/home/jzheng36/code/hackerone/json'
    df = load_report_data(json_dir)
    
    # 清洗数据
    df_clean = clean_data(df)
    
    # 分析关系
    results = analyze_expertise_acceptance(df_clean)
    
    # 创建可视化
    create_visualizations(df_clean, results)
    
    # 保存详细结果
    print("\n正在保存分析结果...")
    
    # 保存原始数据
    df_clean.to_csv('/mmfs1/home/jzheng36/code/hackerone/expertise_analysis_data.csv', index=False)
    
    # 保存统计结果
    with open('/mmfs1/home/jzheng36/code/hackerone/expertise_analysis_results.txt', 'w', encoding='utf-8') as f:
        f.write("HackerOne用户专业程度与接受率关系分析结果\n")
        f.write("="*60 + "\n\n")
        
        f.write(f"总报告数: {len(df_clean):,}\n")
        f.write(f"被接受报告数: {df_clean['is_accepted'].sum():,}\n")
        f.write(f"总体接受率: {df_clean['is_accepted'].mean()*100:.2f}%\n\n")
        
        expertise_metrics = {
            'signal': 'Signal分数',
            'impact': 'Impact分数', 
            'reputation': '声誉值',
            'vulnerabilities_found': '发现的漏洞数量'
        }
        
        for metric, metric_name in expertise_metrics.items():
            if metric in results:
                f.write(f"--- {metric_name}与接受率分析 ---\n")
                f.write(f"相关系数: {results[metric]['correlation']:.4f}\n")
                f.write(f"统计显著性 p值: {results[metric]['p_value']:.6f}\n")
                f.write(f"显著性: {'显著' if results[metric]['p_value'] < 0.05 else '不显著'}\n\n")
                
                f.write("各组接受率统计:\n")
                f.write(results[metric]['group_stats'].to_string())
                f.write("\n\n")
    
    print("分析完成！")
    print(f"结果已保存到:")
    print(f"- 数据文件: expertise_analysis_data.csv")
    print(f"- 图表文件: expertise_acceptance_analysis.png") 
    print(f"- 统计结果: expertise_analysis_results.txt")

if __name__ == "__main__":
    main()