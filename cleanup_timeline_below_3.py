#!/usr/bin/env python3
"""
清理timeline少于3个的文件
"""

import json
import os
from pathlib import Path

def cleanup_timeline_below_3():
    """删除timeline少于3个的JSON和MD文件"""
    
    json_dir = Path("json")
    extracted_dir = Path("extracted")
    
    if not json_dir.exists():
        print("❌ json目录不存在")
        return
        
    removed_count = 0
    total_count = 0
    kept_count = 0
    
    print("🧹 开始清理timeline少于3个的文件...")
    
    for json_file in json_dir.glob("*.json"):
        total_count += 1
        try:
            with open(json_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            timeline = data.get('timeline', [])
            timeline_count = len(timeline) if timeline else 0
            
            # 检查是否需要删除：timeline少于3个
            if timeline_count < 3:
                print(f"🗑️  删除timeline={timeline_count}的文件: {json_file.name}")
                
                # 删除JSON文件
                json_file.unlink()
                
                # 删除对应的MD文件
                report_id = json_file.stem
                md_file = extracted_dir / f"report_{report_id}.md"
                if md_file.exists():
                    md_file.unlink()
                    print(f"🗑️  同时删除MD文件: {md_file.name}")
                
                removed_count += 1
            else:
                kept_count += 1
                if timeline_count >= 10:
                    print(f"✅ 保留有{timeline_count}个timeline的文件: {json_file.name}")
                
        except Exception as e:
            print(f"❌ 处理文件 {json_file.name} 时出错: {e}")
    
    print(f"\n📊 清理完成:")
    print(f"   总文件数: {total_count}")
    print(f"   删除文件数: {removed_count}")
    print(f"   保留文件数: {kept_count}")
    
    # 显示保留文件的timeline分布
    if kept_count > 0:
        print(f"\n📈 保留文件的timeline分布:")
        timeline_counts = []
        for json_file in json_dir.glob("*.json"):
            try:
                with open(json_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                timeline = data.get('timeline', [])
                timeline_count = len(timeline) if timeline else 0
                timeline_counts.append(timeline_count)
            except:
                pass
        
        if timeline_counts:
            timeline_counts.sort()
            print(f"   Timeline数量范围: {min(timeline_counts)} - {max(timeline_counts)}")
            print(f"   平均timeline数量: {sum(timeline_counts)/len(timeline_counts):.1f}")
            print(f"   分布: {timeline_counts[:10]}{'...' if len(timeline_counts) > 10 else ''}")

if __name__ == "__main__":
    cleanup_timeline_below_3()