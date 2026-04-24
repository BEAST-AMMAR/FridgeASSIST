#!/usr/bin/env python
# ============================================================================
# src/predict.py - Inference Script for Food Freshness Detection
# ============================================================================

import sys
import torch
import numpy as np
from pathlib import Path
import cv2
from PIL import Image
import argparse
import json
from torchvision.models import mobilenet_v3_small, MobileNet_V3_Small_Weights

sys.path.insert(0, str(Path(__file__).parent.parent))
from src.models.cnn_model import create_model
from src.dataset.dataloader import get_val_test_transforms
from src.utils import setup_logger, get_device, load_model, validate_image_path

# ============================================================================
# Predictor Class
# ============================================================================

class FreshnessPredictor:
    """
    Predictor class for making inferences on food freshness.
    
    Handles:
    - Single image prediction (Freshness + Object Type)
    - Batch prediction
    - Confidence score computation
    - Visualization of results
    """
    
    def __init__(self, model_path: str, config_path: str = None, logger=None):
        """
        Initialize predictor.
        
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
        
        # 1. Load Freshness Model
        self.model = create_model(
            model_name=self.config['model_name'],
            num_classes=self.config['num_classes'],
            device=str(self.device)
        )
        load_model(self.model, model_path, device=self.device)
        self.logger.info(f"Freshness Model loaded from: {model_path}")
        
        # 2. Load Object Detection Model (MobileNetV3)
        try:
            self.logger.info("Loading Object Detection Model (MobileNetV3)...")
            weights = MobileNet_V3_Small_Weights.DEFAULT
            self.obj_model = mobilenet_v3_small(weights=weights).to(self.device)
            self.obj_model.eval()
            self.obj_categories = weights.meta["categories"]
            self.obj_transform = weights.transforms()
            self.logger.info("Object Detection Model Ready")
        except Exception as e:
            self.logger.error(f"Failed to load object model: {e}")
            self.obj_model = None

        # Get transforms (for freshness model)
        self.transform = get_val_test_transforms(self.config['image_size'])
    
    def predict_single(self, image_path: str) -> dict:
        """
        Predict freshness for a single image.
        
        Args:
            image_path: Path to image file
            
        Returns:
            Dictionary with prediction results
        """
        # Validate image
        validate_image_path(image_path)
        
        # Load image
        image = Image.open(image_path).convert('RGB')
        
        # --- A. Object Detection ---
        detected_object = "Unknown Item"
        if self.obj_model:
            try:
                obj_tensor = self.obj_transform(image).unsqueeze(0).to(self.device)
                with torch.no_grad():
                    obj_output = self.obj_model(obj_tensor).squeeze(0).softmax(0)
                    class_id = obj_output.argmax().item()
                    detected_object = self.obj_categories[class_id]
                    # Simple text clean up (e.g., "Granny Smith" -> "Apple (Granny Smith)")
                    if 'apple' in detected_object.lower(): detected_object = 'Apple'
                    elif 'banana' in detected_object.lower(): detected_object = 'Banana'
                    elif 'orange' in detected_object.lower(): detected_object = 'Orange'
            except Exception as e:
                self.logger.error(f"Object detection failed: {e}")

        # --- B. Freshness Detection ---
        image_tensor = self.transform(image).unsqueeze(0).to(self.device)
        self.model.eval()
        with torch.no_grad():
            outputs = self.model(image_tensor)
            probabilities = torch.softmax(outputs, dim=1)
            prediction = torch.argmax(probabilities, dim=1)
        
        # Extract results
        pred_class = prediction.item()
        pred_label = self.class_names[pred_class]
        confidence = probabilities[0, pred_class].item()
        
        # Rotten Score Calculation
        # If class is Rotten (1), score is confidence.
        # If class is Fresh (0), rotten score is 1 - confidence.
        rotten_prob = probabilities[0, 1].item()
        rotten_percent = rotten_prob * 100
        
        all_probs = {self.class_names[i]: float(probabilities[0, i]) 
                    for i in range(len(self.class_names))}
        
        result = {
            'image_path': str(image_path),
            'prediction': pred_label,
            'confidence': confidence,
            'probabilities': all_probs,
            'detected_object': detected_object,
            'rotten_percent': round(rotten_percent, 1),
            'recommendation': self._get_recommendation(pred_label, confidence)
        }
        
        return result
    
    def predict_batch(self, image_paths: list) -> list:
        """
        Predict freshness for multiple images.
        
        Args:
            image_paths: List of image file paths
            
        Returns:
            List of prediction results
        """
        results = []
        for image_path in image_paths:
            try:
                result = self.predict_single(image_path)
                results.append(result)
                self.logger.info(f"✓ {Path(image_path).name}: {result['prediction']} "
                               f"({result['confidence']:.2%})")
            except Exception as e:
                self.logger.error(f"✗ Error predicting {image_path}: {e}")
                results.append({
                    'image_path': str(image_path),
                    'error': str(e)
                })
        
        return results
    
    def _get_recommendation(self, label: str, confidence: float) -> str:
        """
        Get recommendation based on prediction.
        
        Args:
            label: Predicted class label
            confidence: Prediction confidence
            
        Returns:
            Recommendation string
        """
        if label == 'Fresh':
            if confidence > 0.95:
                return "✓ Safe to consume - High confidence (>95%)"
            elif confidence > 0.85:
                return "✓ Likely safe to consume (85-95% confidence)"
            else:
                return "⚠ Probably fresh, but manually verify"
        else:  # Rotten
            if confidence > 0.95:
                return "✗ Do not consume - High confidence (>95%)"
            elif confidence > 0.85:
                return "✗ Likely spoiled (85-95% confidence)"
            else:
                return "⚠ Probably rotten, but manually verify"
    
    def predict_from_camera(self, duration: int = 10):
        """
        Predict freshness from webcam feed.
        
        Args:
            duration: Duration to capture frames (seconds)
        """
        cap = cv2.VideoCapture(0)
        
        if not cap.isOpened():
            self.logger.error("Cannot open webcam")
            return
        
        self.logger.info(f"Starting webcam prediction for {duration} seconds...")
        self.logger.info("Press 'q' to quit early")
        
        frame_count = 0
        start_time = cv2.getTickCount()
        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        frames_to_capture = int(duration * fps)
        
        while frame_count < frames_to_capture:
            ret, frame = cap.read()
            
            if not ret:
                break
            
            # Prepare frame for model
            frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            image = Image.fromarray(frame_rgb)
            image_tensor = self.transform(image).unsqueeze(0).to(self.device)
            
            # Predict
            self.model.eval()
            with torch.no_grad():
                outputs = self.model(image_tensor)
                probabilities = torch.softmax(outputs, dim=1)
                prediction = torch.argmax(probabilities, dim=1)
            
            pred_label = self.class_names[prediction.item()]
            confidence = probabilities[0, prediction.item()].item()
            
            # Display on frame
            color = (0, 255, 0) if pred_label == 'Fresh' else (0, 0, 255)
            text = f"{pred_label} ({confidence:.2%})"
            cv2.putText(frame, text, (10, 30), cv2.FONT_HERSHEY_SIMPLEX,
                       1, color, 2, cv2.LINE_AA)
            
            cv2.imshow('Food Freshness Detection', frame)
            
            if cv2.waitKey(1) & 0xFF == ord('q'):
                break
            
            frame_count += 1
        
        cap.release()
        cv2.destroyAllWindows()
        self.logger.info("Webcam prediction completed")
    
    def save_predictions(self, results: list, output_path: str = './results/predictions.json'):
        """
        Save predictions to JSON file.
        
        Args:
            results: List of prediction results
            output_path: Path to save results
        """
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        
        with open(output_path, 'w') as f:
            json.dump(results, f, indent=4)
        
        self.logger.info(f"Predictions saved to: {output_path}")

# ============================================================================
# Main Prediction Script
# ============================================================================

def main():
    """Main prediction function."""
    parser = argparse.ArgumentParser(description='Predict Food Freshness')
    parser.add_argument('--model', type=str, required=True,
                       help='Path to model checkpoint')
    parser.add_argument('--config', type=str, default=None,
                       help='Path to config file')
    parser.add_argument('--image', type=str, default=None,
                       help='Path to single image')
    parser.add_argument('--images-dir', type=str, default=None,
                       help='Directory containing images')
    parser.add_argument('--camera', action='store_true',
                       help='Use webcam for prediction')
    parser.add_argument('--duration', type=int, default=10,
                       help='Duration for camera prediction (seconds)')
    parser.add_argument('--output', type=str, default='./results/predictions.json',
                       help='Output file for predictions')
    
    args = parser.parse_args()
    
    # Setup logger
    logger = setup_logger('FreshnessPredictor')
    
    # Initialize predictor
    predictor = FreshnessPredictor(args.model, args.config, logger)
    
    # Perform prediction based on input
    if args.camera:
        predictor.predict_from_camera(args.duration)
    elif args.image:
        result = predictor.predict_single(args.image)
        logger.info("\n" + "="*70)
        logger.info("PREDICTION RESULT")
        logger.info("="*70)
        logger.info(f"Image: {result['image_path']}")
        logger.info(f"Prediction: {result['prediction']}")
        logger.info(f"Confidence: {result['confidence']:.2%}")
        logger.info(f"Probabilities: {result['probabilities']}")
        logger.info(f"Recommendation: {result['recommendation']}")
        logger.info("="*70)
        predictor.save_predictions([result], args.output)
    elif args.images_dir:
        image_paths = []
        image_dir = Path(args.images_dir)
        for ext in ['*.jpg', '*.jpeg', '*.png']:
            image_paths.extend(image_dir.glob(ext))
        
        results = predictor.predict_batch(image_paths)
        predictor.save_predictions(results, args.output)
        
        logger.info(f"\nPredictions completed for {len(results)} images")
    else:
        parser.print_help()

if __name__ == '__main__':
    main()
