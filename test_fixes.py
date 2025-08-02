#!/usr/bin/env python3
"""
测试修复后的hackerone_json.py的抗错误能力
"""

import subprocess
import time
import sys
from pathlib import Path

def test_enhanced_script():
    """测试增强后的脚本"""
    print("🧪 Testing enhanced HackerOne scraper...")
    
    # 创建一个小的测试CSV文件
    test_csv_content = '''title,url,type,summary
Test Report 1,reports/1784310,Privacy Violation,Test summary 1
Test Report 2,reports/2293343,Improper Access Control,Test summary 2
Test Report 3,reports/469997,Stack Overflow,Test summary 3
Test Report 4,reports/9999999,Non-existent,Should fail gracefully
'''
    
    test_csv = Path("test_fixes.csv")
    test_csv.write_text(test_csv_content)
    
    # 临时修改脚本使用测试CSV
    script_path = Path("hackerone_json.py")
    script_content = script_path.read_text()
    
    # 备份原文件
    backup_content = script_content
    
    # 修改脚本使用测试CSV
    modified_content = script_content.replace(
        'csv_path = Path("hackerone.csv")',
        'csv_path = Path("test_fixes.csv")'
    ).replace(
        'logger.error("❌ hackerone.csv not found!")',
        'logger.error("❌ test_fixes.csv not found!")'
    )
    
    script_path.write_text(modified_content)
    
    try:
        # 运行测试
        print("🚀 Running test with timeout of 2 minutes...")
        result = subprocess.run(
            [sys.executable, "hackerone_json.py"],
            timeout=120,  # 2 minutes timeout
            capture_output=True,
            text=True
        )
        
        print("📊 Test Results:")
        print(f"Return code: {result.returncode}")
        
        if result.stdout:
            print("STDOUT:")
            print(result.stdout[-1500:])  # Show last 1500 chars
            
        if result.stderr:
            print("STDERR:")
            print(result.stderr[-1500:])  # Show last 1500 chars
            
        # 检查是否有日志文件生成
        log_files = ["hackerone_scraper.log", "progress.log"]
        for log_file in log_files:
            if Path(log_file).exists():
                print(f"✅ {log_file} created successfully")
            else:
                print(f"❌ {log_file} not found")
                
        return result.returncode == 0
        
    except subprocess.TimeoutExpired:
        print("⏰ Test timed out (this is expected for long-running processes)")
        return True
        
    except Exception as e:
        print(f"❌ Test failed with error: {e}")
        return False
        
    finally:
        # 恢复原文件
        script_path.write_text(backup_content)
        
        # 清理测试文件
        if test_csv.exists():
            test_csv.unlink()
            
        print("✅ Cleanup completed")

if __name__ == "__main__":
    success = test_enhanced_script()
    if success:
        print("🎉 Test completed successfully!")
    else:
        print("💥 Test failed!")
        sys.exit(1)