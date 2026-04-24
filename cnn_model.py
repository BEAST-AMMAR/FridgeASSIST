#!/usr/bin/env python
# ============================================================================
# src/models/cnn_model.py - CNN Architecture for Food Freshness Classification
# ============================================================================

import torch
import torch.nn as nn
import torch.nn.functional as F
from typing import Tuple, List

# ============================================================================
# Custom CNN Model for Food Freshness Detection
# ============================================================================

class FreshnessCNN(nn.Module):
    """
    Lightweight CNN for binary classification: Fresh vs Rotten fruit.
    
    Architecture:
    - 3 Convolutional blocks with batch normalization and dropout
    - 2 Fully connected layers with dropout
    - Input: 224×224×3 RGB images
    - Output: 2 classes (Fresh, Rotten)
    
    Parameters:
        num_classes: Number of output classes (default: 2 for Fresh/Rotten)
        dropout_rate: Dropout probability (default: 0.5)
    """
    
    def __init__(self, num_classes: int = 2, dropout_rate: float = 0.5):
        super(FreshnessCNN, self).__init__()
        self.num_classes = num_classes
        self.dropout_rate = dropout_rate
        
        # Input: (batch_size, 3, 224, 224)
        
        # Block 1: Conv -> BatchNorm -> ReLU -> MaxPool
        self.conv1 = nn.Conv2d(3, 32, kernel_size=3, stride=1, padding=1)
        self.bn1 = nn.BatchNorm2d(32)
        self.pool1 = nn.MaxPool2d(kernel_size=2, stride=2)  # (batch, 32, 112, 112)
        self.dropout1 = nn.Dropout2d(dropout_rate)
        
        # Block 2: Conv -> BatchNorm -> ReLU -> MaxPool
        self.conv2 = nn.Conv2d(32, 64, kernel_size=3, stride=1, padding=1)
        self.bn2 = nn.BatchNorm2d(64)
        self.pool2 = nn.MaxPool2d(kernel_size=2, stride=2)  # (batch, 64, 56, 56)
        self.dropout2 = nn.Dropout2d(dropout_rate)
        
        # Block 3: Conv -> BatchNorm -> ReLU -> MaxPool
        self.conv3 = nn.Conv2d(64, 128, kernel_size=3, stride=1, padding=1)
        self.bn3 = nn.BatchNorm2d(128)
        self.pool3 = nn.MaxPool2d(kernel_size=2, stride=2)  # (batch, 128, 28, 28)
        self.dropout3 = nn.Dropout2d(dropout_rate)
        
        # Block 4: Conv -> BatchNorm -> ReLU -> MaxPool
        self.conv4 = nn.Conv2d(128, 256, kernel_size=3, stride=1, padding=1)
        self.bn4 = nn.BatchNorm2d(256)
        self.pool4 = nn.MaxPool2d(kernel_size=2, stride=2)  # (batch, 256, 14, 14)
        self.dropout4 = nn.Dropout2d(dropout_rate)
        
        # Fully connected layers
        # Flattened size: 256 * 14 * 14 = 50176
        self.fc1 = nn.Linear(256 * 14 * 14, 512)
        self.fc1_dropout = nn.Dropout(dropout_rate)
        
        self.fc2 = nn.Linear(512, 256)
        self.fc2_dropout = nn.Dropout(dropout_rate)
        
        self.fc3 = nn.Linear(256, num_classes)
        
        # Initialize weights
        self._initialize_weights()
    
    def _initialize_weights(self):
        """Initialize weights using Kaiming normal initialization."""
        for m in self.modules():
            if isinstance(m, nn.Conv2d):
                nn.init.kaiming_normal_(m.weight, mode='fan_out', nonlinearity='relu')
                if m.bias is not None:
                    nn.init.constant_(m.bias, 0)
            elif isinstance(m, nn.BatchNorm2d):
                nn.init.constant_(m.weight, 1)
                nn.init.constant_(m.bias, 0)
            elif isinstance(m, nn.Linear):
                nn.init.normal_(m.weight, 0, 0.01)
                if m.bias is not None:
                    nn.init.constant_(m.bias, 0)
    
    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """
        Forward pass through the network.
        
        Args:
            x: Input tensor of shape (batch_size, 3, 224, 224)
            
        Returns:
            Output tensor of shape (batch_size, num_classes)
        """
        # Block 1
        x = self.conv1(x)
        x = self.bn1(x)
        x = F.relu(x)
        x = self.pool1(x)
        x = self.dropout1(x)
        
        # Block 2
        x = self.conv2(x)
        x = self.bn2(x)
        x = F.relu(x)
        x = self.pool2(x)
        x = self.dropout2(x)
        
        # Block 3
        x = self.conv3(x)
        x = self.bn3(x)
        x = F.relu(x)
        x = self.pool3(x)
        x = self.dropout3(x)
        
        # Block 4
        x = self.conv4(x)
        x = self.bn4(x)
        x = F.relu(x)
        x = self.pool4(x)
        x = self.dropout4(x)
        
        # Flatten
        x = x.view(x.size(0), -1)
        
        # Fully connected layers
        x = self.fc1(x)
        x = F.relu(x)
        x = self.fc1_dropout(x)
        
        x = self.fc2(x)
        x = F.relu(x)
        x = self.fc2_dropout(x)
        
        x = self.fc3(x)
        
        return x
    
    def get_feature_vector(self, x: torch.Tensor) -> torch.Tensor:
        """
        Extract feature vector before final classification layer.
        Useful for visualization and analysis.
        
        Args:
            x: Input tensor
            
        Returns:
            Feature vector before final FC layer
        """
        # Forward pass until fc2 output
        x = self.conv1(x)
        x = self.bn1(x)
        x = F.relu(x)
        x = self.pool1(x)
        x = self.dropout1(x)
        
        x = self.conv2(x)
        x = self.bn2(x)
        x = F.relu(x)
        x = self.pool2(x)
        x = self.dropout2(x)
        
        x = self.conv3(x)
        x = self.bn3(x)
        x = F.relu(x)
        x = self.pool3(x)
        x = self.dropout3(x)
        
        x = self.conv4(x)
        x = self.bn4(x)
        x = F.relu(x)
        x = self.pool4(x)
        x = self.dropout4(x)
        
        x = x.view(x.size(0), -1)
        
        x = self.fc1(x)
        x = F.relu(x)
        x = self.fc1_dropout(x)
        
        x = self.fc2(x)
        
        return x

# ============================================================================
# Transfer Learning Model - ResNet50 based
# ============================================================================

class ResNetFreshness(nn.Module):
    """
    Transfer learning based model using pre-trained ResNet50.
    
    This model leverages pre-trained weights from ImageNet and fine-tunes
    for food freshness classification.
    
    Parameters:
        num_classes: Number of output classes (default: 2)
        pretrained: Use pre-trained weights (default: True)
    """
    
    def __init__(self, num_classes: int = 2, pretrained: bool = True):
        super(ResNetFreshness, self).__init__()
        self.num_classes = num_classes
        
        # Load pre-trained ResNet50
        from torchvision import models
        resnet50 = models.resnet50(pretrained=pretrained)
        
        # Remove final classification layer
        self.features = nn.Sequential(*list(resnet50.children())[:-1])
        
        # Add custom classification head
        self.avgpool = nn.AdaptiveAvgPool2d((1, 1))
        self.fc1 = nn.Linear(2048, 512)
        self.relu = nn.ReLU(inplace=True)
        self.dropout = nn.Dropout(0.5)
        self.fc2 = nn.Linear(512, num_classes)
    
    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """
        Forward pass through ResNet-based model.
        
        Args:
            x: Input tensor of shape (batch_size, 3, 224, 224)
            
        Returns:
            Output tensor of shape (batch_size, num_classes)
        """
        x = self.features(x)
        x = self.avgpool(x)
        x = x.view(x.size(0), -1)
        x = self.fc1(x)
        x = self.relu(x)
        x = self.dropout(x)
        x = self.fc2(x)
        return x

# ============================================================================
# Model Factory
# ============================================================================

def create_model(model_name: str = 'FreshnessCNN', num_classes: int = 2, 
                 pretrained: bool = False, device: str = 'cpu') -> nn.Module:
    """
    Factory function to create different model architectures.
    
    Args:
        model_name: Name of the model ('FreshnessCNN' or 'ResNetFreshness')
        num_classes: Number of output classes
        pretrained: Use pre-trained weights (only for ResNetFreshness)
        device: Device to put model on ('cpu' or 'cuda')
        
    Returns:
        Model instance
        
    Raises:
        ValueError: If model_name is not recognized
    """
    if model_name == 'FreshnessCNN':
        model = FreshnessCNN(num_classes=num_classes)
    elif model_name == 'ResNetFreshness':
        model = ResNetFreshness(num_classes=num_classes, pretrained=pretrained)
    else:
        raise ValueError(f"Unknown model: {model_name}. Choose from 'FreshnessCNN' or 'ResNetFreshness'")
    
    model = model.to(device)
    return model

# ============================================================================
