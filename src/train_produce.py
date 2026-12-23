#!/usr/bin/env python
# ============================================================================
# src/train_produce.py - 50-Class Produce Identity Classification Training
# ============================================================================
# Trains Head 1 (Produce Identifier) on the 50-Class Fruits & Vegetables Dataset
# (72,084 images total; 46,187 train, 12,544 validation, 13,353 test).
# Conforms to FridgeASSIST 2.0 Two-Head Architecture (FA-12).
# ============================================================================

import os
import sys
import json
import argparse
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, Tuple

import torch
import torch.nn as nn
import torch.optim as optim
from torchvision.models import mobilenet_v3_small, MobileNet_V3_Small_Weights, resnet18, ResNet18_Weights
from tqdm import tqdm

# Import FridgeASSIST modules
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.dataset.dataloader import create_produce_dataloaders
from src.utils import setup_logger, set_seed, get_device, save_model


def build_produce_model(arch: str = "mobilenet_v3_small", num_classes: int = 50, pretrained: bool = True) -> nn.Module:
    """
    Build fine-grained produce classification model with custom output head.
    """
    if arch == "mobilenet_v3_small":
        weights = MobileNet_V3_Small_Weights.DEFAULT if pretrained else None
        model = mobilenet_v3_small(weights=weights)
        in_features = model.classifier[3].in_features
        model.classifier[3] = nn.Linear(in_features, num_classes)
    elif arch == "resnet18":
        weights = ResNet18_Weights.DEFAULT if pretrained else None
        model = resnet18(weights=weights)
        in_features = model.fc.in_features
        model.fc = nn.Linear(in_features, num_classes)
    else:
        raise ValueError(f"Unsupported architecture: {arch}. Choose 'mobilenet_v3_small' or 'resnet18'.")

    return model


class ProduceTrainer:
    """
    Trainer for multi-class produce identification.
    Tracks Top-1 and Top-5 accuracy across fine-grained produce categories.
    """

    def __init__(self, config: Dict[str, Any], logger=None):
        self.config = config
        self.logger = logger or setup_logger("ProduceTrainer")

        Path(config["models_dir"]).mkdir(parents=True, exist_ok=True)
        Path(config["results_dir"]).mkdir(parents=True, exist_ok=True)

        set_seed(config["seed"])

        self.device = get_device(force_cpu=(config["device"] == "cpu"))
        self.logger.info(f"Using compute device: {self.device}")

        # Build model
        self.model = build_produce_model(
            arch=config["arch"],
            num_classes=config["num_classes"],
            pretrained=config["pretrained"]
        ).to(self.device)

        total_params = sum(p.numel() for p in self.model.parameters())
        trainable_params = sum(p.numel() for p in self.model.parameters() if p.requires_grad)
        self.logger.info(f"Model Architecture: {config['arch']}")
        self.logger.info(f"Total Parameters: {total_params:,} (Trainable: {trainable_params:,})")

        # Loss & Optimizer (with optional inverse-frequency class weights to prevent minority recall collapse)
        class_weights = self._compute_class_weights(config)
        self.criterion = nn.CrossEntropyLoss(
            weight=class_weights,
            label_smoothing=float(config.get("label_smoothing", 0.05)),
        )
        self.optimizer = optim.AdamW(
            self.model.parameters(),
            lr=config["learning_rate"],
            weight_decay=config["weight_decay"]
        )

        self.scheduler = optim.lr_scheduler.ReduceLROnPlateau(
            self.optimizer,
            mode="max",
            factor=0.5,
            patience=2
        )

        self.history = {
            "train_loss": [],
            "train_top1_acc": [],
            "val_loss": [],
            "val_top1_acc": [],
            "val_top5_acc": [],
            "learning_rate": []
        }

        self.best_val_acc = 0.0

    def _compute_class_weights(self, config: Dict[str, Any]) -> torch.Tensor:
        """Compute smoothed inverse-frequency class weights from training manifest."""
        import csv
        import math

        num_classes = int(config.get("num_classes", 50))
        manifest_path = Path(config.get("train_manifest", "data/manifests/produce50_train_manifest.csv"))
        classes_path = Path(config.get("classes_json", "data/manifests/produce_50_classes.json"))

        if not manifest_path.exists() or not classes_path.exists():
            return torch.ones(num_classes, dtype=torch.float32, device=self.device)

        with open(classes_path, "r", encoding="utf-8") as f:
            class_to_idx = {name: idx for idx, name in enumerate(json.load(f).get("classes", []))}

        counts = [0] * num_classes
        with open(manifest_path, "r", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                idx = class_to_idx.get(row.get("label") or row.get("class_name"))
                if idx is not None and 0 <= idx < num_classes:
                    counts[idx] += 1

        total = sum(counts)
        if total == 0:
            return torch.ones(num_classes, dtype=torch.float32, device=self.device)

        # Effective-number / sqrt inverse-frequency weighting, normalized to mean=1.0
        raw_weights = [
            math.sqrt(total / max(1, c * num_classes)) if c > 0 else 1.0
            for c in counts
        ]
        mean_w = sum(raw_weights) / len(raw_weights)
        norm_weights = [min(w / mean_w, 5.0) for w in raw_weights]
        self.logger.info("Applied smoothed inverse-frequency class weights for minority produce classes.")
        return torch.tensor(norm_weights, dtype=torch.float32, device=self.device)

    def compute_accuracy(self, outputs: torch.Tensor, targets: torch.Tensor, topk: Tuple[int, ...] = (1, 5)) -> Dict[int, float]:
        """Compute top-k accuracy."""
        maxk = max(topk)
        batch_size = targets.size(0)

        _, pred = outputs.topk(maxk, 1, True, True)
        pred = pred.t()
        correct = pred.eq(targets.view(1, -1).expand_as(pred))

        res = {}
        for k in topk:
            correct_k = correct[:k].reshape(-1).float().sum(0, keepdim=True).item()
            res[k] = (correct_k / batch_size) * 100.0
        return res

    def train_epoch(self, train_loader) -> Dict[str, float]:
        self.model.train()
        total_loss = 0.0
        correct_top1 = 0
        total_samples = 0

        progress = tqdm(train_loader, desc="Training Produce Head", leave=False)
        for images, labels, _ in progress:
            images = images.to(self.device)
            labels = labels.to(self.device)

            outputs = self.model(images)
            loss = self.criterion(outputs, labels)

            self.optimizer.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(self.model.parameters(), max_norm=1.0)
            self.optimizer.step()

            total_loss += loss.item() * images.size(0)
            _, preds = torch.max(outputs, 1)
            correct_top1 += (preds == labels).sum().item()
            total_samples += labels.size(0)

            progress.set_postfix({"loss": f"{loss.item():.4f}"})

        epoch_loss = total_loss / total_samples
        epoch_top1 = (correct_top1 / total_samples) * 100.0
        return {"loss": epoch_loss, "top1": epoch_top1}

    def validate_epoch(self, val_loader) -> Dict[str, float]:
        self.model.eval()
        total_loss = 0.0
        correct_top1 = 0
        correct_top5 = 0
        total_samples = 0

        with torch.no_grad():
            progress = tqdm(val_loader, desc="Validating Produce Head", leave=False)
            for images, labels, _ in progress:
                images = images.to(self.device)
                labels = labels.to(self.device)

                outputs = self.model(images)
                loss = self.criterion(outputs, labels)

                total_loss += loss.item() * images.size(0)
                total_samples += labels.size(0)

                accs = self.compute_accuracy(outputs, labels, topk=(1, 5))
                correct_top1 += (accs[1] / 100.0) * images.size(0)
                correct_top5 += (accs[5] / 100.0) * images.size(0)

        epoch_loss = total_loss / total_samples if total_samples > 0 else 0.0
        epoch_top1 = (correct_top1 / total_samples) * 100.0 if total_samples > 0 else 0.0
        epoch_top5 = (correct_top5 / total_samples) * 100.0 if total_samples > 0 else 0.0

        return {"loss": epoch_loss, "top1": epoch_top1, "top5": epoch_top5}

    def train(self, train_loader, val_loader, epochs: int):
        self.logger.info("=" * 70)
        self.logger.info(f"Starting Produce Identifier Training for {epochs} Epochs")
        self.logger.info("=" * 70)

        start_time = datetime.now()

        for epoch in range(1, epochs + 1):
            train_metrics = self.train_epoch(train_loader)
            val_metrics = self.validate_epoch(val_loader)

            current_lr = self.optimizer.param_groups[0]["lr"]
            self.history["train_loss"].append(train_metrics["loss"])
            self.history["train_top1_acc"].append(train_metrics["top1"])
            self.history["val_loss"].append(val_metrics["loss"])
            self.history["val_top1_acc"].append(val_metrics["top1"])
            self.history["val_top5_acc"].append(val_metrics["top5"])
            self.history["learning_rate"].append(current_lr)

            self.logger.info(
                f"Epoch {epoch:02d}/{epochs:02d} | "
                f"Train Loss: {train_metrics['loss']:.4f} | "
                f"Train Top-1: {train_metrics['top1']:.2f}% | "
                f"Val Loss: {val_metrics['loss']:.4f} | "
                f"Val Top-1: {val_metrics['top1']:.2f}% | "
                f"Val Top-5: {val_metrics['top5']:.2f}%"
            )

            self.scheduler.step(val_metrics["top1"])

            # Checkpoint best model
            if val_metrics["top1"] > self.best_val_acc:
                self.best_val_acc = val_metrics["top1"]
                best_path = Path(self.config["output_model"])
                save_model(
                    self.model,
                    str(best_path),
                    self.optimizer,
                    epoch,
                    {
                        "train_loss": train_metrics["loss"],
                        "train_top1": train_metrics["top1"],
                        "val_loss": val_metrics["loss"],
                        "val_top1": val_metrics["top1"],
                        "val_top5": val_metrics["top5"],
                    }
                )
                self.logger.info(f"[OK] New Best Produce Model saved: {self.best_val_acc:.2f}% Top-1 Accuracy")

        duration = datetime.now() - start_time
        self.logger.info("=" * 70)
        self.logger.info(f"Produce Head Training Finished in {duration}")
        self.logger.info(f"Best Validation Top-1 Accuracy: {self.best_val_acc:.2f}%")
        self.logger.info("=" * 70)

        # Save history
        history_path = Path(self.config["results_dir"]) / "produce_training_history.json"
        with open(history_path, "w", encoding="utf-8") as f:
            json.dump(self.history, f, indent=2)
        self.logger.info(f"Training history saved to {history_path}")


def main():
    parser = argparse.ArgumentParser(description="Train FridgeASSIST 50-Class Produce Identity Model")
    parser.add_argument("--epochs", type=int, default=5, help="Number of epochs (default: 5)")
    parser.add_argument("--batch-size", type=int, default=64, help="Batch size (default: 64)")
    parser.add_argument("--lr", type=float, default=0.001, help="Learning rate (default: 0.001)")
    parser.add_argument("--arch", type=str, default="mobilenet_v3_small",
                        choices=["mobilenet_v3_small", "resnet18"], help="Backbone architecture")
    parser.add_argument("--device", type=str, default="cuda" if torch.cuda.is_available() else "cpu",
                        choices=["cpu", "cuda"], help="Compute device")
    parser.add_argument("--train-manifest", type=str, default="data/manifests/produce50_train_manifest.csv",
                        help="Path to training manifest CSV")
    parser.add_argument("--val-manifest", type=str, default="data/manifests/produce50_val_manifest.csv",
                        help="Path to validation manifest CSV")
    parser.add_argument("--num-classes", type=int, default=50, help="Number of produce classes")
    parser.add_argument("--output-model", type=str, default="models/produce_best_model.pt",
                        help="Output path for best checkpoint")
    parser.add_argument("--results-dir", type=str, default="results", help="Directory for training results")

    args = parser.parse_args()

    config = {
        "arch": args.arch,
        "num_classes": args.num_classes,
        "epochs": args.epochs,
        "batch_size": args.batch_size,
        "learning_rate": args.lr,
        "weight_decay": 1e-4,
        "pretrained": True,
        "device": args.device,
        "seed": 42,
        "models_dir": "models",
        "results_dir": args.results_dir,
        "output_model": args.output_model
    }

    logger = setup_logger("ProduceTrainer")
    logger.info("Initializing 50-Class Produce Identity Training...")
    logger.info(f"Train Manifest: {args.train_manifest}")
    logger.info(f"Val Manifest:   {args.val_manifest}")
    logger.info(f"Target Output:  {args.output_model}")

    # Load dataloaders
    train_loader, val_loader = create_produce_dataloaders(
        train_manifest=args.train_manifest,
        val_manifest=args.val_manifest,
        batch_size=args.batch_size,
        image_size=224,
        num_workers=0,
        pin_memory=(args.device == "cuda")
    )

    trainer = ProduceTrainer(config, logger)
    trainer.train(train_loader, val_loader, epochs=args.epochs)


if __name__ == "__main__":
    main()
