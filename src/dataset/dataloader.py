#!/usr/bin/env python
# ============================================================================
# src/dataset/dataloader.py - Custom Dataset and DataLoader for Food Images
# ============================================================================

import os
import torch
import numpy as np
from pathlib import Path
from typing import Tuple, List, Dict, Optional
from PIL import Image
import torchvision.transforms as transforms
from torch.utils.data import Dataset, DataLoader, random_split
import json
import csv

# ============================================================================
# Custom Dataset Class
# ============================================================================

class FoodFreshnessDataset(Dataset):
    """
    Custom PyTorch Dataset for food freshness images.
    
    Expects data in structure:
    data/processed/
    ├── fresh/
    │   ├── apple1.jpg
    │   ├── apple2.jpg
    │   └── ...
    └── rotten/
        ├── apple_rotten1.jpg
        ├── apple_rotten2.jpg
        └── ...
    
    Attributes:
        image_paths: List of paths to images
        labels: List of corresponding labels (0=Fresh, 1=Rotten)
        class_names: List of class names
        transform: PyTorch transforms to apply
    """
    
    def __init__(
        self,
        data_dir: Optional[str] = None,
        transform: Optional[transforms.Compose] = None,
        class_names: List[str] = None,
        image_extensions: Tuple[str, ...] = ('.jpg', '.jpeg', '.png', '.JPG', '.PNG'),
        manifest_path: Optional[str] = None
    ):
        """
        Initialize the dataset.
        
        Args:
            data_dir: Path to data directory containing class folders (optional if manifest_path given)
            transform: PyTorch transforms to apply to images
            class_names: List of class folder names
            image_extensions: Tuple of valid image extensions
            manifest_path: Path to manifest CSV file (Standard C3 zero-copy pipeline)
        """
        self.data_dir = Path(data_dir) if data_dir else None
        self.manifest_path = Path(manifest_path) if manifest_path else None
        self.transform = transform
        self.image_extensions = image_extensions
        
        # Default class names if not provided
        if class_names is None:
            class_names = ['fresh', 'rotten']
        self.class_names = class_names
        
        # Create mapping from class name to index
        self.class_to_idx = {cls_name: i for i, cls_name in enumerate(class_names)}
        
        # Load image paths and labels
        self.image_paths = []
        self.labels = []
        
        if self.manifest_path:
            self._load_from_manifest()
        elif self.data_dir:
            self._load_data()
        else:
            raise ValueError("Either data_dir or manifest_path must be provided")
        
        if len(self.image_paths) == 0:
            target = self.manifest_path or self.data_dir
            raise ValueError(f"No valid images found in {target}")

    def _load_from_manifest(self) -> None:
        """Load image paths and labels directly from manifest CSV (Standard C3)."""
        if not self.manifest_path.exists():
            raise FileNotFoundError(f"Manifest file not found: {self.manifest_path}")

        root_dir = Path(__file__).resolve().parent.parent.parent
        with open(self.manifest_path, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                img_path = Path(row['path'])
                if not img_path.is_absolute():
                    resolved = (root_dir / img_path).resolve()
                    if resolved.exists():
                        img_path = resolved
                    else:
                        cand = (self.manifest_path.parent / img_path).resolve()
                        if cand.exists():
                            img_path = cand

                if 'label' in row and row['label'] != '':
                    try:
                        lbl = int(row['label'])
                    except ValueError:
                        lbl = 0 if 'fresh' in row['label'].lower() else 1
                elif 'class_idx' in row and row['class_idx'] != '':
                    lbl = int(row['class_idx'])
                elif 'freshness' in row:
                    lbl = 0 if 'fresh' in row['freshness'].lower() else 1
                else:
                    lbl = 0

                self.image_paths.append(str(img_path))
                self.labels.append(lbl)

        print(f"Loaded {len(self.image_paths)} images from manifest {self.manifest_path.name}")
    
    def __len__(self) -> int:
        """Return the total number of images."""
        return len(self.image_paths)
    
    def __getitem__(self, idx: int) -> Tuple[torch.Tensor, int, str]:
        """
        Get a single item from the dataset.
        
        Args:
            idx: Index of the item
            
        Returns:
            Tuple of (image_tensor, label, image_path)
        """
        image_path = self.image_paths[idx]
        label = self.labels[idx]
        
        # Load image
        try:
            image = Image.open(image_path).convert('RGB')
        except Exception as e:
            print(f"Error loading image {image_path}: {e}")
            # Return a black image as fallback
            image = Image.new('RGB', (224, 224), color=(0, 0, 0))
        
        # Apply transforms
        if self.transform:
            image = self.transform(image)
        
        return image, label, image_path
    
    def get_class_distribution(self) -> Dict[str, int]:
        """Get the distribution of samples across classes."""
        distribution = {}
        for class_name, class_idx in self.class_to_idx.items():
            count = sum(1 for label in self.labels if label == class_idx)
            distribution[class_name] = count
        return distribution

# ============================================================================
# Data Transformations
# ============================================================================

import re
from collections import defaultdict
import random

def extract_item_group(image_path: str) -> str:
    """
    Extract canonical root item identifier from image path to prevent data leakage.
    Strips prefix and suffix augmentation tokens, rotation tags, burst frames, and crop indices.
    
    Examples:
        'rotated_by_15_Screen Shot 2018-06-08 at 4.59.36 PM.png' -> 'screen shot 2018-06-08 at 4.59.36 pm'
        'apple_01_aug2.jpg' -> 'apple_01'
        'rotten_banana_frame04.png' -> 'rotten_banana'
        'fresh_apple_v1.jpg' -> 'fresh_apple'
    """
    stem = Path(image_path).stem
    # Strip prefix rotation/burst/augmentation tokens (e.g. rotated_by_15_, aug_)
    stem = re.sub(r'^(rotated_by_\d+_|aug_|frame_\d+_)+', '', stem, flags=re.IGNORECASE)
    # Strip suffix augmentation/frame tokens
    stem = re.sub(r'(_(aug|rot|flip|frame|v|crop|copy|var)\d*)+$', '', stem, flags=re.IGNORECASE)
    return stem.strip().lower()

def get_grouped_split_indices(
    image_paths: List[str],
    train_ratio: float = 0.8,
    seed: int = 42
) -> Tuple[List[int], List[int]]:
    """
    Partition dataset indices into train and validation sets based on item groups.
    Guarantees 0% group leakage between partitions (FA-10).
    """
    group_to_indices = defaultdict(list)
    for idx, path in enumerate(image_paths):
        group = extract_item_group(path)
        group_to_indices[group].append(idx)
        
    unique_groups = sorted(list(group_to_indices.keys()))
    rng = random.Random(seed)
    rng.shuffle(unique_groups)
    
    total_samples = len(image_paths)
    target_train_count = int(total_samples * train_ratio)
    
    train_indices: List[int] = []
    val_indices: List[int] = []
    
    current_train_count = 0
    for group in unique_groups:
        indices = group_to_indices[group]
        if current_train_count < target_train_count or len(train_indices) == 0:
            train_indices.extend(indices)
            current_train_count += len(indices)
        else:
            val_indices.extend(indices)
            
    # Handle single group edge case gracefully
    if len(val_indices) == 0 and len(unique_groups) > 1:
        last_group = unique_groups[-1]
        val_indices = group_to_indices[last_group]
        train_indices = [i for i in train_indices if i not in set(val_indices)]
        
    return train_indices, val_indices

def get_train_transforms(image_size: int = 224) -> transforms.Compose:
    """
    Get data augmentation transforms for training.
    Augmentations are applied strictly to training data.
    """
    return transforms.Compose([
        transforms.Resize((image_size, image_size)),
        transforms.RandomHorizontalFlip(p=0.5),
        transforms.RandomRotation(degrees=15),
        transforms.ColorJitter(brightness=0.1, contrast=0.1),
        transforms.ToTensor(),
        transforms.Normalize(
            mean=[0.485, 0.456, 0.406],
            std=[0.229, 0.224, 0.225]
        )
    ])

def get_val_test_transforms(image_size: int = 224) -> transforms.Compose:
    """
    Get transforms for validation and testing (no augmentation).
    
    Args:
        image_size: Size to resize images to
        
    Returns:
        Composed transforms
    """
    return transforms.Compose([
        transforms.Resize((image_size, image_size)),
        transforms.ToTensor(),
        transforms.Normalize(
            mean=[0.485, 0.456, 0.406],
            std=[0.229, 0.224, 0.225]
        )
    ])

# ============================================================================
# DataLoader Creation
# ============================================================================

class TransformedSubset(Dataset):
    """Wraps dataset indices to apply distinct transforms without mutating shared parent."""
    def __init__(self, base_dataset: FoodFreshnessDataset, indices: List[int], transform=None):
        self.base_dataset = base_dataset
        self.indices = indices
        self.transform = transform

    def __getitem__(self, idx: int) -> Tuple[torch.Tensor, int, str]:
        actual_idx = self.indices[idx]
        image_path = self.base_dataset.image_paths[actual_idx]
        label = self.base_dataset.labels[actual_idx]
        try:
            image = Image.open(image_path).convert('RGB')
        except Exception:
            image = Image.new('RGB', (224, 224), color=(0, 0, 0))
        if self.transform:
            image = self.transform(image)
        return image, label, image_path

    def __len__(self) -> int:
        return len(self.indices)

def create_dataloaders(
    data_dir: str,
    batch_size: int = 32,
    image_size: int = 224,
    num_workers: int = 0,
    pin_memory: bool = True,
    class_names: List[str] = None,
    grouped_split: bool = True
) -> Tuple[DataLoader, DataLoader]:
    """
    Create training and validation dataloaders with distinct, non-leaking transforms.
    By default, uses grouped_split=True to prevent cross-partition item leakage.
    """
    # Get transforms
    train_transform = get_train_transforms(image_size)
    val_transform = get_val_test_transforms(image_size)
    
    # Create dataset
    dataset = FoodFreshnessDataset(
        data_dir=data_dir,
        transform=None,
        class_names=class_names
    )
    
    total_len = len(dataset)
    if grouped_split:
        train_indices, val_indices = get_grouped_split_indices(
            dataset.image_paths, train_ratio=0.8, seed=42
        )
    else:
        indices = torch.randperm(total_len, generator=torch.Generator().manual_seed(42)).tolist()
        train_size = int(0.8 * total_len)
        train_indices = indices[:train_size]
        val_indices = indices[train_size:]
    
    train_dataset = TransformedSubset(dataset, train_indices, transform=train_transform)
    val_dataset = TransformedSubset(dataset, val_indices, transform=val_transform)
    
    # Create dataloaders
    train_loader = DataLoader(
        train_dataset,
        batch_size=batch_size,
        shuffle=True,
        num_workers=num_workers,
        pin_memory=pin_memory,
        drop_last=False
    )
    
    val_loader = DataLoader(
        val_dataset,
        batch_size=batch_size,
        shuffle=False,
        num_workers=num_workers,
        pin_memory=pin_memory,
        drop_last=False
    )
    
    print(f"Train samples: {len(train_dataset)}, Validation samples: {len(val_dataset)}")
    
    return train_loader, val_loader

def create_test_dataloader(
    data_dir: str,
    batch_size: int = 32,
    image_size: int = 224,
    num_workers: int = 0,
    pin_memory: bool = True,
    class_names: List[str] = None
) -> DataLoader:
    """
    Create test dataloader.
    
    Args:
        data_dir: Path to test data directory
        batch_size: Batch size for loading
        image_size: Size to resize images to
        num_workers: Number of workers for data loading
        pin_memory: Pin memory for faster data transfer to GPU
        class_names: List of class names
        
    Returns:
        Test dataloader
    """
    val_transform = get_val_test_transforms(image_size)
    
    dataset = FoodFreshnessDataset(
        data_dir=data_dir,
        transform=val_transform,
        class_names=class_names
    )
    
    dataloader = DataLoader(
        dataset,
        batch_size=batch_size,
        shuffle=False,
        num_workers=num_workers,
        pin_memory=pin_memory,
        drop_last=False
    )
    
    print(f"Test samples: {len(dataset)}")
    
    return dataloader


def create_manifest_dataloaders(
    train_manifest: str,
    val_manifest: str,
    batch_size: int = 32,
    image_size: int = 224,
    num_workers: int = 0,
    pin_memory: bool = False
) -> Tuple[DataLoader, DataLoader]:
    """
    Create training and validation dataloaders directly from manifest CSVs.
    Guarantees zero-copy loading with pre-partitioned, leakage-free splits.
    """
    train_transform = get_train_transforms(image_size)
    val_transform = get_val_test_transforms(image_size)

    train_dataset = FoodFreshnessDataset(manifest_path=train_manifest, transform=train_transform)
    val_dataset = FoodFreshnessDataset(manifest_path=val_manifest, transform=val_transform)

    train_loader = DataLoader(
        train_dataset,
        batch_size=batch_size,
        shuffle=True,
        num_workers=num_workers,
        pin_memory=pin_memory,
        drop_last=False
    )
    val_loader = DataLoader(
        val_dataset,
        batch_size=batch_size,
        shuffle=False,
        num_workers=num_workers,
        pin_memory=pin_memory,
        drop_last=False
    )

    print(f"Train samples (from manifest): {len(train_dataset)}, Validation samples: {len(val_dataset)}")
    return train_loader, val_loader


def create_manifest_test_dataloader(
    test_manifest: str,
    batch_size: int = 32,
    image_size: int = 224,
    num_workers: int = 0,
    pin_memory: bool = False
) -> DataLoader:
    """Create test dataloader directly from test manifest CSV."""
    val_transform = get_val_test_transforms(image_size)
    test_dataset = FoodFreshnessDataset(manifest_path=test_manifest, transform=val_transform)
    return DataLoader(
        test_dataset,
        batch_size=batch_size,
        shuffle=False,
        num_workers=num_workers,
        pin_memory=pin_memory,
        drop_last=False
    )


# ============================================================================
# Produce Classification Dataset & Dataloaders (50-Class / GroceryStore)
# ============================================================================

class ProduceClassificationDataset(Dataset):
    """
    PyTorch Dataset for multi-class produce identity classification (50 classes, GroceryStore, etc.).
    Loads directly from manifest CSVs.
    """
    def __init__(
        self,
        manifest_path: str,
        transform: Optional[transforms.Compose] = None,
        class_col: str = "class_idx",
        name_col: str = "class_name"
    ):
        self.manifest_path = Path(manifest_path)
        self.transform = transform
        self.class_col = class_col
        self.name_col = name_col
        self.image_paths = []
        self.labels = []
        self.class_names = []
        self._load_manifest()

    def _load_manifest(self):
        if not self.manifest_path.exists():
            raise FileNotFoundError(f"Manifest not found: {self.manifest_path}")

        root_dir = Path(__file__).resolve().parent.parent.parent
        label_to_name = {}
        with open(self.manifest_path, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                img_path = Path(row['path'])
                if not img_path.is_absolute():
                    resolved = (root_dir / img_path).resolve()
                    if resolved.exists():
                        img_path = resolved

                label = int(row.get(self.class_col, row.get('label', 0)))
                name = row.get(self.name_col, f"Class_{label}")
                label_to_name[label] = name

                self.image_paths.append(str(img_path))
                self.labels.append(label)

        sorted_labels = sorted(list(label_to_name.keys()))
        self.class_names = [label_to_name[l] for l in sorted_labels]
        print(f"Loaded {len(self.image_paths)} produce items across {len(self.class_names)} classes from {self.manifest_path.name}")

    def __len__(self) -> int:
        return len(self.image_paths)

    def __getitem__(self, idx: int) -> Tuple[torch.Tensor, int, str]:
        image_path = self.image_paths[idx]
        label = self.labels[idx]
        try:
            image = Image.open(image_path).convert('RGB')
        except Exception:
            image = Image.new('RGB', (224, 224), color=(0, 0, 0))
        if self.transform:
            image = self.transform(image)
        return image, label, image_path


def create_produce_dataloaders(
    train_manifest: str,
    val_manifest: str,
    batch_size: int = 32,
    image_size: int = 224,
    num_workers: int = 0,
    pin_memory: bool = False,
    class_col: str = "class_idx",
    name_col: str = "class_name"
) -> Tuple[DataLoader, DataLoader]:
    """Create produce classification dataloaders from manifests."""
    train_transform = get_train_transforms(image_size)
    val_transform = get_val_test_transforms(image_size)

    train_dataset = ProduceClassificationDataset(
        train_manifest, transform=train_transform, class_col=class_col, name_col=name_col
    )
    val_dataset = ProduceClassificationDataset(
        val_manifest, transform=val_transform, class_col=class_col, name_col=name_col
    )

    train_loader = DataLoader(
        train_dataset,
        batch_size=batch_size,
        shuffle=True,
        num_workers=num_workers,
        pin_memory=pin_memory,
        drop_last=False
    )
    val_loader = DataLoader(
        val_dataset,
        batch_size=batch_size,
        shuffle=False,
        num_workers=num_workers,
        pin_memory=pin_memory,
        drop_last=False
    )
    return train_loader, val_loader


def create_produce_test_dataloader(
    test_manifest: str,
    batch_size: int = 64,
    image_size: int = 224,
    num_workers: int = 0,
    pin_memory: bool = False,
    class_col: str = "class_idx",
    name_col: str = "class_name"
) -> DataLoader:
    """Create produce classification test dataloader from manifest."""
    test_transform = get_val_test_transforms(image_size)
    test_dataset = ProduceClassificationDataset(
        test_manifest,
        transform=test_transform,
        class_col=class_col,
        name_col=name_col
    )
    return DataLoader(
        test_dataset,
        batch_size=batch_size,
        shuffle=False,
        num_workers=num_workers,
        pin_memory=pin_memory,
        drop_last=False
    )

# ============================================================================
# Data Download Helper (for Kaggle dataset)
# ============================================================================

def download_kaggle_dataset(dataset_name: str, download_path: str = "./data/raw") -> None:
    """
    Download dataset from Kaggle using kaggle API.
    
    Requires:
    1. Install: pip install kaggle
    2. Set up API credentials: https://github.com/Kaggle/kaggle-api
    
    Args:
        dataset_name: Kaggle dataset identifier (e.g., "zlatan599/fruitquality1")
        download_path: Path to download dataset to
    """
    try:
        from kaggle.api.kaggle_api_extended import KaggleApi
        
        api = KaggleApi()
        api.authenticate()
        
        print(f"Downloading dataset: {dataset_name}")
        api.dataset_download_files(dataset_name, path=download_path, unzip=True)
        print(f"Dataset downloaded to: {download_path}")
        
    except ImportError:
        print("Kaggle API not installed. Install with: pip install kaggle")
        print("Then set up credentials as per: https://github.com/Kaggle/kaggle-api")
    except Exception as e:
        print(f"Error downloading dataset: {e}")

# ============================================================================
