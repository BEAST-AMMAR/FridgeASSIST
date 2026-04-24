#!/usr/bin/env python
# ============================================================================
# src/train.py - Training Script for Food Freshness Detection Model
# ============================================================================

import sys
import torch
import torch.nn as nn
import torch.optim as optim
from pathlib import Path
import json
from tqdm import tqdm
from datetime import datetime
import argparse

# Import project modules
sys.path.insert(0, str(Path(__file__).parent.parent))
from src.models.cnn_model import create_model
from src.dataset.dataloader import create_dataloaders
from src.utils import (
    setup_logger, set_seed, get_device, count_parameters,
    save_model, load_model, save_config, calculate_metrics
)

# ============================================================================
# Training Configuration
# ============================================================================

DEFAULT_CONFIG = {
    'model_name': 'FreshnessCNN',
    'num_classes': 2,
    'batch_size': 32,
    'image_size': 224,
    'epochs': 25,
    'learning_rate': 0.001,
    'weight_decay': 1e-4,
    'patience': 5,  # Early stopping patience
    'data_dir': './data/processed',
    'models_dir': './models',
    'logs_dir': './logs',
    'results_dir': './results',
    'checkpoint_interval': 5,
    'seed': 42,
    'device': 'cpu',
    'num_workers': 0,
    'pin_memory': False,
}

# ============================================================================
# Trainer Class
# ============================================================================

class FreshnessTrainer:
    """
    Trainer class for food freshness detection model.
    
    Handles:
    - Model training and validation
    - Checkpointing and early stopping
    - Metrics computation
    - Results logging
    """
    
    def __init__(self, config: dict, logger=None):
        """
        Initialize trainer.
        
        Args:
            config: Configuration dictionary
            logger: Logger instance
        """
        self.config = config
        self.logger = logger or setup_logger(__name__)
        
        # Create directories
        Path(config['models_dir']).mkdir(parents=True, exist_ok=True)
        Path(config['logs_dir']).mkdir(parents=True, exist_ok=True)
        Path(config['results_dir']).mkdir(parents=True, exist_ok=True)
        
        # Set random seed
        set_seed(config['seed'])
        
        # Get device
        self.device = get_device(force_cpu=(config['device'] == 'cpu'))
        self.logger.info(f"Using device: {self.device}")
        
        # Create model
        self.model = create_model(
            model_name=config['model_name'],
            num_classes=config['num_classes'],
            device=str(self.device)
        )
        
        # Log model info
        params = count_parameters(self.model)
        self.logger.info(f"Model: {config['model_name']}")
        self.logger.info(f"Total parameters: {params['total']:,}")
        self.logger.info(f"Trainable parameters: {params['trainable']:,}")
        
        # Loss function and optimizer
        self.criterion = nn.CrossEntropyLoss()
        self.optimizer = optim.Adam(
            self.model.parameters(),
            lr=config['learning_rate'],
            weight_decay=config['weight_decay']
        )
        
        # Learning rate scheduler
        self.scheduler = optim.lr_scheduler.ReduceLROnPlateau(
            self.optimizer,
            mode='max',
            factor=0.5,
            patience=3,
            verbose=True
        )
        
        # Training history
        self.history = {
            'train_loss': [],
            'train_acc': [],
            'val_loss': [],
            'val_acc': [],
            'learning_rate': []
        }
        
        # Early stopping variables
        self.best_val_acc = 0
        self.patience_counter = 0
        self.best_model_path = None
    
    def train_epoch(self, train_loader) -> dict:
        """
        Train for one epoch.
        
        Args:
            train_loader: Training dataloader
            
        Returns:
            Dictionary with epoch metrics
        """
        self.model.train()
        
        total_loss = 0
        correct = 0
        total = 0
        
        progress_bar = tqdm(train_loader, desc="Training", leave=False)
        
        for images, labels, _ in progress_bar:
            images = images.to(self.device)
            labels = labels.to(self.device)
            
            # Forward pass
            outputs = self.model(images)
            loss = self.criterion(outputs, labels)
            
            # Backward pass
            self.optimizer.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(self.model.parameters(), max_norm=1.0)
            self.optimizer.step()
            
            # Metrics
            total_loss += loss.item()
            _, predicted = torch.max(outputs.data, 1)
            total += labels.size(0)
            correct += (predicted == labels).sum().item()
            
            progress_bar.update(1)
        
        avg_loss = total_loss / len(train_loader)
        accuracy = 100 * correct / total
        
        return {'loss': avg_loss, 'accuracy': accuracy}
    
    def validate_epoch(self, val_loader) -> dict:
        """
        Validate for one epoch.
        
        Args:
            val_loader: Validation dataloader
            
        Returns:
            Dictionary with epoch metrics
        """
        self.model.eval()
        
        total_loss = 0
        correct = 0
        total = 0
        all_predictions = []
        all_targets = []
        
        with torch.no_grad():
            progress_bar = tqdm(val_loader, desc="Validating", leave=False)
            
            for images, labels, _ in progress_bar:
                images = images.to(self.device)
                labels = labels.to(self.device)
                
                # Forward pass
                outputs = self.model(images)
                loss = self.criterion(outputs, labels)
                
                # Metrics
                total_loss += loss.item()
                _, predicted = torch.max(outputs.data, 1)
                total += labels.size(0)
                correct += (predicted == labels).sum().item()
                
                all_predictions.extend(predicted.cpu().numpy())
                all_targets.extend(labels.cpu().numpy())
                
                progress_bar.update(1)
        
        avg_loss = total_loss / len(val_loader)
        accuracy = 100 * correct / total
        
        return {
            'loss': avg_loss,
            'accuracy': accuracy,
            'predictions': all_predictions,
            'targets': all_targets
        }
    
    def train(self, train_loader, val_loader):
        """
        Train the model.
        
        Args:
            train_loader: Training dataloader
            val_loader: Validation dataloader
        """
        self.logger.info("=" * 70)
        self.logger.info("Starting Training")
        self.logger.info("=" * 70)
        
        start_time = datetime.now()
        
        for epoch in range(1, self.config['epochs'] + 1):
            self.logger.info(f"\nEpoch {epoch}/{self.config['epochs']}")
            
            # Training
            train_metrics = self.train_epoch(train_loader)
            self.history['train_loss'].append(train_metrics['loss'])
            self.history['train_acc'].append(train_metrics['accuracy'])
            self.history['learning_rate'].append(
                self.optimizer.param_groups[0]['lr']
            )
            
            # Validation
            val_metrics = self.validate_epoch(val_loader)
            self.history['val_loss'].append(val_metrics['loss'])
            self.history['val_acc'].append(val_metrics['accuracy'])
            
            # Log metrics
            self.logger.info(
                f"Train Loss: {train_metrics['loss']:.4f} | "
                f"Train Acc: {train_metrics['accuracy']:.2f}% | "
                f"Val Loss: {val_metrics['loss']:.4f} | "
                f"Val Acc: {val_metrics['accuracy']:.2f}%"
            )
            
            # Learning rate scheduling
            self.scheduler.step(val_metrics['accuracy'])
            
            # Save checkpoint
            if epoch % self.config['checkpoint_interval'] == 0:
                checkpoint_path = Path(self.config['models_dir']) / f"checkpoint_epoch_{epoch}.pt"
                save_model(
                    self.model,
                    str(checkpoint_path),
                    self.optimizer,
                    epoch,
                    {
                        'train_loss': train_metrics['loss'],
                        'train_acc': train_metrics['accuracy'],
                        'val_loss': val_metrics['loss'],
                        'val_acc': val_metrics['accuracy']
                    }
                )
            
            # Early stopping and best model saving
            if val_metrics['accuracy'] > self.best_val_acc:
                self.best_val_acc = val_metrics['accuracy']
                self.patience_counter = 0
                
                # Save best model
                self.best_model_path = Path(self.config['models_dir']) / "best_model.pt"
                save_model(
                    self.model,
                    str(self.best_model_path),
                    self.optimizer,
                    epoch,
                    {
                        'train_loss': train_metrics['loss'],
                        'train_acc': train_metrics['accuracy'],
                        'val_loss': val_metrics['loss'],
                        'val_acc': val_metrics['accuracy']
                    }
                )
                self.logger.info(f"✓ Best model saved with validation accuracy: {self.best_val_acc:.2f}%")
            else:
                self.patience_counter += 1
                if self.patience_counter >= self.config['patience']:
                    self.logger.info(f"\nEarly stopping triggered after {epoch} epochs")
                    break
        
        # Training summary
        training_time = datetime.now() - start_time
        self.logger.info("\n" + "=" * 70)
        self.logger.info("Training Complete")
        self.logger.info(f"Total training time: {training_time}")
        self.logger.info(f"Best validation accuracy: {self.best_val_acc:.2f}%")
        self.logger.info("=" * 70)
        
        # Save training history
        history_path = Path(self.config['results_dir']) / "training_history.json"
        with open(history_path, 'w') as f:
            json.dump(self.history, f, indent=4)
        self.logger.info(f"Training history saved to {history_path}")
    
    def save_config(self):
        """Save training configuration."""
        config_path = Path(self.config['models_dir']) / "config.json"
        save_config(self.config, str(config_path))

# ============================================================================
# Main Training Script
# ============================================================================

def main():
    """Main training function."""
    # Argument parsing
    parser = argparse.ArgumentParser(description='Train Food Freshness Detection Model')
    parser.add_argument('--model', type=str, default='FreshnessCNN',
                       choices=['FreshnessCNN', 'ResNetFreshness'],
                       help='Model architecture')
    parser.add_argument('--epochs', type=int, default=25, help='Number of epochs')
    parser.add_argument('--batch-size', type=int, default=32, help='Batch size')
    parser.add_argument('--lr', type=float, default=0.001, help='Learning rate')
    parser.add_argument('--data-dir', type=str, default='./data/processed',
                       help='Data directory')
    parser.add_argument('--device', type=str, default='cpu',
                       choices=['cpu', 'cuda'],
                       help='Device to use')
    
    args = parser.parse_args()
    
    # Update config with CLI arguments
    config = DEFAULT_CONFIG.copy()
    config['model_name'] = args.model
    config['epochs'] = args.epochs
    config['batch_size'] = args.batch_size
    config['learning_rate'] = args.lr
    config['data_dir'] = args.data_dir
    config['device'] = args.device
    
    # Setup logger
    logger = setup_logger('FreshnessTrainer')
    
    # Log configuration
    logger.info("Configuration:")
    for key, value in config.items():
        logger.info(f"  {key}: {value}")
    
    # Initialize trainer
    trainer = FreshnessTrainer(config, logger)
    
    # Create dataloaders
    logger.info(f"Loading data from: {config['data_dir']}")
    try:
        train_loader, val_loader = create_dataloaders(
            data_dir=config['data_dir'],
            batch_size=config['batch_size'],
            image_size=config['image_size'],
            num_workers=config['num_workers'],
            pin_memory=config['pin_memory'],
            class_names=['fresh', 'rotten']
        )
    except Exception as e:
        logger.error(f"Error loading data: {e}")
        logger.info("\nPlease ensure data is structured as:")
        logger.info("  data/processed/")
        logger.info("  ├── fresh/")
        logger.info("  │   └── [image files]")
        logger.info("  └── rotten/")
        logger.info("      └── [image files]")
        sys.exit(1)
    
    # Train model
    trainer.train(train_loader, val_loader)
    
    # Save configuration
    trainer.save_config()
    
    logger.info("\n" + "=" * 70)
    logger.info("Training pipeline completed successfully!")
    logger.info(f"Best model saved to: {trainer.best_model_path}")
    logger.info("=" * 70)

if __name__ == '__main__':
    main()
