#!/usr/bin/env python3
import json
import os
import shutil
import zipfile
from pathlib import Path

def main():
    json_dir = Path("json")
    output_base_dir = Path("organized_reports")
    
    # Create base output directory
    output_base_dir.mkdir(exist_ok=True)
    
    # Define weakness categories and their search patterns
    weakness_categories = {
        "Information_Disclosure": "Information Disclosure",
        "XSS": "XSS",  # Will catch any XSS-related weakness
        "Improper_Access_Control_Generic": "Improper Access Control - Generic", 
        "Improper_Authentication_Generic": "Improper Authentication - Generic"
    }
    
    # Create directories for each weakness category
    category_dirs = {}
    for category in weakness_categories.keys():
        category_dir = output_base_dir / category
        category_dir.mkdir(exist_ok=True)
        category_dirs[category] = category_dir
        print(f"Created directory: {category_dir}")
    
    # Process each JSON file
    file_count = {}
    for category in weakness_categories.keys():
        file_count[category] = 0
    
    print("\nProcessing JSON files...")
    
    for json_file in json_dir.glob("*.json"):
        try:
            with open(json_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            weakness = data.get("Weakness", "")
            
            # Check each category
            for category, pattern in weakness_categories.items():
                if pattern in weakness:
                    # Copy the file to the appropriate category directory
                    dest_file = category_dirs[category] / json_file.name
                    shutil.copy2(json_file, dest_file)
                    file_count[category] += 1
                    break
        
        except (json.JSONDecodeError, KeyError, Exception) as e:
            print(f"Error processing {json_file}: {e}")
            continue
    
    # Print statistics
    print("\nFile counts per category:")
    for category, count in file_count.items():
        print(f"  {category}: {count} files")
    
    # Create zip files for each category
    print("\nCreating zip files...")
    for category, category_dir in category_dirs.items():
        if file_count[category] > 0:
            zip_file = output_base_dir / f"{category}.zip"
            with zipfile.ZipFile(zip_file, 'w', zipfile.ZIP_DEFLATED) as zf:
                for json_file in category_dir.glob("*.json"):
                    zf.write(json_file, json_file.name)
            print(f"Created {zip_file} with {file_count[category]} files")
        else:
            print(f"No files found for category {category}, skipping zip creation")
    
    print(f"\nAll organized reports and zip files are in: {output_base_dir.absolute()}")

if __name__ == "__main__":
    main()