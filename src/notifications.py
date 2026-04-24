import datetime
from typing import List, Dict, Optional
import json
import os

class NotificationManager:
    """
    Manages notifications and inventory state for the Smart Fridge.
    """
    def __init__(self, storage_file: str = "data/inventory.json"):
        self.alerts: List[Dict] = []
        self.inventory: List[Dict] = []
        self.storage_file = storage_file
        self.ensure_storage()
        self.load_data()

    def ensure_storage(self):
        """Ensure storage directory exists."""
        os.makedirs(os.path.dirname(self.storage_file), exist_ok=True)

    def load_data(self):
        """Load inventory from JSON file."""
        if os.path.exists(self.storage_file):
            try:
                with open(self.storage_file, 'r') as f:
                    data = json.load(f)
                    self.inventory = data.get('inventory', [])
                    self.alerts = data.get('alerts', [])
            except Exception as e:
                print(f"Error loading data: {e}")
                self.inventory = []
                self.alerts = []

    def save_data(self):
        """Save inventory to JSON file."""
        try:
            with open(self.storage_file, 'w') as f:
                json.dump({
                    "inventory": self.inventory,
                    "alerts": self.alerts
                }, f, indent=4)
        except Exception as e:
            print(f"Error saving data: {e}")

    def add_alert(self, title: str, message: str, level: str = "info"):
        """Add a new alert."""
        alert = {
            "id": len(self.alerts) + 1,
            "title": title,
            "message": message,
            "level": level,  # info, warning, danger
            "timestamp": datetime.datetime.now().isoformat()
        }
        self.alerts.insert(0, alert)  # Newest first
        # Keep only last 50 alerts
        if len(self.alerts) > 50:
            self.alerts = self.alerts[:50]
        self.save_data()
        return alert

    def get_alerts(self) -> List[Dict]:
        """Get all alerts."""
        return self.alerts

    def clear_alerts(self):
        """Clear all alerts."""
        self.alerts = []
        self.save_data()

    def add_item(self, item_name: str, confidence: float, freshness_status: str, image_path: str = None):
        """Add item to inventory."""
        item = {
            "id": len(self.inventory) + 1,
            "name": item_name,
            "status": freshness_status,
            "confidence": confidence,
            "image": image_path,
            "added_at": datetime.datetime.now().isoformat(),
            "last_checked": datetime.datetime.now().isoformat()
        }
        self.inventory.insert(0, item)
        self.save_data()
        
        # Trigger alert if item is rotten upon entry
        if freshness_status.lower() == "rotten":
            self.add_alert(
                "Spoiled Item Detected", 
                f"Warning: The {item_name} you just added seems to be spoiled ({confidence:.1%} confidence).", 
                "danger"
            )
        else:
            self.add_alert(
                "New Item Added",
                f"{item_name} was added to the fridge. Status: {freshness_status}",
                "success"
            )
        return item

    def get_inventory(self) -> List[Dict]:
        return self.inventory

    def remove_item(self, item_id: int):
        self.inventory = [i for i in self.inventory if i['id'] != item_id]
        self.save_data()

    def update_item_status(self, item_id: int, status: str, confidence: float):
        for item in self.inventory:
            if item['id'] == item_id:
                old_status = item['status']
                item['status'] = status
                item['confidence'] = confidence
                item['last_checked'] = datetime.datetime.now().isoformat()
                
                # Check for status change to rotten
                if old_status.lower() == 'fresh' and status.lower() == 'rotten':
                    self.add_alert(
                        "Freshness Alert!",
                        f"Your {item['name']} has started to spoil! Please consume or remove it.",
                        "danger"
                    )
                self.save_data()
                return item
        return None
