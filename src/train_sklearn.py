
import os
import numpy as np
from pathlib import Path
from PIL import Image
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import classification_report, accuracy_score, confusion_matrix
import joblib
import matplotlib.pyplot as plt
import seaborn as sns

def load_data(data_dir):
    images = []
    labels = []
    class_names = ['fresh', 'rotten']
    class_to_idx = {name: i for i, name in enumerate(class_names)}
    
    print("Loading data...")
    for class_name in class_names:
        class_dir = Path(data_dir) / class_name
        idx = class_to_idx[class_name]
        
        for img_path in class_dir.glob('**/*.jpg'): # Recursive just in case
            try:
                img = Image.open(img_path).convert('RGB')
                img = img.resize((64, 64)) # Resize small for speed
                # Flatten
                img_array = np.array(img).flatten()
                images.append(img_array)
                labels.append(idx)
            except Exception as e:
                print(f"Skipping {img_path}: {e}")
                
    return np.array(images), np.array(labels), class_names

def train():
    data_dir = "./data/processed"
    X, y, class_names = load_data(data_dir)
    
    print(f"Loaded {len(X)} images.")
    
    # Split
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)
    
    # Train
    print("Training Random Forest...")
    clf = RandomForestClassifier(n_estimators=100, n_jobs=-1, random_state=42)
    clf.fit(X_train, y_train)
    
    # Evaluate
    print("Evaluating...")
    y_pred = clf.predict(X_test)
    acc = accuracy_score(y_test, y_pred)
    print(f"Accuracy: {acc:.4f}")
    print(classification_report(y_test, y_pred, target_names=class_names))
    
    # Save
    os.makedirs('models', exist_ok=True)
    joblib.dump(clf, 'models/rf_model.pkl')
    print("Model saved to models/rf_model.pkl")
    
    # Plot Confusion Matrix
    cm = confusion_matrix(y_test, y_pred)
    plt.figure(figsize=(8, 6))
    sns.heatmap(cm, annot=True, fmt='d', cmap='Blues', xticklabels=class_names, yticklabels=class_names)
    plt.xlabel('Predicted')
    plt.ylabel('Actual')
    plt.title('Confusion Matrix (Random Forest)')
    os.makedirs('results', exist_ok=True)
    plt.savefig('results/confusion_matrix_rf.png')
    print("Results saved.")

if __name__ == "__main__":
    train()
