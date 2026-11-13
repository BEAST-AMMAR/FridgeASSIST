#!/usr/bin/env python
# ============================================================================
# src/utils.py - Utility functions for Fridge Helper project
# ============================================================================

import os
import sys
import json
import logging
import random
from pathlib import Path
from typing import Tuple, List, Dict, Any
import numpy as np
import torch
import torch.nn as nn
from datetime import datetime
from tqdm import tqdm

# ============================================================================
# Logging Setup
# ============================================================================

def setup_logger(name: str, log_dir: str = "logs") -> logging.Logger:
    """
    Setup a logger with console and file handlers.
    
    Args:
        name: Logger name
        log_dir: Directory to save log files
        
    Returns:
        Configured logger object
    """
    Path(log_dir).mkdir(parents=True, exist_ok=True)
    
    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)
    
    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_format = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    console_handler.setFormatter(console_format)
    
    # File handler
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = Path(log_dir) / f"fridge_helper_{timestamp}.log"
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_format = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - [%(filename)s:%(lineno)d] - %(message)s'
    )
    file_handler.setFormatter(file_format)
    
    # Prevent duplicate handlers if setup_logger is called repeatedly
    if not logger.handlers:
        logger.addHandler(console_handler)
        logger.addHandler(file_handler)
    
    return logger

# ============================================================================
# Reproducibility
# ============================================================================

def set_seed(seed: int = 42) -> None:
    """
    Set random seed for reproducibility across all libraries.
    
    Args:
        seed: Random seed value
    """
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False

# ============================================================================
# Device Management
# ============================================================================

def get_device(force_cpu: bool = False) -> torch.device:
    """
    Get the appropriate device (CPU/GPU).
    
    Args:
        force_cpu: Force CPU usage even if GPU available
        
    Returns:
        torch.device object
    """
    if force_cpu or not torch.cuda.is_available():
        device = torch.device("cpu")
        print("Using CPU device")
    else:
        device = torch.device("cuda:0")
        print(f"Using GPU device: {torch.cuda.get_device_name(0)}")
    
    return device

# ============================================================================
# Model Operations
# ============================================================================

def count_parameters(model: nn.Module) -> Dict[str, int]:
    """
    Count trainable and total parameters in a model.
    
    Args:
        model: PyTorch model
        
    Returns:
        Dictionary with parameter counts
    """
    total_params = sum(p.numel() for p in model.parameters())
    trainable_params = sum(p.numel() for p in model.parameters() if p.requires_grad)
    non_trainable_params = total_params - trainable_params
    
    return {
        "total": total_params,
        "trainable": trainable_params,
        "non_trainable": non_trainable_params
    }

def save_model(model: nn.Module, filepath: str, optimizer=None, epoch: int = 0, 
               metrics: Dict = None) -> None:
    """
    Save model checkpoint with metadata.
    
    Args:
        model: PyTorch model to save
        filepath: Path to save the model
        optimizer: Optimizer state (optional)
        epoch: Current epoch (optional)
        metrics: Dictionary of metrics (optional)
    """
    Path(filepath).parent.mkdir(parents=True, exist_ok=True)
    
    checkpoint = {
        'model_state_dict': model.state_dict(),
        'epoch': epoch,
        'metrics': metrics or {},
        'timestamp': datetime.now().isoformat()
    }
    
    if optimizer:
        checkpoint['optimizer_state_dict'] = optimizer.state_dict()
    
    torch.save(checkpoint, filepath)
    print(f"Model saved to {filepath}")

def load_model(model: nn.Module, filepath: str, optimizer=None, device='cpu') -> Dict:
    """
    Load model checkpoint with metadata.
    
    Args:
        model: PyTorch model to load into
        filepath: Path to checkpoint
        optimizer: Optimizer to load state into (optional)
        device: Device to load model to
        
    Returns:
        Dictionary with metadata from checkpoint
    """
    checkpoint = torch.load(filepath, map_location=device)
    model.load_state_dict(checkpoint['model_state_dict'])
    
    if optimizer and 'optimizer_state_dict' in checkpoint:
        optimizer.load_state_dict(checkpoint['optimizer_state_dict'])
    
    print(f"Model loaded from {filepath}")
    return checkpoint

# ============================================================================
# Metrics & Evaluation
# ============================================================================

def calculate_metrics(predictions: np.ndarray, targets: np.ndarray) -> Dict[str, float]:
    """
    Calculate classification metrics.
    
    Args:
        predictions: Predicted labels (1D array)
        targets: True labels (1D array)
        
    Returns:
        Dictionary of metrics
    """
    from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score, confusion_matrix
    
    accuracy = accuracy_score(targets, predictions)
    precision = precision_score(targets, predictions, average='weighted', zero_division=0)
    recall = recall_score(targets, predictions, average='weighted', zero_division=0)
    f1 = f1_score(targets, predictions, average='weighted', zero_division=0)
    cm = confusion_matrix(targets, predictions)
    
    return {
        'accuracy': accuracy,
        'precision': precision,
        'recall': recall,
        'f1_score': f1,
        'confusion_matrix': cm.tolist()
    }

# ============================================================================
# Configuration & JSON Operations
# ============================================================================

def save_config(config: Dict[str, Any], filepath: str) -> None:
    """
    Save configuration to JSON file.
    
    Args:
        config: Configuration dictionary
        filepath: Path to save config
    """
    Path(filepath).parent.mkdir(parents=True, exist_ok=True)
    with open(filepath, 'w') as f:
        json.dump(config, f, indent=4)
    print(f"Config saved to {filepath}")

def load_config(filepath: str) -> Dict[str, Any]:
    """
    Load configuration from JSON file.
    
    Args:
        filepath: Path to config file
        
    Returns:
        Configuration dictionary
    """
    with open(filepath, 'r') as f:
        config = json.load(f)
    print(f"Config loaded from {filepath}")
    return config

# ============================================================================
# Data Operations
# ============================================================================

def create_train_val_test_split(data_dir: str, split_ratios: Tuple[float, float, float] = (0.7, 0.15, 0.15)) -> Dict[str, List[str]]:
    """
    Create train/val/test split for image dataset.
    
    Args:
        data_dir: Directory containing images organized by class
        split_ratios: Tuple of (train_ratio, val_ratio, test_ratio)
        
    Returns:
        Dictionary with split information
    """
    splits = {'train': [], 'val': [], 'test': []}
    data_path = Path(data_dir)
    
    for class_dir in data_path.iterdir():
        if not class_dir.is_dir():
            continue
        
        images = list(class_dir.glob('*.jpg')) + list(class_dir.glob('*.png'))
        random.shuffle(images)
        
        n = len(images)
        train_split = int(n * split_ratios[0])
        val_split = int(n * (split_ratios[0] + split_ratios[1]))
        
        splits['train'].extend(images[:train_split])
        splits['val'].extend(images[train_split:val_split])
        splits['test'].extend(images[val_split:])
    
    print(f"Split created - Train: {len(splits['train'])}, Val: {len(splits['val'])}, Test: {len(splits['test'])}")
    return splits

# ============================================================================
# Visualization Helpers
# ============================================================================

def create_directory_structure(base_path: str, structure: Dict[str, List[str]]) -> None:
    """
    Create complete directory structure.
    
    Args:
        base_path: Base directory path
        structure: Dictionary defining directory structure
    """
    for main_dir, subdirs in structure.items():
        main_path = Path(base_path) / main_dir
        main_path.mkdir(parents=True, exist_ok=True)
        
        for subdir in subdirs:
            (main_path / subdir).mkdir(parents=True, exist_ok=True)

def print_model_summary(model: nn.Module, input_size: Tuple[int, ...]) -> None:
    """
    Print model summary (requires torchsummary).
    
    Args:
        model: PyTorch model
        input_size: Expected input size (channels, height, width)
    """
    try:
        from torchsummary import summary
        summary(model, input_size=input_size)
    except ImportError:
        print("torchsummary not installed. Install with: pip install torchsummary")
        print(f"Model parameters: {count_parameters(model)}")

# ============================================================================
# Error Handling
# ============================================================================

class FridgeHelperException(Exception):
    """Custom exception for Fridge Helper project."""
    pass

def validate_image_path(image_path: str) -> bool:
    """
    Validate if image file exists and is a valid format.
    
    Args:
        image_path: Path to image file
        
    Returns:
        True if valid, raises exception otherwise
    """
    valid_extensions = {'.jpg', '.jpeg', '.png', '.bmp', '.gif'}
    path = Path(image_path)
    
    if not path.exists():
        raise FridgeHelperException(f"Image file not found: {image_path}")
    
    if path.suffix.lower() not in valid_extensions:
        raise FridgeHelperException(f"Invalid image format: {path.suffix}")
    
    return True

# ============================================================================
