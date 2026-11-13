#!/usr/bin/env python
# ============================================================================
# src/evaluate_produce.py - Held-Out Test Set Evaluation for Produce Identity
# ============================================================================
# Benchmarks Head 1 (Produce Identifier) on the held-out test manifest
# (13,353 unseen images across 50 classes).
# Calculates Top-1 Accuracy, Top-5 Accuracy, Macro/Weighted F1, and per-class reports.
# ============================================================================

import sys
import os
import json
import argparse
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Any

import torch
import torch.nn as nn
from torchvision.models import mobilenet_v3_small
from sklearn.metrics import classification_report, accuracy_score
from tqdm import tqdm

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.dataset.dataloader import create_produce_test_dataloader
from src.utils import setup_logger, get_device


def load_produce_model(model_path: str, num_classes: int, device: torch.device) -> nn.Module:
    """Build MobileNetV3-Small architecture and load checkpoint weights."""
    model = mobilenet_v3_small(weights=None)
    in_features = model.classifier[3].in_features
    model.classifier[3] = nn.Linear(in_features, num_classes)

    ckpt = torch.load(model_path, map_location=device)
    state_dict = ckpt.get("model_state_dict", ckpt)
    model.load_state_dict(state_dict)
    model.to(device)
    model.eval()
    return model


def evaluate_produce_test_set(
    model_path: str,
    test_manifest: str,
    classes_path: str,
    batch_size: int = 64,
    device_str: str = "cuda",
    results_dir: str = "results"
) -> Dict[str, Any]:
    """
    Run evaluation on the held-out produce test set.
    """
    logger = setup_logger("ProduceEvaluator")
    Path(results_dir).mkdir(parents=True, exist_ok=True)

    force_cpu = (device_str == "cpu") or (not torch.cuda.is_available())
    device = get_device(force_cpu=force_cpu)
    logger.info(f"Using compute device: {device}")

    # Load classes
    with open(classes_path, "r", encoding="utf-8") as f:
        classes_data = json.load(f)
    class_names = classes_data.get("classes", [])
    num_classes = len(class_names)
    logger.info(f"Loaded {num_classes} produce classes from {classes_path}")

    # Load model
    logger.info(f"Loading produce model checkpoint from: {model_path}")
    model = load_produce_model(model_path, num_classes, device)

    # Load test dataloader
    logger.info(f"Creating test dataloader from manifest: {test_manifest}")
    test_loader = create_produce_test_dataloader(
        test_manifest=test_manifest,
        batch_size=batch_size,
        image_size=224,
        num_workers=0,
        pin_memory=(not force_cpu)
    )

    total_samples = len(test_loader.dataset)
    logger.info(f"Evaluating {total_samples:,} images across {len(test_loader)} batches...")

    all_targets = []
    all_preds_top1 = []
    top1_correct = 0
    top5_correct = 0

    start_time = datetime.now()

    with torch.no_grad():
        for images, labels, _ in tqdm(test_loader, desc="Testing Produce Head"):
            images = images.to(device)
            labels = labels.to(device)

            outputs = model(images)
            probs = torch.softmax(outputs, dim=1)

            # Top-1
            _, preds = torch.max(probs, 1)
            top1_correct += (preds == labels).sum().item()

            # Top-5
            _, top5_preds = torch.topk(probs, min(5, num_classes), dim=1)
            top5_correct += top5_preds.eq(labels.view(-1, 1).expand_as(top5_preds)).sum().item()

            all_targets.extend(labels.cpu().numpy().tolist())
            all_preds_top1.extend(preds.cpu().numpy().tolist())

    duration = datetime.now() - start_time
    top1_accuracy = (top1_correct / total_samples) * 100.0
    top5_accuracy = (top5_correct / total_samples) * 100.0

    # Scikit-learn report
    report_dict = classification_report(
        all_targets,
        all_preds_top1,
        target_names=class_names,
        zero_division=0,
        output_dict=True
    )
    report_text = classification_report(
        all_targets,
        all_preds_top1,
        target_names=class_names,
        zero_division=0
    )

    macro_f1 = report_dict.get("macro avg", {}).get("f1-score", 0.0)
    weighted_f1 = report_dict.get("weighted avg", {}).get("f1-score", 0.0)

    # Class rank analysis
    per_class_scores = []
    for c_name in class_names:
        c_stats = report_dict.get(c_name, {})
        per_class_scores.append({
            "class": c_name,
            "precision": c_stats.get("precision", 0.0),
            "recall": c_stats.get("recall", 0.0),
            "f1_score": c_stats.get("f1-score", 0.0),
            "support": c_stats.get("support", 0)
        })

    sorted_by_f1 = sorted(per_class_scores, key=lambda x: x["f1_score"], reverse=True)
    top_5_classes = sorted_by_f1[:5]
    bottom_5_classes = sorted_by_f1[-5:]

    summary_results = {
        "evaluation_timestamp": datetime.now().isoformat(),
        "total_test_samples": total_samples,
        "num_classes": num_classes,
        "evaluation_duration_seconds": duration.total_seconds(),
        "top1_accuracy": round(top1_accuracy, 2),
        "top5_accuracy": round(top5_accuracy, 2),
        "macro_f1": round(macro_f1 * 100.0, 2),
        "weighted_f1": round(weighted_f1 * 100.0, 2),
        "top_5_classes": top_5_classes,
        "bottom_5_classes": bottom_5_classes,
        "full_classification_report": report_dict
    }

    # Save outputs
    json_path = Path(results_dir) / "produce_evaluation_results.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(summary_results, f, indent=2)

    txt_path = Path(results_dir) / "produce_classification_report.txt"
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write("FridgeASSIST Produce Head Official Held-Out Test Evaluation\n")
        f.write(f"Evaluated on: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"Total Test Samples: {total_samples}\n")
        f.write(f"Top-1 Accuracy: {top1_accuracy:.2f}%\n")
        f.write(f"Top-5 Accuracy: {top5_accuracy:.2f}%\n")
        f.write(f"Macro F1-Score: {macro_f1*100:.2f}%\n")
        f.write(f"Weighted F1-Score: {weighted_f1*100:.2f}%\n")
        f.write("=" * 70 + "\n\n")
        f.write(report_text)

    # Logging summary
    logger.info("=" * 70)
    logger.info("PRODUCE HEAD HELD-OUT TEST BENCHMARK RESULTS")
    logger.info("=" * 70)
    logger.info(f"Total Test Images: {total_samples:,}")
    logger.info(f"Evaluation Duration: {duration}")
    logger.info(f"Top-1 Test Accuracy: {top1_accuracy:.2f}%")
    logger.info(f"Top-5 Test Accuracy: {top5_accuracy:.2f}%")
    logger.info(f"Macro F1-Score:     {macro_f1*100:.2f}%")
    logger.info(f"Weighted F1-Score:  {weighted_f1*100:.2f}%")
    logger.info("-" * 70)
    logger.info("Top 5 Performing Produce Classes:")
    for c in top_5_classes:
        logger.info(f"  - {c['class']:<15} F1: {c['f1_score']*100:.1f}% | Recall: {c['recall']*100:.1f}% | Support: {c['support']}")
    logger.info("-" * 70)
    logger.info("Bottom 5 Performing Produce Classes:")
    for c in bottom_5_classes:
        logger.info(f"  - {c['class']:<15} F1: {c['f1_score']*100:.1f}% | Recall: {c['recall']*100:.1f}% | Support: {c['support']}")
    logger.info("=" * 70)
    logger.info(f"Saved evaluation metrics to: {json_path}")
    logger.info(f"Saved classification report to: {txt_path}")

    return summary_results


def main():
    parser = argparse.ArgumentParser(description="Evaluate Produce Head on Held-Out Test Set")
    parser.add_argument("--model", type=str, default="models/produce_best_model.pt",
                        help="Path to produce model checkpoint")
    parser.add_argument("--test-manifest", type=str, default="data/manifests/produce50_test_manifest.csv",
                        help="Path to test manifest CSV")
    parser.add_argument("--classes", type=str, default="data/manifests/produce_50_classes.json",
                        help="Path to produce classes JSON")
    parser.add_argument("--batch-size", type=int, default=64,
                        help="Batch size (default: 64)")
    parser.add_argument("--device", type=str, default="cuda" if torch.cuda.is_available() else "cpu",
                        choices=["cpu", "cuda"], help="Compute device")
    parser.add_argument("--results-dir", type=str, default="results",
                        help="Output directory for reports")

    args = parser.parse_args()

    evaluate_produce_test_set(
        model_path=args.model,
        test_manifest=args.test_manifest,
        classes_path=args.classes,
        batch_size=args.batch_size,
        device_str=args.device,
        results_dir=args.results_dir
    )


if __name__ == "__main__":
    main()
