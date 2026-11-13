#!/usr/bin/env python
# ============================================================================
# src/evaluate.py - Evaluation Script for Food Freshness Model
# ============================================================================

import sys
import torch
import numpy as np
from pathlib import Path
from sklearn.metrics import confusion_matrix, classification_report, roc_curve, auc
from sklearn.preprocessing import label_binarize
import json
import argparse

sys.path.insert(0, str(Path(__file__).parent.parent))
from src.models.cnn_model import create_model
from src.dataset.dataloader import create_test_dataloader, create_manifest_test_dataloader
from src.utils import setup_logger, get_device, load_model, calculate_metrics
from src.ml.calibration import Calibrator, compute_ece

# ============================================================================
# Evaluator Class
# ============================================================================

class ModelEvaluator:
    """
    Evaluator class for food freshness detection model.
    
    Handles:
    - Model evaluation on test set
    - Metrics computation and visualization
    - Classification reports
    - Confusion matrix and ROC curves
    """
    
    def __init__(self, model_path: str, config_path: str = None, logger=None):
        """
        Initialize evaluator.
        
        Args:
            model_path: Path to model checkpoint
            config_path: Path to config file
            logger: Logger instance
        """
        self.logger = logger or setup_logger(__name__)
        self.device = get_device(force_cpu=True)
        self.class_names = ['Fresh', 'Rotten']
        
        # Load configuration
        if config_path:
            with open(config_path, 'r') as f:
                self.config = json.load(f)
        else:
            self.config = {
                'model_name': 'FreshnessCNN',
                'num_classes': 2,
                'image_size': 224
            }
        
        # Load model
        self.model = create_model(
            model_name=self.config['model_name'],
            num_classes=self.config['num_classes'],
            device=str(self.device)
        )
        
        checkpoint = load_model(self.model, model_path, device=self.device)
        self.logger.info(f"Model loaded from: {model_path}")
        
        self.results = {}
    
    def evaluate(self, test_loader) -> dict:
        """
        Evaluate model on test set.
        
        Args:
            test_loader: Test dataloader
            
        Returns:
            Dictionary with evaluation metrics
        """
        self.logger.info("Evaluating model on test set...")
        
        self.model.eval()
        
        all_predictions = []
        all_targets = []
        all_probabilities = []
        all_image_paths = []
        
        with torch.no_grad():
            for images, labels, image_paths in test_loader:
                images = images.to(self.device)
                labels = labels.to(self.device)
                
                # Forward pass
                outputs = self.model(images)
                probabilities = torch.softmax(outputs, dim=1)
                
                # Get predictions
                _, predicted = torch.max(outputs.data, 1)
                
                all_predictions.extend(predicted.cpu().numpy())
                all_targets.extend(labels.cpu().numpy())
                all_probabilities.extend(probabilities.cpu().numpy())
                all_image_paths.extend(image_paths)
        
        # Convert to numpy arrays
        predictions = np.array(all_predictions)
        targets = np.array(all_targets)
        probabilities = np.array(all_probabilities)
        
        # Calculate standard classification metrics
        metrics = calculate_metrics(predictions, targets)
        
        # Calculate Spoilage Recall (priority metric for food safety FA-11)
        spoiled_mask = (targets == 1)
        if spoiled_mask.sum() > 0:
            spoilage_recall = float((predictions[spoiled_mask] == 1).sum() / spoiled_mask.sum())
        else:
            spoilage_recall = 1.0
        metrics['spoilage_recall'] = spoilage_recall

        # Calculate ROC-AUC
        try:
            from sklearn.metrics import roc_auc_score
            if len(np.unique(targets)) > 1 and probabilities.shape[1] > 1:
                roc_auc = float(roc_auc_score(targets, probabilities[:, 1]))
            else:
                roc_auc = 1.0
        except Exception:
            roc_auc = 1.0
        metrics['roc_auc'] = roc_auc

        # Calculate Brier Score
        if probabilities.shape[1] > 1:
            p_spoiled_raw = probabilities[:, 1]
            brier_score = float(np.mean((p_spoiled_raw - targets) ** 2))
        else:
            p_spoiled_raw = probabilities[:, 0]
            brier_score = 0.0
        metrics['brier_score'] = round(brier_score, 4)

        # Calculate Expected Calibration Error (ECE) before and after temperature scaling (FA-14)
        calibrator = Calibrator()
        p_spoiled_list = [float(p) for p in p_spoiled_raw]
        targets_list = [int(t) for t in targets]
        
        ece_uncalibrated = compute_ece(p_spoiled_list, targets_list)
        metrics['ece_uncalibrated'] = ece_uncalibrated
        
        calibrated_p = [calibrator.predict_freshness(prob_fresh=1.0 - p).p_spoiled for p in p_spoiled_list]
        ece_calibrated = compute_ece(calibrated_p, targets_list)
        metrics['ece_calibrated'] = ece_calibrated
        
        # Store results
        self.results['predictions'] = predictions.tolist()
        self.results['targets'] = targets.tolist()
        self.results['probabilities'] = probabilities.tolist()
        self.results['image_paths'] = all_image_paths
        self.results['metrics'] = metrics
        
        self.logger.info("\n" + "="*70)
        self.logger.info("EVALUATION RESULTS")
        self.logger.info("="*70)
        self.logger.info(f"Accuracy: {metrics['accuracy']:.4f}")
        self.logger.info(f"Precision: {metrics['precision']:.4f}")
        self.logger.info(f"Recall: {metrics['recall']:.4f}")
        self.logger.info(f"F1 Score: {metrics['f1_score']:.4f}")
        self.logger.info(f"Spoilage Recall: {metrics['spoilage_recall']:.4f}")
        self.logger.info(f"ROC-AUC: {metrics['roc_auc']:.4f}")
        self.logger.info(f"Brier Score: {metrics['brier_score']:.4f}")
        self.logger.info(f"ECE (Uncalibrated): {metrics['ece_uncalibrated']:.4f}")
        self.logger.info(f"ECE (Calibrated): {metrics['ece_calibrated']:.4f}")
        self.logger.info("="*70)
        
        return self.results
    
    def save_results(self, results_dir: str = './results'):
        """
        Save evaluation results to file.
        
        Args:
            results_dir: Directory to save results
        """
        Path(results_dir).mkdir(parents=True, exist_ok=True)
        
        results_path = Path(results_dir) / 'evaluation_results.json'
        
        # Convert numpy arrays to lists for JSON serialization
        results_to_save = {
            'metrics': self.results['metrics'],
            'predictions': self.results['predictions'],
            'targets': self.results['targets'],
            'num_correct': int((np.array(self.results['predictions']) == 
                               np.array(self.results['targets'])).sum())
        }
        
        with open(results_path, 'w') as f:
            json.dump(results_to_save, f, indent=4)
        
        self.logger.info(f"Results saved to: {results_path}")
    
    def plot_confusion_matrix(self, results_dir: str = './results'):
        """
        Plot and save confusion matrix.
        
        Args:
            results_dir: Directory to save plot
        """
        Path(results_dir).mkdir(parents=True, exist_ok=True)
        
        try:
            import matplotlib.pyplot as plt
            import seaborn as sns
        except ImportError:
            self.logger.warning("matplotlib or seaborn not installed, skipping confusion matrix plot.")
            return

        predictions = np.array(self.results['predictions'])
        targets = np.array(self.results['targets'])
        
        cm = confusion_matrix(targets, predictions)
        
        plt.figure(figsize=(8, 6))
        sns.heatmap(cm, annot=True, fmt='d', cmap='Blues',
                   xticklabels=self.class_names,
                   yticklabels=self.class_names,
                   cbar_kws={'label': 'Count'})
        plt.title('Confusion Matrix - Food Freshness Detection')
        plt.xlabel('Predicted Label')
        plt.ylabel('True Label')
        plt.tight_layout()
        
        plot_path = Path(results_dir) / 'confusion_matrix.png'
        plt.savefig(plot_path, dpi=300, bbox_inches='tight')
        plt.close()
        
        self.logger.info(f"Confusion matrix saved to: {plot_path}")
    
    def plot_roc_curve(self, results_dir: str = './results'):
        """
        Plot and save ROC curve.
        
        Args:
            results_dir: Directory to save plot
        """
        Path(results_dir).mkdir(parents=True, exist_ok=True)
        
        try:
            import matplotlib.pyplot as plt
        except ImportError:
            self.logger.warning("matplotlib not installed, skipping ROC curve plot.")
            return

        targets = np.array(self.results['targets'])
        probabilities = np.array(self.results['probabilities'])
        
        # For binary classification, use probability of positive class
        fpr, tpr, _ = roc_curve(targets, probabilities[:, 1])
        roc_auc = auc(fpr, tpr)
        
        plt.figure(figsize=(8, 6))
        plt.plot(fpr, tpr, color='darkorange', lw=2,
                label=f'ROC curve (AUC = {roc_auc:.3f})')
        plt.plot([0, 1], [0, 1], color='navy', lw=2, linestyle='--',
                label='Random Classifier')
        plt.xlim([0.0, 1.0])
        plt.ylim([0.0, 1.05])
        plt.xlabel('False Positive Rate')
        plt.ylabel('True Positive Rate')
        plt.title('ROC Curve - Food Freshness Detection')
        plt.legend(loc="lower right")
        plt.grid(alpha=0.3)
        plt.tight_layout()
        
        plot_path = Path(results_dir) / 'roc_curve.png'
        plt.savefig(plot_path, dpi=300, bbox_inches='tight')
        plt.close()
        
        self.logger.info(f"ROC curve saved to: {plot_path}")
    
    def generate_report(self, results_dir: str = './results'):
        """
        Generate classification report.
        
        Args:
            results_dir: Directory to save report
        """
        Path(results_dir).mkdir(parents=True, exist_ok=True)
        
        predictions = np.array(self.results['predictions'])
        targets = np.array(self.results['targets'])
        
        report = classification_report(
            targets, predictions,
            target_names=self.class_names,
            zero_division=0
        )
        
        report_path = Path(results_dir) / 'classification_report.txt'
        with open(report_path, 'w') as f:
            f.write("CLASSIFICATION REPORT\n")
            f.write("="*70 + "\n")
            f.write(report)
            f.write("\n" + "="*70 + "\n")
        
        self.logger.info(f"Classification report saved to: {report_path}")
        self.logger.info("\nClassification Report:")
        self.logger.info(report)

# ============================================================================
# Main Evaluation Script
# ============================================================================

def main():
    """Main evaluation function."""
    parser = argparse.ArgumentParser(description='Evaluate Food Freshness Detection Model')
    parser.add_argument('--model', type=str, required=True,
                       help='Path to model checkpoint')
    parser.add_argument('--config', type=str, default=None,
                       help='Path to config file')
    parser.add_argument('--data-dir', type=str, default='./data/processed',
                       help='Test data directory')
    parser.add_argument('--test-manifest', type=str, default=None,
                       help='Path to test manifest CSV (e.g. data/manifests/d1_test_manifest.csv)')
    parser.add_argument('--results-dir', type=str, default='./results',
                       help='Results directory')
    
    args = parser.parse_args()
    
    # Setup logger
    logger = setup_logger('ModelEvaluator')
    
    # Initialize evaluator
    evaluator = ModelEvaluator(args.model, args.config, logger)
    
    # Load test data
    try:
        if args.test_manifest:
            logger.info(f"Loading test data from manifest: {args.test_manifest}")
            test_loader = create_manifest_test_dataloader(
                test_manifest=args.test_manifest,
                batch_size=32,
                image_size=224
            )
        else:
            logger.info(f"Loading test data from directory: {args.data_dir}")
            test_loader = create_test_dataloader(
                data_dir=args.data_dir,
                batch_size=32,
                image_size=224,
                class_names=['fresh', 'rotten']
            )
    except Exception as e:
        logger.error(f"Error loading test data: {e}")
        sys.exit(1)
    
    # Evaluate
    evaluator.evaluate(test_loader)
    
    # Generate visualizations and reports
    evaluator.save_results(args.results_dir)
    evaluator.plot_confusion_matrix(args.results_dir)
    evaluator.plot_roc_curve(args.results_dir)
    evaluator.generate_report(args.results_dir)
    
    logger.info("\n" + "="*70)
    logger.info("Evaluation completed successfully!")
    logger.info(f"Results saved to: {args.results_dir}")
    logger.info("="*70)

if __name__ == '__main__':
    main()
