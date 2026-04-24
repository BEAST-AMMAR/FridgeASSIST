
import os
import io
import time
import sys
from typing import List, Optional
import uvicorn
from fastapi import FastAPI, File, UploadFile, HTTPException, Form
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image
import shutil
from datetime import datetime

from contextlib import asynccontextmanager

# Add project root to sys.path
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

# Import our new modules
from src.predict import FreshnessPredictor
from src.notifications import NotificationManager

# Global variables
predictor: Optional[FreshnessPredictor] = None
notifier = NotificationManager()

# Paths
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# IMPORTANT: Point to the PyTorch model now
MODEL_PATH = os.path.join(BASE_DIR, '..', 'models', 'best_model.pt')
STATIC_DIR = os.path.join(BASE_DIR, 'static')
UPLOAD_DIR = os.path.join(BASE_DIR, '..', 'data', 'uploads')

# Ensure upload dir exists
os.makedirs(UPLOAD_DIR, exist_ok=True)

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    global predictor
    try:
        # Initialize the PyTorch Predictor
        # We pass a simpler config since the full config might be complex to load here
        # But predict.py handles defaults well.
        print(f"Loading PyTorch model from {MODEL_PATH}...")
        predictor = FreshnessPredictor(model_path=MODEL_PATH)
        print("[SUCCESS] Model loaded successfully!")
    except Exception as e:
        print(f"[ERROR] Failed to load model: {e}")
        print("Note: Ensure 'models/best_model.pt' exists. Run training if not.")
    
    yield
    # Shutdown
    print("Shutting down Fridge Helper...")

# Initialize App
app = FastAPI(title="Smart Fridge Hub", lifespan=lifespan)

# CORS for external IoT devices
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve Static Files (Frontend)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
# Serve Uploaded Images so frontend can display them
app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")

@app.get("/", response_class=HTMLResponse)
async def read_root():
    try:
        with open(os.path.join(STATIC_DIR, "index.html"), "r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return "Backend is running. Please verify static/index.html exists."

# ============================================================================
# API Endpoints
# ============================================================================

@app.get("/api/status")
async def get_status():
    return {
        "status": "online",
        "model_loaded": predictor is not None,
        "timestamp": datetime.now().isoformat()
    }

@app.post("/api/predict")
async def predict_image(file: UploadFile = File(...)):
    """
    Standard prediction endpoint for web upload.
    """
    if predictor is None:
        raise HTTPException(status_code=503, detail="Model not loaded")
    
    if not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="File provided is not an image.")

    try:
        # Save temp file
        file_location = os.path.join(UPLOAD_DIR, f"temp_{int(time.time())}_{file.filename}")
        with open(file_location, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        
        # Predict
        result = predictor.predict_single(file_location)
        
        # Clean up temp file (or keep it?) - let's keep it for now for the UI to show
        # Return result
        return {
            "prediction": result['prediction'],
            "confidence": result['confidence'],
            "recommendation": result['recommendation'],
            "detected_object": result['detected_object'],
            "rotten_percent": result['rotten_percent'],
            "image_path": f"/uploads/{os.path.basename(file_location)}"
        }

    except Exception as e:
        print(f"Prediction error: {e}")
        return {"status": "error", "message": str(e)}

@app.post("/api/inventory/add")
async def add_to_inventory(
    name: str = Form(...),
    status: str = Form(...),
    confidence: float = Form(...),
    image_url: str = Form(None)
):
    """Add item to inventory manually or after scan."""
    item = notifier.add_item(name, confidence, status, image_url)
    return item

@app.get("/api/inventory")
async def get_inventory():
    return notifier.get_inventory()

@app.delete("/api/inventory/{item_id}")
async def delete_item(item_id: int):
    notifier.remove_item(item_id)
    return {"status": "deleted"}

@app.get("/api/alerts")
async def get_alerts():
    return notifier.get_alerts()

@app.post("/api/alerts/clear")
async def clear_alerts():
    notifier.clear_alerts()
    return {"status": "cleared"}

# ============================================================================
# IoT Endpoints
# ============================================================================

@app.post("/api/iot/upload")
async def iot_upload(file: UploadFile = File(...), device_id: str = Form("unknown")):
    """
    Endpoint for ESP32-CAM or Simulation Script to upload images.
    """
    if predictor is None:
        return {"status": "error", "message": "Model not ready"}

    try:
        # 1. Save Image
        timestamp = int(time.time())
        filename = f"iot_{device_id}_{timestamp}.jpg"
        file_path = os.path.join(UPLOAD_DIR, filename)
        
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
            
        # 2. Analyze
        result = predictor.predict_single(file_path)
        
        # 3. Logic: In a real app, we'd identify WHICH item this is.
        # For this "Smart Hub" demo, we'll assume the camera checks the "General Fridge Status"
        # and we just log an alert if something is rotten.
        
        is_rotten = result['prediction'].lower() == 'rotten'
        confidence = result['confidence']
        
        if is_rotten and confidence > 0.8:
             notifier.add_alert(
                "IoT Monitor Alert",
                f"Camera detected a Rotten item! Confidence: {confidence:.0%}. Check the fridge.",
                "danger"
            )
        
        return {
            "status": "processed",
            "prediction": result['prediction'],
            "confidence": confidence
        }

    except Exception as e:
        print(f"IoT Error: {e}")
        return {"status": "error", "message": str(e)}

if __name__ == "__main__":
    uvicorn.run("src.main:app", host="0.0.0.0", port=8000, reload=False)
