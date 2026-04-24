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
        data_dir: str,
        transform: Optional[transforms.Compose] = None,
        class_names: List[str] = None,
        image_extensions: Tuple[str, ...] = ('.jpg', '.jpeg', '.png', '.JPG', '.PNG')
    ):
        """
        Initialize the dataset.
        
        Args:
            data_dir: Path to the data directory containing class folders
            transform: PyTorch transforms to apply to images
            class_names: List of class folder names
            image_extensions: Tuple of valid image extensions
        """
        self.data_dir = Path(data_dir)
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
        self._load_data()
        
        if len(self.image_paths) == 0:
            raise ValueError(f"No images found in {data_dir}")
    
    def _load_data(self) -> None:
        """Load image paths and corresponding labels."""
        for class_name, class_idx in self.class_to_idx.items():
            class_dir = self.data_dir / class_name
            
            if not class_dir.exists():
                print(f"Warning: Class directory not found: {class_dir}")
                continue
            
            # Find all images in the class directory
            for ext in self.image_extensions:
                image_files = class_dir.glob(f'*{ext}')
                for image_file in image_files:
                    self.image_paths.append(str(image_file))
                    self.labels.append(class_idx)
        
        print(f"Loaded {len(self.image_paths)} images from {len(self.class_names)} classes")
        for class_name, class_idx in self.class_to_idx.items():
            count = sum(1 for label in self.labels if label == class_idx)
            print(f"  {class_name}: {count} images")
    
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

def get_train_transforms(image_size: int = 224) -> transforms.Compose:
    """
    Get data augmentation transforms for training.
    
    Args:
        image_size: Size to resize images to
        
    Returns:
        Composed transforms
    """
    return transforms.Compose([
        transforms.Resize((image_size, image_size)),
        transforms.RandomHorizontalFlip(p=0.5),
        transforms.RandomVerticalFlip(p=0.3),
        transforms.RandomRotation(degrees=15),
        transforms.ColorJitter(brightness=0.2, contrast=0.2, saturation=0.2),
        transforms.RandomAffine(degrees=0, translate=(0.1, 0.1)),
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

def create_dataloaders(
    data_dir: str,
    batch_size: int = 32,
    image_size: int = 224,
    num_workers: int = 0,
    pin_memory: bool = True,
    class_names: List[str] = None
) -> Tuple[DataLoader, DataLoader]:
    """
    Create training and validation dataloaders.
    
    Args:
        data_dir: Path to data directory
        batch_size: Batch size for loading
        image_size: Size to resize images to
        num_workers: Number of workers for data loading
        pin_memory: Pin memory for faster data transfer to GPU
        class_names: List of class names
        
    Returns:
        Tuple of (train_dataloader, val_dataloader)
    """
    # Get transforms
    train_transform = get_train_transforms(image_size)
    val_transform = get_val_test_transforms(image_size)
    
    # Create dataset
    dataset = FoodFreshnessDataset(
        data_dir=data_dir,
        transform=None,  # Will be applied in DataLoader
        class_names=class_names
    )
    
    # Split into train and validation (80-20)
    train_size = int(0.8 * len(dataset))
    val_size = len(dataset) - train_size
    train_dataset, val_dataset = random_split(
        dataset,
        [train_size, val_size],
        generator=torch.Generator().manual_seed(42)
    )
    
    # Apply transforms to datasets
    train_dataset.dataset.transform = train_transform
    val_dataset.dataset.transform = val_transform
    
    # Create dataloaders
    train_loader = DataLoader(
        train_dataset,
        batch_size=batch_size,
        shuffle=True,
        num_workers=num_workers,
        pin_memory=pin_memory,
        drop_last=True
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
