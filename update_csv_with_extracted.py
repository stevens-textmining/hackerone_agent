#!/usr/bin/env python3
"""
将已提取的内容更新到CSV文件中
"""

import pandas as pd
import os
import glob

def update_csv_with_extracted_content():
    """将extracted文件夹中的内容更新到CSV"""
    
    # 读取原CSV文件
    df = pd.read_csv("hackerone.csv")
    
    # 提取报告ID
    df['report_id'] = df['url'].str.extract(r'reports/(\d+)')
    
    # 添加content列
    if 'content' not in df.columns:
        df['content'] = ''
    
    print(f"📋 CSV文件共有 {len(df)} 个报告")
    
    # 查找所有已提取的内容文件
    extracted_files = glob.glob("extracted/extracted_content_*.txt")
    print(f"📁 找到 {len(extracted_files)} 个已提取的内容文件")
    
    updated_count = 0
    
    for file_path in extracted_files:
        # 从文件名提取报告ID
        filename = os.path.basename(file_path)
        report_id = filename.replace('extracted_content_', '').replace('.txt', '')
        
        # 读取内容
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read().strip()
            
            # 在DataFrame中找到对应的报告
            mask = df['report_id'] == report_id
            if mask.any():
                df.loc[mask, 'content'] = content
                print(f"✅ 更新报告 {report_id}: {len(content)} 字符")
                updated_count += 1
            else:
                print(f"⚠️ 未找到报告ID {report_id} 在CSV中")
                
        except Exception as e:
            print(f"❌ 读取文件 {file_path} 出错: {e}")
    
    # 保存更新后的CSV
    output_file = "hackerone_with_content.csv"
    df.to_csv(output_file, index=False)
    
    print(f"\n✅ 更新完成！")
    print(f"📊 成功更新 {updated_count} 个报告的内容")
    print(f"💾 已保存到: {output_file}")
    
    # 显示统计信息
    has_content = df['content'].astype(str).str.len() > 100
    success_count = has_content.sum()
    print(f"📈 CSV中有内容的报告: {success_count}/{len(df)}")

if __name__ == "__main__":
    update_csv_with_extracted_content()