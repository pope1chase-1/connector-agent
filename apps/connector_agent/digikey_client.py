import os
import time
import re
import requests
from typing import Any, Dict, List, Optional

# ----------------------------
# Digi-Key API config
# ----------------------------

CLIENT_ID = os.environ.get("DIGIKEY_CLIENT_ID")
CLIENT_SECRET = os.environ.get("DIGIKEY_CLIENT_SECRET")

TOKEN_URL = "https://api.digikey.com/v1/oauth2/token"
SEARCH_URL = "https://api.digikey.com/products/v4/search/keyword"

# Simple in-memory token cache
_token_cache = {
    "access_token": None,
    "expires_at": 0
}


# ----------------------------
# Auth
# ----------------------------

def get_access_token() -> str:
    """Fetch or reuse access token for Digi-Key API."""
    now = time.time()
    if _token_cache["access_token"] and now < _token_cache["expires_at"]:
        return _token_cache["access_token"]

    if not CLIENT_ID or not CLIENT_SECRET:
        raise RuntimeError("DIGIKEY_CLIENT_ID or DIGIKEY_CLIENT_SECRET not set in environment")

    data = {"grant_type": "client_credentials"}
    r = requests.post(TOKEN_URL, auth=(CLIENT_ID, CLIENT_SECRET), data=data)

    if r.status_code != 200:
        raise RuntimeError(f"Token error {r.status_code}: {r.text}")

    token_info = r.json()
    access_token = token_info["access_token"]
    expires_in = token_info.get("expires_in", 600)

    _token_cache["access_token"] = access_token
    _token_cache["expires_at"] = time.time() + expires_in - 10  # buffer

    return access_token


# ----------------------------
# Helpers: parsing
# ----------------------------

def _safe_str(x) -> str:
    return "" if x is None else str(x).strip()

def _lower(x) -> str:
    return _safe_str(x).lower()

def _extract_first_float(text: str) -> Optional[float]:
    if not text:
        return None
    m = re.search(r"(\d+(?:\.\d+)?)", text)
    if not m:
        return None
    try:
        return float(m.group(1))
    except Exception:
        return None

def _extract_pins_from_text(text: str) -> Optional[int]:
    """
    Handles:
      - "2 Position"
      - "10 Positions"
      - "20pos"
      - "6-pin"
      - "8 pin"
    """
    if not text:
        return None

    patterns = [
        r"(\d+)\s*positions?",
        r"(\d+)\s*pos\b",
        r"(\d+)\s*pin\b",
        r"(\d+)\s*pins\b",
        r"(\d+)\s*contact",
        r"(\d+)\s*circuits?",
    ]
    for p in patterns:
        m = re.search(p, text, re.IGNORECASE)
        if m:
            try:
                return int(m.group(1))
            except Exception:
                pass
    return None

def _extract_pitch_mm(text: str) -> Optional[float]:
    """
    Handles:
      - "2.54mm"
      - "0.5 mm"
      - "Pitch 1.25mm"
      - "1.27 mm"
    """
    if not text:
        return None

    # Explicit pitch
    m = re.search(r"pitch[:\s]*([0-9]+(?:\.[0-9]+)?)\s*mm", text, re.IGNORECASE)
    if m:
        return float(m.group(1))

    # Generic "X mm"
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*mm", text, re.IGNORECASE)
    if m:
        val = float(m.group(1))
        # avoid false positives like "10 mm length"
        # pitch is almost always <= 5mm for most connectors
        if 0.2 <= val <= 5.08:
            return val
    return None

def _extract_rows(text: str) -> Optional[int]:
    if not text:
        return None
    m = re.search(r"(\d+)\s*rows?", text, re.IGNORECASE)
    if m:
        try:
            return int(m.group(1))
        except Exception:
            return None
    # common shorthand
    if re.search(r"\bdual\b|\bdouble\b", text, re.IGNORECASE):
        return 2
    if re.search(r"\bsingle\b", text, re.IGNORECASE):
        return 1
    return None

def _guess_gender(text: str) -> Optional[str]:
    t = _lower(text)
    if "receptacle" in t or "female" in t or "socket" in t:
        return "female"
    if "plug" in t or "male" in t or "header" in t:
        return "male"
    return None

def _guess_mounting(text: str) -> Optional[str]:
    t = _lower(text)
    if "through hole" in t or "tht" in t:
        return "through_hole"
    if "surface mount" in t or "smd" in t or "smt" in t:
        return "smd"
    if "panel mount" in t:
        return "panel_mount"
    if "free hanging" in t or "cable mount" in t:
        return "cable_mount"
    return None

def _guess_connector_family(text: str) -> str:
    """
    Broad family classification.
    This is intentionally coarse but works across all connector types.
    """
    t = _lower(text)

    # USB
    if "usb-c" in t or "usb type-c" in t:
        return "usb_c"
    if "usb-a" in t or "usb type-a" in t:
        return "usb_a"
    if "micro usb" in t:
        return "micro_usb"

    # FFC/FPC
    if "ffc" in t or "fpc" in t:
        return "ffc_fpc"

    # Board-to-board / mezzanine
    if "mezzanine" in t or "board-to-board" in t or "board to board" in t:
        return "board_to_board"

    # JST / Molex wire-to-board-ish
    if "jst" in t:
        return "jst"
    if "molex" in t:
        return "molex"

    # D-Sub
    if "d-sub" in t or "dsub" in t or "d sub" in t:
        return "dsub"

    # Circular / M8 / M12
    if re.search(r"\bm8\b", t) or re.search(r"\bm12\b", t) or "circular" in t:
        return "circular"

    # RF coax
    if "sma" in t or "u.fl" in t or "ufl" in t or "coax" in t or "rf" in t:
        return "rf_coax"

    # Terminal blocks
    if "terminal block" in t:
        return "terminal_block"

    # Generic headers
    if "header" in t:
        return "header"

    # Generic
    return "unknown"


def _get_param_value(product: Dict[str, Any], param_name: str) -> Optional[str]:
    """
    Digi-Key products often contain:
      product["Parameters"] = [{"Parameter": "...", "Value": "..."}]
    """
    params = product.get("Parameters") or []
    for p in params:
        if _lower(p.get("Parameter")) == _lower(param_name):
            return _safe_str(p.get("Value"))
    return None


# ----------------------------
# Normalizer
# ----------------------------

def normalize_digikey_product(product: Dict[str, Any]) -> Dict[str, Any]:
    """
    Converts a Digi-Key Product object into a consistent schema
    your matcher/scorer can use across connector types.
    """

    desc = _safe_str(product.get("Description"))
    dk_pn = _safe_str(product.get("DigiKeyPartNumber"))
    mfr_pn = _safe_str(product.get("ManufacturerPartNumber"))

    manufacturer = ""
    if product.get("Manufacturer"):
        manufacturer = _safe_str(product["Manufacturer"].get("Name"))

    # Pull useful parameter fields
    positions_val = _get_param_value(product, "Number of Positions") or _get_param_value(product, "Positions")
    pitch_val = _get_param_value(product, "Pitch")
    rows_val = _get_param_value(product, "Number of Rows")
    mounting_val = _get_param_value(product, "Mounting Type")
    termination_val = _get_param_value(product, "Termination")
    contact_type_val = _get_param_value(product, "Contact Type")
    connector_type_val = _get_param_value(product, "Connector Type")
    gender_val = _get_param_value(product, "Gender")

    # Fallback parse from description if needed
    pins = None
    if positions_val:
        pins = _extract_pins_from_text(positions_val)
    if pins is None:
        pins = _extract_pins_from_text(desc)

    pitch_mm = None
    if pitch_val:
        pitch_mm = _extract_pitch_mm(pitch_val)
    if pitch_mm is None:
        pitch_mm = _extract_pitch_mm(desc)

    rows = None
    if rows_val:
        rows = _extract_first_float(rows_val)
        rows = int(rows) if rows is not None else None
    if rows is None:
        rows = _extract_rows(desc)

    gender = None
    if gender_val:
        gender = _guess_gender(gender_val) or gender_val.lower()
    if gender is None:
        gender = _guess_gender(desc)

    mounting = None
    if mounting_val:
        mounting = _guess_mounting(mounting_val) or mounting_val.lower().replace(" ", "_")
    if mounting is None:
        mounting = _guess_mounting(desc)

    family = _guess_connector_family(" ".join([
        desc, manufacturer, mfr_pn,
        _safe_str(connector_type_val),
        _safe_str(contact_type_val),
        _safe_str(termination_val),
    ]))

    # Build a compact "searchable summary" for later matching
    summary = " | ".join([
        dk_pn,
        manufacturer,
        mfr_pn,
        desc
    ]).strip(" |")

    # Pricing (optional)
    unit_price = None
    if product.get("UnitPrice"):
        try:
            unit_price = float(product["UnitPrice"])
        except Exception:
            unit_price = None

    return {
        "source": "digikey",
        "digikey_part_number": dk_pn,
        "manufacturer": manufacturer,
        "manufacturer_part_number": mfr_pn,
        "description": desc,
        "family": family,

        # normalized specs (best-effort)
        "pins": pins,
        "pitch_mm": pitch_mm,
        "rows": rows,
        "gender": gender,
        "mounting": mounting,

        # extra useful raw values
        "connector_type_raw": connector_type_val,
        "contact_type_raw": contact_type_val,
        "termination_raw": termination_val,

        "unit_price": unit_price,
        "summary": summary,
        "raw": product,
    }


def normalize_digikey_results(products: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [normalize_digikey_product(p) for p in (products or [])]


# ----------------------------
# Search
# ----------------------------

def keyword_search(
    keywords: str,
    limit: int = 5,
    offset: int = 0,
    site: str = "UK",
    language: str = "en",
    currency: str = "GBP",
) -> List[Dict[str, Any]]:
    """
    Returns *normalized* products.
    """
    access_token = get_access_token()

    headers = {
        "Authorization": f"Bearer {access_token}",
        "X-DIGIKEY-Client-Id": CLIENT_ID,
        "X-DIGIKEY-Locale-Site": site,
        "X-DIGIKEY-Locale-Language": language,
        "X-DIGIKEY-Locale-Currency": currency,
        "Content-Type": "application/json",
    }

    payload = {
        "Keywords": keywords,
        "Limit": limit,
        "Offset": offset,
    }

    r = requests.post(SEARCH_URL, headers=headers, json=payload)

    if r.status_code != 200:
        raise RuntimeError(f"Search error {r.status_code}: {r.text}")

    data = r.json()
    raw_products = data.get("Products", [])
    return normalize_digikey_results(raw_products)