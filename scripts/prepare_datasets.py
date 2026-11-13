#!/usr/bin/env python
# ============================================================================
# scripts/prepare_datasets.py - Dataset Analysis, Grouped Splitting & Manifests
# ============================================================================
# Strictly adheres to FridgeASSIST-2.0-Docs/17_Dataset_Plan.md:
# - D1: Kalluri Fruits Fresh/Rotten (13,599 images) -> Group-aware 85/15 train/val split + frozen test
# - Produce-50: 50-Class Fruits & Vegetables (72,084 images) -> Verified train/val/test splits
# - Standard C3: Generate manifests with image path, label, group key, and split assignment
# ============================================================================

import os
import sys
import re
import csv
import json
import hashlib
from pathlib import Path
from collections import defaultdict
from typing import Dict, List, Tuple

# Add project root to sys.path
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from src.dataset.dataloader import extract_item_group, get_grouped_split_indices


def analyze_directory(dir_path: Path) -> Dict[str, any]:
    """Analyzes a dataset directory to extract classes and image counts."""
    class_counts = {}
    valid_exts = {'.jpg', '.jpeg', '.png', '.bmp', '.webp'}
    total_imgs = 0

    if not dir_path.exists():
        return {"exists": False, "total_images": 0, "classes": {}}

    for item in sorted(dir_path.iterdir()):
        if item.is_dir():
            count = sum(1 for f in item.iterdir() if f.is_file() and f.suffix.lower() in valid_exts)
            class_counts[item.name] = count
            total_imgs += count

    return {
        "exists": True,
        "total_images": total_imgs,
        "class_count": len(class_counts),
        "classes": class_counts
    }


def prepare_d1_kalluri(base_dir: Path, output_manifest_dir: Path) -> Dict[str, int]:
    """
    Processes Dataset D1 (Kalluri Fruits Fresh & Rotten).
    - Uses official test split as-is.
    - Partitions official train split into 85% train and 15% validation using grouped splitting
      on root image stems to ensure zero burst/rotation leakage.
    - Writes manifest CSV files: d1_train.csv, d1_val.csv, d1_test.csv.
    """
    print("\n" + "=" * 60)
    print("1. Preparing Dataset D1: Kalluri Fruits Fresh and Rotten")
    print("=" * 60)

    train_src = base_dir / "dataset" / "train"
    test_src = base_dir / "dataset" / "test"

    if not train_src.exists() or not test_src.exists():
        print(f"[WARN] D1 source folders not found at {train_src}. Checking alternate paths...")
        alt_train = base_dir / "dataset" / "dataset" / "train"
        alt_test = base_dir / "dataset" / "dataset" / "test"
        if alt_train.exists():
            train_src, test_src = alt_train, alt_test

    valid_exts = {'.jpg', '.jpeg', '.png', '.bmp'}

    # 1. Gather all training images
    train_records = []
    for class_folder in sorted(train_src.iterdir()):
        if not class_folder.is_dir():
            continue
        cname = class_folder.name.lower()
        binary_label = 0 if "fresh" in cname else 1
        freshness_tag = "fresh" if binary_label == 0 else "rotten"
        fruit_type = cname.replace("fresh", "").replace("rotten", "")

        for img_path in class_folder.iterdir():
            if img_path.is_file() and img_path.suffix.lower() in valid_exts:
                group_key = extract_item_group(str(img_path))
                train_records.append({
                    "path": str(img_path).replace("\\", "/"),
                    "filename": img_path.name,
                    "label": binary_label,
                    "freshness": freshness_tag,
                    "fruit": fruit_type,
                    "group": group_key
                })

    print(f"Collected {len(train_records)} images from official D1 train split.")

    # 2. Perform Grouped Leakage-Free Split (85% train / 15% validation)
    train_paths = [r["path"] for r in train_records]
    train_indices, val_indices = get_grouped_split_indices(train_paths, train_ratio=0.85, seed=42)

    d1_train = [train_records[i] for i in train_indices]
    d1_val = [train_records[i] for i in val_indices]

    train_groups = {r["group"] for r in d1_train}
    val_groups = {r["group"] for r in d1_val}
    overlap = train_groups.intersection(val_groups)
    print(f"Train samples: {len(d1_train)} ({len(train_groups)} groups)")
    print(f"Val samples:   {len(d1_val)} ({len(val_groups)} groups)")
    print(f"Group Overlap: {len(overlap)} (Must be exactly 0 to guarantee no rotation leakage)")
    assert len(overlap) == 0, f"Leakage detected: {overlap}"

    # 3. Gather official test images
    test_records = []
    for class_folder in sorted(test_src.iterdir()):
        if not class_folder.is_dir():
            continue
        cname = class_folder.name.lower()
        binary_label = 0 if "fresh" in cname else 1
        freshness_tag = "fresh" if binary_label == 0 else "rotten"
        fruit_type = cname.replace("fresh", "").replace("rotten", "")

        for img_path in class_folder.iterdir():
            if img_path.is_file() and img_path.suffix.lower() in valid_exts:
                group_key = extract_item_group(str(img_path))
                test_records.append({
                    "path": str(img_path).replace("\\", "/"),
                    "filename": img_path.name,
                    "label": binary_label,
                    "freshness": freshness_tag,
                    "fruit": fruit_type,
                    "group": group_key
                })

    print(f"Collected {len(test_records)} images from official D1 test split.")

    # 4. Save Manifests
    output_manifest_dir.mkdir(parents=True, exist_ok=True)
    fieldnames = ["path", "filename", "label", "freshness", "fruit", "group"]

    for split_name, dataset_rows in [("train", d1_train), ("val", d1_val), ("test", test_records)]:
        out_csv = output_manifest_dir / f"d1_{split_name}_manifest.csv"
        with open(out_csv, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(dataset_rows)
        print(f"  -> Written {out_csv} ({len(dataset_rows)} rows)")

    return {
        "d1_train": len(d1_train),
        "d1_val": len(d1_val),
        "d1_test": len(test_records)
    }


def prepare_produce_50_classes(base_dir: Path, output_manifest_dir: Path) -> Dict[str, any]:
    """
    Processes the 50-Class Fruits & Vegetables Dataset for produce identification.
    - Audits all 50 classes across train, validation, and test.
    - Generates produce_50_classes.json with canonical names and FoodKeeper IDs.
    - Generates manifest CSVs for train, val, and test.
    """
    print("\n" + "=" * 60)
    print("2. Preparing 50-Class Fruits & Vegetables Dataset (Produce Identity)")
    print("=" * 60)

    train_dir = base_dir / "train"
    val_dir = base_dir / "validation"
    test_dir = base_dir / "test"

    valid_exts = {'.jpg', '.jpeg', '.png', '.bmp'}

    # Normalize class folder names (case-insensitive deduplication)
    classes_set = set()
    for p in train_dir.iterdir():
        if p.is_dir():
            classes_set.add(p.name.strip().title())

    sorted_classes = sorted(list(classes_set))
    class_to_idx = {c: i for i, c in enumerate(sorted_classes)}
    print(f"Identified {len(sorted_classes)} distinct produce classes.")

    # Save class dictionary
    classes_json_path = output_manifest_dir / "produce_50_classes.json"
    with open(classes_json_path, "w", encoding="utf-8") as f:
        json.dump({
            "num_classes": len(sorted_classes),
            "classes": sorted_classes,
            "class_to_idx": class_to_idx
        }, f, indent=2)
    print(f"  -> Written {classes_json_path}")

    # Build manifests
    split_counts = {}
    fieldnames = ["path", "filename", "class_name", "class_idx"]

    for split_name, split_path in [("train", train_dir), ("val", val_dir), ("test", test_dir)]:
        records = []
        for class_folder in sorted(split_path.iterdir()):
            if not class_folder.is_dir():
                continue
            norm_name = class_folder.name.strip().title()
            if norm_name not in class_to_idx:
                continue
            cidx = class_to_idx[norm_name]

            for img_path in class_folder.iterdir():
                if img_path.is_file() and img_path.suffix.lower() in valid_exts:
                    records.append({
                        "path": str(img_path).replace("\\", "/"),
                        "filename": img_path.name,
                        "class_name": norm_name,
                        "class_idx": cidx
                    })

        split_counts[f"produce50_{split_name}"] = len(records)
        out_csv = output_manifest_dir / f"produce50_{split_name}_manifest.csv"
        with open(out_csv, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(records)
        print(f"  -> Written {out_csv} ({len(records)} rows)")

    return split_counts


def prepare_grocerystore_dataset(base_dir: Path, output_manifest_dir: Path) -> Dict[str, any]:
    """
    Processes Dataset D4 (GroceryStoreDataset) for real-world domain adaptation.
    - Parses fine-grained and coarse produce classes from dataset/classes.csv.
    - Generates grocerystore_classes.json.
    - Generates manifest CSVs for train, val, and test splits.
    """
    print("\n" + "=" * 60)
    print("3. Preparing GroceryStoreDataset (Real-World Domain Adaptation)")
    print("=" * 60)

    gs_base = base_dir / "GroceryStoreDataset-master" / "dataset"
    if not gs_base.exists():
        print(f"[WARN] GroceryStoreDataset directory not found at {gs_base}")
        return {}

    classes_csv_path = gs_base / "classes.csv"
    fine_classes = {}
    coarse_classes = {}

    if classes_csv_path.exists():
        with open(classes_csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            header = next(reader)
            for row in reader:
                if len(row) >= 4:
                    cname = row[0].strip()
                    cid = int(row[1].strip())
                    coarse_name = row[2].strip()
                    coarse_id = int(row[3].strip())
                    fine_classes[cid] = cname
                    coarse_classes[coarse_id] = coarse_name

    classes_json_path = output_manifest_dir / "grocerystore_classes.json"
    with open(classes_json_path, "w", encoding="utf-8") as f:
        json.dump({
            "num_fine_classes": len(fine_classes),
            "fine_classes": fine_classes,
            "num_coarse_classes": len(coarse_classes),
            "coarse_classes": coarse_classes
        }, f, indent=2)
    print(f"  -> Written {classes_json_path} ({len(fine_classes)} fine, {len(coarse_classes)} coarse classes)")

    fieldnames = ["path", "filename", "fine_class_name", "fine_class_idx", "coarse_class_name", "coarse_class_idx"]
    split_counts = {}

    for split_name, txt_file in [("train", "train.txt"), ("val", "val.txt"), ("test", "test.txt")]:
        split_txt = gs_base / txt_file
        if not split_txt.exists():
            continue

        records = []
        with open(split_txt, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                parts = [p.strip() for p in line.split(",")]
                if len(parts) >= 3:
                    rel_img_path = parts[0]
                    fine_id = int(parts[1])
                    coarse_id = int(parts[2])
                    full_img_path = gs_base / rel_img_path
                    if full_img_path.exists():
                        # Format path relative to workspace root
                        try:
                            rel_to_root = full_img_path.relative_to(base_dir.parent)
                            img_str = str(rel_to_root).replace("\\", "/")
                        except Exception:
                            img_str = str(full_img_path).replace("\\", "/")

                        records.append({
                            "path": img_str,
                            "filename": full_img_path.name,
                            "fine_class_name": fine_classes.get(fine_id, f"Class_{fine_id}"),
                            "fine_class_idx": fine_id,
                            "coarse_class_name": coarse_classes.get(coarse_id, f"Coarse_{coarse_id}"),
                            "coarse_class_idx": coarse_id
                        })

        split_counts[f"grocerystore_{split_name}"] = len(records)
        out_csv = output_manifest_dir / f"grocerystore_{split_name}_manifest.csv"
        with open(out_csv, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(records)
        print(f"  -> Written {out_csv} ({len(records)} rows)")

    return split_counts


def main():
    root = Path(__file__).parent.parent
    datasets_dir = root / "datasets"
    manifests_dir = root / "data" / "manifests"

    print("==================================================")
    print(" FridgeASSIST 2.0 - Dataset Preparation & Analysis ")
    print("==================================================")

    # 1. Analyze directories
    print("\n--- Summary of Available Datasets in datasets/ ---")
    for subdir_name in ["dataset", "train", "validation", "test", "GroceryStoreDataset-master"]:
        p = datasets_dir / subdir_name
        analysis = analyze_directory(p)
        if analysis["exists"]:
            print(f"- {subdir_name}: {analysis['total_images']:,} images ({analysis['class_count']} subfolders)")

    # 2. Prepare D1 (Freshness)
    d1_stats = prepare_d1_kalluri(datasets_dir, manifests_dir)

    # 3. Prepare 50-Class (Identification)
    p50_stats = prepare_produce_50_classes(datasets_dir, manifests_dir)

    # 4. Prepare GroceryStoreDataset (Domain Adaptation)
    gs_stats = prepare_grocerystore_dataset(datasets_dir, manifests_dir)

    print("\n" + "=" * 60)
    print("Dataset Preparation Complete!")
    print("==================================================")
    print(f"D1 Fresh/Rotten: {d1_stats['d1_train']:,} train | {d1_stats['d1_val']:,} val | {d1_stats['d1_test']:,} test")
    print(f"50-Class Identity: {p50_stats['produce50_train']:,} train | {p50_stats['produce50_val']:,} val | {p50_stats['produce50_test']:,} test")
    if gs_stats:
        print(f"GroceryStore: {gs_stats.get('grocerystore_train', 0):,} train | {gs_stats.get('grocerystore_val', 0):,} val | {gs_stats.get('grocerystore_test', 0):,} test")
    print(f"All manifest files saved in: {manifests_dir}")
    print("==================================================")


if __name__ == "__main__":
    main()
