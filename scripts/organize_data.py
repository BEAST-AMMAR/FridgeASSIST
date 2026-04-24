#!/usr/bin/env python
# ============================================================================
# scripts/organize_data.py - Organize downloaded dataset into proper structure
# ============================================================================

import os
import shutil
from pathlib import Path
from tqdm import tqdm
import argparse

def organize_kaggle_dataset(source_dir: str, target_dir: str = "./data/processed", 
                           max_images_per_class: int = None):
    """
    Organize Kaggle fruit quality dataset into train/val/test folders.
    
    Expected source structure:
    source_dir/
    ├── Apple/
    │   ├── [Fresh images]
    │   └── [Rotten images]
    ├── Banana/
    │   ├── [Fresh images]
    │   └── [Rotten images]
    └── ...
    
    Creates target structure:
    target_dir/
    ├── fresh/
    │   └── [all fresh images]
    └── rotten/
        └── [all rotten images]
    """
    source_path = Path(source_dir)
    target_path = Path(target_dir)
    
    # Create target directories
    fresh_dir = target_path / "fresh"
    rotten_dir = target_path / "rotten"
    
    fresh_dir.mkdir(parents=True, exist_ok=True)
    rotten_dir.mkdir(parents=True, exist_ok=True)
    
    print(f"Organizing dataset from {source_path}")
    print(f"Target directory: {target_path}")
    
    fresh_count = 0
    rotten_count = 0
    
    # Iterate through fruit folders
    for fruit_folder in source_path.iterdir():
        if not fruit_folder.is_dir():
            continue
        
        print(f"\nProcessing {fruit_folder.name}...")
        
        # Look for fresh/good and rotten/bad subfolders
        # Normalize names to check
        subdirs = {p.name.lower(): p for p in fruit_folder.iterdir() if p.is_dir()}
        
        fresh_candidates = ['fresh', 'good', 'good_quality', 'good quality', 'fresh_fruits', 'fresh fruits']
        rotten_candidates = ['rotten', 'bad', 'bad_quality', 'bad quality', 'rotten_fruits', 'rotten fruits', 'stale']
        
        fresh_subfolder = None
        for name in fresh_candidates:
            if name in subdirs:
                fresh_subfolder = subdirs[name]
                break
                
        rotten_subfolder = None
        for name in rotten_candidates:
            if name in subdirs:
                rotten_subfolder = subdirs[name]
                break
        
        # Process fresh images
        if fresh_subfolder and fresh_subfolder.exists():
            image_files = list(fresh_subfolder.glob("*.jpg")) + \
                         list(fresh_subfolder.glob("*.png")) + \
                         list(fresh_subfolder.glob("*.jpeg"))
            
            if max_images_per_class:
                image_files = image_files[:max_images_per_class]
            
            for image_file in tqdm(image_files, desc=f"Fresh ({fruit_folder.name})"):
                target_file = fresh_dir / f"{fruit_folder.name.lower()}_{image_file.name}"
                try:
                    shutil.copy2(image_file, target_file)
                    fresh_count += 1
                except Exception as e:
                    print(f"Error copying {image_file}: {e}")
        
        # Process rotten images
        if rotten_subfolder and rotten_subfolder.exists():
            image_files = list(rotten_subfolder.glob("*.jpg")) + \
                         list(rotten_subfolder.glob("*.png")) + \
                         list(rotten_subfolder.glob("*.jpeg"))
            
            if max_images_per_class:
                image_files = image_files[:max_images_per_class]
            
            for image_file in tqdm(image_files, desc=f"Rotten ({fruit_folder.name})"):
                target_file = rotten_dir / f"{fruit_folder.name.lower()}_{image_file.name}"
                try:
                    shutil.copy2(image_file, target_file)
                    rotten_count += 1
                except Exception as e:
                    print(f"Error copying {image_file}: {e}")
    
    print("\n" + "="*70)
    print("Dataset Organization Complete!")
    print("="*70)
    print(f"Fresh images: {fresh_count}")
    print(f"Rotten images: {rotten_count}")
    print(f"Total images: {fresh_count + rotten_count}")
    print(f"\nData saved to: {target_path}")
    print("="*70)

def main():
    parser = argparse.ArgumentParser(description='Organize food dataset')
    parser.add_argument('--source', type=str, required=True,
                       help='Source directory with downloaded dataset')
    parser.add_argument('--target', type=str, default='./data/processed',
                       help='Target directory for organized data')
    parser.add_argument('--max-per-class', type=int, default=None,
                       help='Maximum images per class (for testing)')
    
    args = parser.parse_args()
    
    organize_kaggle_dataset(args.source, args.target, args.max_per_class)

if __name__ == '__main__':
    main()
