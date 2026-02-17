from fastapi import FastAPI, Depends, HTTPException
from sqlalchemy.orm import Session
import json
from pathlib import Path
from pydantic import BaseModel
from typing import Any, Dict, List, Optional, Tuple

from apps.connector_agent.digikey_client import keyword_search as digikey_search
from apps.connector_agent.matching import parse_requirements, score_candidate, ParsedRequirements
from apps.connector_agent import models, crud, schemas, database

from gpt4all import GPT4All


# --- Database setup ---
models.Base.metadata.create_all(bind=database.engine)

app = FastAPI(title="Connector Agent API (with Digi-Key)")


class DigikeySearchRequest(BaseModel):
    keywords: str
    limit: int = 5
    offset: int = 0
    site: str = "UK"
    language: str = "en"
    currency: str = "GBP"


def get_db():
    db = database.SessionLocal()
    try:
        yield db
    finally:
        db.close()


# --- GPT4All model setup ---
PROJECT_ROOT = Path(__file__).resolve().parents[2]
MODEL_PATH = PROJECT_ROOT / "models" / "vicuna-7b-qc" / "vicuna-7b-qc.gguf"

local_model = None
if MODEL_PATH.exists():
    local_model = GPT4All(
        model_name=MODEL_PATH.name,
        model_path=str(MODEL_PATH.parent),
        allow_download=False,
    )

# ---------------------------
# Helpers: normalization
# ---------------------------

def normalize_db_connector(conn) -> Dict[str, Any]:
    """
    Convert a DB connector row into a normalized candidate dict
    that score_candidate() can evaluate.
    """
    spec = {}
    try:
        spec = json.loads(conn.spec_json or "{}")
    except Exception:
        spec = {}

    return {
        "source": "db",
        "id": getattr(conn, "id", None),
        "name": getattr(conn, "name", None),
        "connector_type": spec.get("connector_type") or spec.get("type"),
        "pins": spec.get("pins"),
        "pitch_mm": spec.get("pitch_mm"),
        "current_a": spec.get("current_a"),
        "voltage_v": spec.get("voltage_v"),
        "mounting": spec.get("mounting"),
        "features": spec.get("features") or [],
        "raw": spec,
    }

def normalize_digikey_product(p: Dict[str, Any]) -> Dict[str, Any]:
    """
    Convert a Digi-Key ProductSearch product object into normalized form.
    Extracts manufacturer, part numbers, pins, pitch, and other specs from raw JSON.
    """

    # --- Manufacturer & part numbers ---
    manufacturer = p.get("Manufacturer", {}).get("Name") or p.get("ManufacturerName")
    dk_part = p.get("DigiKeyPartNumber") or ""
    mfr_part = (
        p.get("ManufacturerProductNumber")
        or p.get("ManufacturerPartNumber")
        or ""
    )

    # --- Description and hints ---
    desc_obj = p.get("Description") or {}
    description = desc_obj.get("ProductDescription") or p.get("ProductDescription") or ""
    detailed_description = desc_obj.get("DetailedDescription") or ""

    full_description = f"{description} {detailed_description}".strip()

    # --- Numeric specs ---
    pins = p.get("pins") or extract_number(full_description, "pins")
    pitch_mm = p.get("pitch_mm") or extract_number(full_description, "pitch_mm")
    current_a = p.get("current_a") or extract_number(full_description, "current_a")
    voltage_v = p.get("voltage_v") or extract_number(full_description, "voltage_v")

    # --- Connector type inference from description ---
    connector_type = None
    d = full_description.lower()
    if "usb" in d and ("type-c" in d or "type c" in d or "usb-c" in d):
        connector_type = "USB-C"
    elif "usb" in d and "micro" in d:
        connector_type = "USB-Micro"
    elif "usb" in d and "type-a" in d:
        connector_type = "USB-A"
    elif "rcpt" in d or "receptacle" in d:
        connector_type = "RCPT"
    elif "hdr" in d or "header" in d:
        connector_type = "HDR"

    # --- Features & mounting ---
    mounting = p.get("mounting") or None
    features = []
    if "ProductVariations" in p:
        features.extend(p["ProductVariations"])

    return {
        "source": "digikey",
        "manufacturer": manufacturer,
        "digikey_part_number": dk_part,
        "manufacturer_part_number": mfr_part,
        "connector_type": connector_type,
        "pins": pins,
        "pitch_mm": pitch_mm,
        "current_a": current_a,
        "voltage_v": voltage_v,
        "mounting": mounting,
        "features": features,
        "description": full_description,
        "raw": p,
    }

def pick_best_candidate(req: ParsedRequirements, candidates: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Returns:
    {
      "best": candidate or None,
      "score": float,
      "debug": {...}
    }
    """
    best = None
    best_score = -1.0
    best_debug = {}

    for c in candidates:
        score, debug = score_candidate(req, c)
        if score > best_score:
            best = c
            best_score = score
            best_debug = debug

    return {"best": best, "score": best_score, "debug": best_debug}


# --- Health check endpoint ---
@app.get("/health")
def health():
    return {"status": "ok"}


# --- Connector endpoints ---
@app.get("/agent/connectors", response_model=list[schemas.ConnectorOut])
def read_connectors(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    return crud.get_connectors(db, skip=skip, limit=limit)


@app.post("/agent/connectors", response_model=schemas.ConnectorOut)
def create_connector(connector: schemas.ConnectorCreate, db: Session = Depends(get_db)):
    return crud.create_connector(db, connector)


# --- Design request endpoints ---
@app.get("/agent/design", response_model=list[schemas.DesignRequestOut])
def list_design_requests(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    return crud.get_design_requests(db, skip=skip, limit=limit)


@app.post("/agent/design", response_model=schemas.DesignRequestOut)
def create_design(req: schemas.DesignRequestCreate, db: Session = Depends(get_db)):
    return crud.create_design_request(db, req)


# --- Digi-Key endpoint ---
@app.post("/agent/digikey/search")
def search_digikey(req: DigikeySearchRequest):
    try:
        results = digikey_search(
            req.keywords,
            limit=req.limit,
            offset=req.offset,
            site=req.site,
            language=req.language,
            currency=req.currency,
        )
        return {"count": len(results), "products": results}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# --- Run design endpoint ---
@app.post("/agent/design/{design_request_id}/run", response_model=schemas.DesignRunResponse)
def run_design(design_request_id: int, db: Session = Depends(get_db)):
    design_request = crud.get_design_request_by_id(db, design_request_id)
    if not design_request:
        raise HTTPException(status_code=404, detail="Design request not found")

    # -----------------------------------------
    # Step 0: Parse structured requirements
    # -----------------------------------------
    parsed_req = parse_requirements(
        requirements=design_request.requirements or "",
        title=design_request.title or "",
    )

    # -----------------------------------------
    # Step 1: Score existing DB connectors
    # -----------------------------------------
    db_connectors = crud.get_connectors(db, skip=0, limit=2000)
    db_candidates = [normalize_db_connector(c) for c in db_connectors]

    db_best = pick_best_candidate(parsed_req, db_candidates)

    # If DB match is strong enough, return it immediately
    if db_best["best"] and db_best["score"] >= 1000:
        output = {
            "design_request_id": design_request_id,
            "response": "Matched existing connector from database",
            "parsed_requirements": parsed_req.to_dict(),
            "match": {
                "source": "db",
                "score": db_best["score"],
                "debug": db_best["debug"],
                "connector": db_best["best"],
            },
        }
        crud.create_design_result(db, design_request_id, json.dumps(output))
        return output

    # -----------------------------------------
    # Step 2: Pull Digi-Key candidates
    # -----------------------------------------
    digikey_candidates: List[Dict[str, Any]] = []
    digikey_raw = []

    try:
        digikey_raw = digikey_search(
            design_request.title or design_request.requirements or "",
            limit=10,
            offset=0,
            site="UK",
            language="en",
            currency="GBP",
        )
        digikey_candidates = [normalize_digikey_product(p) for p in digikey_raw]
    except Exception as e:
        print(f"Error fetching Digi-Key candidates: {e}")
        digikey_candidates = []

    dk_best = pick_best_candidate(parsed_req, digikey_candidates)

    # If Digi-Key match is decent enough, return it
    if dk_best["best"] and dk_best["score"] >= 55:
        output = {
            "design_request_id": design_request_id,
            "response": "Matched Digi-Key product candidate",
            "parsed_requirements": parsed_req.to_dict(),
            "match": {
                "source": "digikey",
                "score": dk_best["score"],
                "debug": dk_best["debug"],
                "product": dk_best["best"],
            },
        }
        crud.create_design_result(db, design_request_id, json.dumps(output))
        print("Digi-Key raw results:", digikey_raw)
        print("Digi-Key normalized candidates:", digikey_candidates)
        print("Step 2 best candidate:", dk_best["best"])
        print("Step 2 best score:", dk_best["score"])
        return output


    # -----------------------------------------
    # Step 3: Fall back to GPT (design generation)
    # -----------------------------------------

    if local_model is not None:
    manufacturer_suggestions = []
    try:
        for p in digikey_raw[:10]:
            m = p.get("Manufacturer", {}).get("Name") or p.get("ManufacturerName")
            if m:
                manufacturer_suggestions.append(m)
        manufacturer_suggestions = list(set(manufacturer_suggestions))[:5]
    except Exception:
        manufacturer_suggestions = []

    prompt = f"""
You are an expert electrical connector design assistant.
Given the design request below, return ONLY valid JSON.
Do not include commentary or markdown.

Design Request Title: {design_request.title}
Design Requirements:
{design_request.requirements}

Parsed Requirements (machine extracted):
{json.dumps(parsed_req.to_dict(), indent=2)}

Digi-Key manufacturer hints:
{', '.join(manufacturer_suggestions) if manufacturer_suggestions else 'None'}

Return JSON with EXACTLY these keys:
connector_type
pins
pitch_mm
current_a
voltage_v
mounting
features
manufacturer_suggestions
notes

Rules:
- pins must be an integer
- pitch_mm/current_a/voltage_v must be numbers
- features must be a list of strings
- manufacturer_suggestions must be a list of strings
- notes must be a short string
JSON ONLY:
""".strip()

    response = local_model.generate(
        prompt,
        max_tokens=400,
        temp=0.2,
        top_p=0.9,
        repeat_penalty=1.1,
    )

    raw = (response or "").strip()

    try:
        parsed = json.loads(raw)
    except Exception:
        start = raw.find("{")
        end = raw.rfind("}")
        if start != -1 and end != -1 and end > start:
            try:
                parsed = json.loads(raw[start:end + 1])
            except Exception:
                parsed = None
        else:
            parsed = None

    if not parsed:
        parsed = {
            "connector_type": parsed_req.connector_type or "unknown",
            "pins": parsed_req.pins or 0,
            "pitch_mm": parsed_req.pitch_mm or 0.0,
            "current_a": parsed_req.current_a or 0.0,
            "voltage_v": parsed_req.voltage_v or 0.0,
            "mounting": parsed_req.mounting or "unknown",
            "features": parsed_req.features or [],
            "manufacturer_suggestions": manufacturer_suggestions,
            "notes": raw[:2000],
        }

    output = {
        "design_request_id": design_request_id,
        "response": str(response),
        "parsed_requirements": parsed_req.to_dict(),
        "match": {
            "source": "none",
            "db_best_score": db_best["score"],
            "digikey_best_score": dk_best["score"],
        },
        "parsed_json": parsed,
    }

    crud.create_design_result(db, design_request_id, json.dumps(output))
    return output