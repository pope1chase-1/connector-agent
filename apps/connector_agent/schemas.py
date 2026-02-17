from pydantic import BaseModel
from datetime import datetime


class ConnectorCreate(BaseModel):
    name: str
    type: str


class ConnectorOut(BaseModel):
    id: int
    name: str
    type: str
    created_at: datetime

    class Config:
        from_attributes = True


class DesignRequestCreate(BaseModel):
    title: str
    requirements: str


class DesignRequestOut(BaseModel):
    id: int
    title: str
    requirements: str
    created_at: datetime

    class Config:
        from_attributes = True


class DesignRunResponse(BaseModel):
    design_request_id: int
    response: str

