
import torch
import os
import sys

# Hardcode project root for robustness
project_root = r"f:\onedrive backup\OneDrive\Desktop\fridge helper"
sys.path.append(project_root)

try:
    from src.cnn_model import create_model
except ImportError:
    # Try appending src directly if root fails
    sys.path.append(os.path.join(project_root, 'src'))
    try:
        from cnn_model import create_model
    except ImportError as e:
        print(f"Failed to import create_model: {e}")
        sys.exit(1)

def create_dummy():
    try:
        model = create_model('FreshnessCNN')
        
        # Save dummy checkpoint
        checkpoint = {
            'model_state_dict': model.state_dict(),
            'config': {
                'model_name': 'FreshnessCNN',
                'num_classes': 2
            },
            'epoch': 0,
            'best_val_acc': 0.0
        }
        
        os.makedirs('models', exist_ok=True)
        save_path = os.path.join(project_root, 'models', 'demo_model.pth')
        torch.save(checkpoint, save_path)
        print(f"Dummy model saved to {save_path}")
    except Exception as e:
        print(f"Error creating dummy model: {e}")
        sys.exit(1)

if __name__ == "__main__":
    create_dummy()
