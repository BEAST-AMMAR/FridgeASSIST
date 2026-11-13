"""
FridgeASSIST 2.0 — Multi-Item Shelf Detector
Detects multiple food and produce items on refrigerator shelves or grocery surfaces,
extracts individual item crops, and coordinates multi-item proposal generation.
"""

import io
import cv2
import numpy as np
from PIL import Image
from typing import List, Dict, Any, Tuple, Optional


class ShelfItemDetector:
    """
    Detects multiple items on refrigerator shelves using computer vision
    saliency, adaptive color segmentation, contour clustering, and non-maximum suppression (NMS).
    """

    def __init__(
        self,
        min_box_size: int = 56,
        max_box_ratio: float = 3.5,
        nms_iou_threshold: float = 0.35,
        max_proposals: int = 8
    ):
        self.min_box_size = min_box_size
        self.max_box_ratio = max_box_ratio
        self.nms_iou_threshold = nms_iou_threshold
        self.max_proposals = max_proposals

    def detect_shelf_items(self, image_bytes: bytes) -> List[Dict[str, Any]]:
        """
        Detects distinct candidate items on a shelf from JPEG/PNG image bytes.
        Returns a list of candidate items with bounding boxes and crop image bytes.
        """
        # Decode image via OpenCV
        nparr = np.frombuffer(image_bytes, np.uint8)
        img_bgr = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if img_bgr is None:
            return []

        h, w = img_bgr.shape[:2]
        boxes = self._extract_candidate_boxes(img_bgr)

        # If no distinct multiple regions found, return the full image crop
        if not boxes:
            return [{
                "box": [0, 0, w, h],
                "confidence": 1.0,
                "crop_bytes": image_bytes,
                "is_full_frame": True
            }]

        # Crop each detected bounding box
        detected_crops = []
        for (bx, by, bw, bh), conf in boxes[:self.max_proposals]:
            # Add small padding around the detected box (5%)
            pad_x = int(bw * 0.05)
            pad_y = int(bh * 0.05)
            x1 = max(0, bx - pad_x)
            y1 = max(0, by - pad_y)
            x2 = min(w, bx + bw + pad_x)
            y2 = min(h, by + bh + pad_y)

            crop_bgr = img_bgr[y1:y2, x1:x2]
            if crop_bgr.size == 0 or (x2 - x1) < self.min_box_size or (y2 - y1) < self.min_box_size:
                continue

            success, encoded_jpg = cv2.imencode(".jpg", crop_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
            if success:
                detected_crops.append({
                    "box": [int(x1), int(y1), int(x2 - x1), int(y2 - y1)],
                    "confidence": float(conf),
                    "crop_bytes": encoded_jpg.tobytes(),
                    "is_full_frame": False
                })

        # If all crops were filtered out, fallback to full frame
        if not detected_crops:
            detected_crops.append({
                "box": [0, 0, w, h],
                "confidence": 1.0,
                "crop_bytes": image_bytes,
                "is_full_frame": True
            })

        return detected_crops

    def _extract_candidate_boxes(self, img_bgr: np.ndarray) -> List[Tuple[Tuple[int, int, int, int], float]]:
        """
        Extracts salient candidate regions using edge detection, saturation thresholding,
        and contour filtering followed by NMS.
        """
        h, w = img_bgr.shape[:2]
        min_area = self.min_box_size * self.min_box_size
        max_area = int((h * w) * 0.85)

        # Convert to HSV and Grayscale
        hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
        gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)

        # 1. Edge-based Saliency Map
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        edges = cv2.Canny(blurred, 40, 140)

        # 2. Saturation Map (produce items stand out from white/gray fridge walls)
        sat = hsv[:, :, 1]
        _, sat_thresh = cv2.threshold(sat, 35, 255, cv2.THRESH_BINARY)

        # Combine edges and chromatic saturation
        combined = cv2.bitwise_or(edges, sat_thresh)

        # Morphological Closing to merge broken contours of a single fruit/veg
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
        closed = cv2.morphologyEx(combined, cv2.MORPH_CLOSE, kernel)

        # Find contours
        contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        raw_boxes = []

        for cnt in contours:
            area = cv2.contourArea(cnt)
            if area < min_area or area > max_area:
                continue

            bx, by, bw, bh = cv2.boundingRect(cnt)
            aspect_ratio = max(bw / max(1, bh), bh / max(1, bw))
            if aspect_ratio > self.max_box_ratio:
                continue

            # Confidence estimated from saturation density and contour solidity
            solidity = float(area) / max(1, bw * bh)
            conf = min(0.99, 0.5 + (solidity * 0.4))
            raw_boxes.append(((bx, by, bw, bh), conf))

        # Apply Non-Maximum Suppression (NMS)
        return self._apply_nms(raw_boxes)

    def _apply_nms(
        self, boxes_with_conf: List[Tuple[Tuple[int, int, int, int], float]]
    ) -> List[Tuple[Tuple[int, int, int, int], float]]:
        """Suppresses heavily overlapping bounding boxes."""
        if not boxes_with_conf:
            return []

        # Sort by confidence descending
        boxes_with_conf.sort(key=lambda x: x[1], reverse=True)
        picked = []

        while boxes_with_conf:
            current = boxes_with_conf.pop(0)
            picked.append(current)

            remaining = []
            for other in boxes_with_conf:
                iou = self._compute_iou(current[0], other[0])
                if iou < self.nms_iou_threshold:
                    remaining.append(other)
            boxes_with_conf = remaining

        return picked

    @staticmethod
    def _compute_iou(boxA: Tuple[int, int, int, int], boxB: Tuple[int, int, int, int]) -> float:
        xA = max(boxA[0], boxB[0])
        yA = max(boxA[1], boxB[1])
        xB = min(boxA[0] + boxA[2], boxB[0] + boxB[2])
        yB = min(boxA[1] + boxA[3], boxB[1] + boxB[3])

        interW = max(0, xB - xA)
        interH = max(0, yB - yA)
        interArea = interW * interH

        boxAArea = boxA[2] * boxA[3]
        boxBArea = boxB[2] * boxB[3]

        denom = float(boxAArea + boxBArea - interArea)
        if denom <= 0:
            return 0.0
        return interArea / denom
