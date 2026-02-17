from sqlalchemy.orm import Session
from . import models, schemas


def get_connectors(db: Session, skip: int = 0, limit: int = 100):
    return db.query(models.Connector).offset(skip).limit(limit).all()


def create_connector(db: Session, connector: schemas.ConnectorCreate):
    obj = models.Connector(name=connector.name, type=connector.type)
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


def get_design_requests(db: Session, skip: int = 0, limit: int = 100):
    return db.query(models.DesignRequest).offset(skip).limit(limit).all()


def create_design_request(db: Session, req: schemas.DesignRequestCreate):
    obj = models.DesignRequest(title=req.title, requirements=req.requirements)
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


def get_design_request_by_id(db: Session, design_request_id: int):
    return db.query(models.DesignRequest).filter(models.DesignRequest.id == design_request_id).first()


def create_design_result(db: Session, design_request_id: int, output_json: str):
    obj = models.DesignResult(design_request_id=design_request_id, output_json=output_json)
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj

