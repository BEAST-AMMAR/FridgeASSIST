
import os
import argparse
import joblib
import numpy as np
from PIL import Image

def predict(image_path, model_path):
    print(f"Loading model from {model_path}...")
    try:
        clf = joblib.load(model_path)
    except FileNotFoundError:
        print("Model file not found. Please train first.")
        return

    print(f"Processing image {image_path}...")
    try:
        img = Image.open(image_path).convert('RGB')
        img = img.resize((64, 64))
        img_array = np.array(img).flatten().reshape(1, -1)
        
        prediction = clf.predict(img_array)[0]
        probs = clf.predict_proba(img_array)[0]
        
        class_names = ['fresh', 'rotten']
        result = class_names[prediction]
        confidence = probs[prediction]
        
        print("-" * 30)
        print(f"PREDICTION: {result.upper()}")
        print(f"Confidence: {confidence:.2%}")
        print("-" * 30)
        
    except Exception as e:
        print(f"Error predicting: {e}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument('--image', required=True, help='Path to image')
    parser.add_argument('--model', default='models/rf_model.pkl', help='Path to model')
    args = parser.parse_args()
    
    predict(args.image, args.model)
