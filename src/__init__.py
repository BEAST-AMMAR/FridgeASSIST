#!/usr/bin/env python
# ============================================================================
# src/__init__.py - Fridge Helper package initialization
# ============================================================================

__version__ = "1.0.0"
__author__ = "Your Name"
__description__ = "Food Freshness Detection using Computer Vision"

from .models.cnn_model import FreshnessCNN, ResNetFreshness, create_model
from .dataset.dataloader import (
    FoodFreshnessDataset,
    create_dataloaders,
    create_test_dataloader,
    get_train_transforms,
    get_val_test_transforms
)
from .utils import (
    setup_logger,
    set_seed,
    get_device,
    count_parameters,
    save_model,
    load_model,
    calculate_metrics,
    save_config,
    load_config
)

__all__ = [
    'FreshnessCNN',
    'ResNetFreshness',
    'create_model',
    'FoodFreshnessDataset',
    'create_dataloaders',
    'create_test_dataloader',
    'get_train_transforms',
    'get_val_test_transforms',
    'setup_logger',
    'set_seed',
    'get_device',
    'count_parameters',
    'save_model',
    'load_model',
    'calculate_metrics',
    'save_config',
    'load_config'
]
