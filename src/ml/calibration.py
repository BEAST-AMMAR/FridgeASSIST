import math
from typing import Dict, List, Tuple, Optional
from .domain_types import FreshLabel, ConfidenceWord, Assessment

def sigmoid(x: float) -> float:
    """Stable sigmoid implementation."""
    if x >= 0:
        z = math.exp(-x)
        return 1 / (1 + z)
    else:
        z = math.exp(x)
        return z / (1 + z)

def get_confidence_word(p_spoiled: float) -> ConfidenceWord:
    """Map calibrated probability of spoilage to a user-facing confidence word."""
    distance_from_center = abs(p_spoiled - 0.5)
    if distance_from_center >= 0.40:    # p >= 0.90 or p <= 0.10
        return ConfidenceWord.SURE
    elif distance_from_center >= 0.25:  # p >= 0.75 or p <= 0.25
        return ConfidenceWord.LIKELY
    elif distance_from_center >= 0.10:  # p >= 0.60 or p <= 0.40
        return ConfidenceWord.GUESS
    else:
        return ConfidenceWord.NOT_SURE

class Calibrator:
    """
    Temperature Scaling Calibrator with asymmetric thresholds.
    Favors high recall for spoiled produce to avoid falsely telling users spoiled food is fresh.
    """
    def __init__(
        self,
        default_temp: float = 1.0,
        default_tau_high: float = 0.75,
        default_tau_low: float = 0.25,
        temperatures: Optional[Dict[str, float]] = None,
        tau_high_map: Optional[Dict[str, float]] = None,
        tau_low_map: Optional[Dict[str, float]] = None,
        model_version: str = "v2.0.0"
    ):
        self.default_temp = default_temp
        self.default_tau_high = default_tau_high
        self.default_tau_low = default_tau_low
        self.temperatures = temperatures or {}
        self.tau_high_map = tau_high_map or {}
        self.tau_low_map = tau_low_map or {}
        self.model_version = model_version

    def calibrate(self, logit: float, group: str = "default") -> float:
        """Apply temperature scaling to raw logit and return calibrated probability of spoilage."""
        T = self.temperatures.get(group, self.default_temp)
        if T <= 0:
            T = 1.0
        return sigmoid(logit / T)

    def assess_freshness(self, logit: float, group: str = "default") -> Assessment:
        """
        Produce a calibrated Assessment containing:
        - FreshLabel (looks_fresh, looks_spoiled, or not_sure)
        - Calibrated p_spoiled rounded to 2 decimals
        - ConfidenceWord
        """
        p = self.calibrate(logit, group)
        tau_high = self.tau_high_map.get(group, self.default_tau_high)
        tau_low = self.tau_low_map.get(group, self.default_tau_low)

        if p >= tau_high:
            label = FreshLabel.SPOILED
        elif p <= tau_low:
            label = FreshLabel.FRESH
        else:
            label = FreshLabel.UNSURE

        conf_word = get_confidence_word(p)

        return Assessment(
            label=label,
            p_spoiled=round(p, 4),
            confidence_word=conf_word,
            model_version=self.model_version
        )

    def predict_freshness(
        self,
        prob_fresh: float = 0.85,
        logit: Optional[float] = None,
        group: str = "default"
    ) -> Assessment:
        """
        Accepts prob_fresh or raw logit, converts to logit if needed, and returns calibrated Assessment.
        """
        if logit is None:
            p_f = max(0.0001, min(0.9999, prob_fresh))
            p_s = 1.0 - p_f
            logit = math.log(p_s / (1.0 - p_s))
        return self.assess_freshness(logit, group=group)

def compute_ece(probs: List[float], labels: List[int], n_bins: int = 10) -> float:
    """
    Compute Expected Calibration Error (ECE).
    probs: predicted probability of positive class (spoiled)
    labels: binary ground truth (1 for spoiled, 0 for fresh)
    """
    if not probs or not labels or len(probs) != len(labels):
        return 0.0

    total_samples = len(probs)
    bin_size = 1.0 / n_bins
    ece = 0.0

    for i in range(n_bins):
        bin_lower = i * bin_size
        bin_upper = (i + 1) * bin_size

        # Find items in bin
        bin_indices = [
            idx for idx, p in enumerate(probs)
            if (bin_lower <= p < bin_upper) or (i == n_bins - 1 and bin_lower <= p <= bin_upper)
        ]

        if not bin_indices:
            continue

        bin_count = len(bin_indices)
        bin_probs = [probs[idx] for idx in bin_indices]
        bin_labels = [labels[idx] for idx in bin_indices]

        avg_confidence = sum(bin_probs) / bin_count
        avg_accuracy = sum(bin_labels) / bin_count

        ece += (bin_count / total_samples) * abs(avg_confidence - avg_accuracy)

    return round(ece, 4)
