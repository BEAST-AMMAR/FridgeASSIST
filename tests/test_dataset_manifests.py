# ============================================================================
# tests/test_dataset_manifests.py - Verification for Manifests & Zero-Copy Pipeline
# ============================================================================

import csv
import json
import sys
from pathlib import Path
import pytest
import torch

ROOT_DIR = Path(__file__).parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.dataset.dataloader import (
    FoodFreshnessDataset,
    create_manifest_dataloaders,
    create_manifest_test_dataloader,
    ProduceClassificationDataset,
    create_produce_dataloaders,
    extract_item_group,
)


def test_d1_manifests_exist_and_no_leakage():
    """Verify D1 manifests exist, contain expected rows, and have 0% group leakage."""
    manifest_dir = Path("data/manifests")
    train_csv = manifest_dir / "d1_train_manifest.csv"
    val_csv = manifest_dir / "d1_val_manifest.csv"
    test_csv = manifest_dir / "d1_test_manifest.csv"

    assert train_csv.exists(), "d1_train_manifest.csv missing"
    assert val_csv.exists(), "d1_val_manifest.csv missing"
    assert test_csv.exists(), "d1_test_manifest.csv missing"

    # Verify 0% group overlap between train and val
    train_groups = set()
    with open(train_csv, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            train_groups.add(row["group"])

    val_groups = set()
    with open(val_csv, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            val_groups.add(row["group"])

    overlap = train_groups.intersection(val_groups)
    assert len(overlap) == 0, f"Rotation/burst leakage detected: {len(overlap)} overlapping groups!"
    assert len(train_groups) > 4000, f"Expected >4000 train groups, got {len(train_groups)}"
    assert len(val_groups) > 700, f"Expected >700 val groups, got {len(val_groups)}"


def test_produce50_manifests_and_classes():
    """Verify 50-Class dataset manifests and class mapping."""
    manifest_dir = Path("data/manifests")
    classes_json = manifest_dir / "produce_50_classes.json"
    train_csv = manifest_dir / "produce50_train_manifest.csv"
    val_csv = manifest_dir / "produce50_val_manifest.csv"
    test_csv = manifest_dir / "produce50_test_manifest.csv"

    assert classes_json.exists(), "produce_50_classes.json missing"
    with open(classes_json, "r", encoding="utf-8") as f:
        cdata = json.load(f)
    assert cdata["num_classes"] == 50
    assert len(cdata["classes"]) == 50

    assert train_csv.exists(), "produce50_train_manifest.csv missing"
    assert val_csv.exists(), "produce50_val_manifest.csv missing"
    assert test_csv.exists(), "produce50_test_manifest.csv missing"


def test_grocerystore_manifests():
    """Verify GroceryStoreDataset manifests and classes."""
    manifest_dir = Path("data/manifests")
    classes_json = manifest_dir / "grocerystore_classes.json"
    train_csv = manifest_dir / "grocerystore_train_manifest.csv"
    val_csv = manifest_dir / "grocerystore_val_manifest.csv"
    test_csv = manifest_dir / "grocerystore_test_manifest.csv"

    assert classes_json.exists(), "grocerystore_classes.json missing"
    with open(classes_json, "r", encoding="utf-8") as f:
        cdata = json.load(f)
    assert cdata["num_fine_classes"] > 0
    assert cdata["num_coarse_classes"] > 0

    assert train_csv.exists()
    assert val_csv.exists()
    assert test_csv.exists()


def test_manifest_dataloaders():
    """Verify DataLoader instantiation from manifest CSVs."""
    train_csv = "data/manifests/d1_train_manifest.csv"
    val_csv = "data/manifests/d1_val_manifest.csv"
    test_csv = "data/manifests/d1_test_manifest.csv"

    train_loader, val_loader = create_manifest_dataloaders(
        train_csv, val_csv, batch_size=4, image_size=128
    )
    test_loader = create_manifest_test_dataloader(
        test_csv, batch_size=4, image_size=128
    )

    imgs, lbls, paths = next(iter(train_loader))
    assert imgs.shape == (4, 3, 128, 128)
    assert lbls.shape == (4,)
    assert len(paths) == 4

    test_imgs, test_lbls, _ = next(iter(test_loader))
    assert test_imgs.shape == (4, 3, 128, 128)
