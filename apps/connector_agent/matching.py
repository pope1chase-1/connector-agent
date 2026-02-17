import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class ParsedRequirements:
    connector_type: Optional[str] = None
    pins: Optional[int] = None
    pitch_mm: Optional[float] = None
    current_a: Optional[float] = None
    voltage_v: Optional[float] = None
    mounting: Optional[str] = None
    features: List[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "connector_type": self.connector_type,
            "pins": self.pins,
            "pitch_mm": self.pitch_mm,
            "current_a": self.current_a,
            "voltage_v": self.voltage_v,
            "mounting": self.mounting,
            "features": self.features or [],
        }


def _first_float(pattern: str, text: str) -> Optional[float]:
    m = re.search(pattern, text, re.IGNORECASE)
    if not m:
        return None
    try:
        return float(m.group(1))
    except Exception:
        return None


def _first_int(pattern: str, text: str) -> Optional[int]:
    m = re.search(pattern, text, re.IGNORECASE)
    if not m:
        return None
    try:
        return int(m.group(1))
    except Exception:
        return None


def parse_requirements(requirements: str, title: str = "") -> ParsedRequirements:
    t = f"{title}\n{requirements}".strip()

    connector_type = None
    if re.search(r"\busb[\s\-]*c\b|\btype[\s\-]*c\b", t, re.IGNORECASE):
        connector_type = "USB-C"
    elif re.search(r"\busb[\s\-]*a\b", t, re.IGNORECASE):
        connector_type = "USB-A"
    elif re.search(r"\busb[\s\-]*micro\b", t, re.IGNORECASE):
        connector_type = "USB-Micro"
    elif re.search(r"\bhdmi\b", t, re.IGNORECASE):
        connector_type = "HDMI"
    elif re.search(r"\brj45\b|\bethernet\b", t, re.IGNORECASE):
        connector_type = "RJ45"

    pins = _first_int(r"(\d+)\s*pins?\b", t)
    pitch_mm = _first_float(r"(\d+(?:\.\d+)?)\s*mm\s*(?:pitch)?\b", t)
    current_a = _first_float(r"(\d+(?:\.\d+)?)\s*a\b", t)
    voltage_v = _first_float(r"(\d+(?:\.\d+)?)\s*v\b", t)

    mounting = None
    if re.search(r"\bsmt\b|\bsurface[\s\-]*mount\b", t, re.IGNORECASE):
        mounting = "SMT"
    elif re.search(r"\bthrough[\s\-]*hole\b|\btht\b", t, re.IGNORECASE):
        mounting = "THT"

    features = []
    for f in ["waterproof", "ip67", "ip68", "mid-mount", "top-mount", "right-angle", "vertical"]:
        if re.search(rf"\b{re.escape(f)}\b", t, re.IGNORECASE):
            features.append(f)

    return ParsedRequirements(
        connector_type=connector_type,
        pins=pins,
        pitch_mm=pitch_mm,
        current_a=current_a,
        voltage_v=voltage_v,
        mounting=mounting,
        features=features,
    )


def score_candidate(req: ParsedRequirements, cand: Dict[str, Any]) -> Tuple[float, Dict[str, Any]]:
    """
    cand is a normalized dict with fields like:
    {
      "connector_type": "...",
      "pins": 24,
      "pitch_mm": 0.5,
      "current_a": 5.0,
      "voltage_v": 20.0,
      "mounting": "SMT",
      "features": ["waterproof"],
      "source": "db" or "digikey",
      "raw": {...}
    }
    """

    score = 0.0
    reasons = []

    def add(points: float, reason: str):
        nonlocal score
        score += points
        reasons.append(reason)

    # Connector type (high weight)
    if req.connector_type and cand.get("connector_type"):
        if req.connector_type.lower() == str(cand["connector_type"]).lower():
            add(30, "connector_type exact match")
        else:
            add(-10, "connector_type mismatch")

    # Pins
    if req.pins is not None and cand.get("pins") is not None:
        if int(cand["pins"]) == int(req.pins):
            add(20, "pins exact match")
        else:
            add(-15, "pins mismatch")

    # Pitch
    if req.pitch_mm is not None and cand.get("pitch_mm") is not None:
        try:
            diff = abs(float(cand["pitch_mm"]) - float(req.pitch_mm))
            if diff <= 0.05:
                add(15, "pitch within 0.05mm")
            elif diff <= 0.15:
                add(8, "pitch within 0.15mm")
            else:
                add(-5, "pitch mismatch")
        except Exception:
            pass

    # Current
    if req.current_a is not None and cand.get("current_a") is not None:
        try:
            if float(cand["current_a"]) >= float(req.current_a):
                add(10, "current meets/exceeds requirement")
            else:
                add(-5, "current below requirement")
        except Exception:
            pass

    # Voltage
    if req.voltage_v is not None and cand.get("voltage_v") is not None:
        try:
            if float(cand["voltage_v"]) >= float(req.voltage_v):
                add(8, "voltage meets/exceeds requirement")
            else:
                add(-3, "voltage below requirement")
        except Exception:
            pass

    # Mounting
    if req.mounting and cand.get("mounting"):
        if req.mounting.lower() == str(cand["mounting"]).lower():
            add(8, "mounting match")
        else:
            add(-2, "mounting mismatch")

    # Features
    req_features = set((req.features or []))
    cand_features = set((cand.get("features") or []))
    common = req_features.intersection(cand_features)
    if common:
        add(2 * len(common), f"feature match: {', '.join(sorted(common))}")

    # Clamp score
    score = max(0.0, min(100.0, score))

    return score, {"reasons": reasons}
