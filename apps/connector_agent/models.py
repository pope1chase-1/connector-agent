from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from datetime import datetime
from .database import Base


class Connector(Base):
    __tablename__ = "connectors"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    type = Column(String(255), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class DesignRequest(Base):
    __tablename__ = "design_requests"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(255), nullable=False)
    requirements = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    results = relationship("DesignResult", back_populates="design_request", cascade="all, delete-orphan")


class DesignResult(Base):
    __tablename__ = "design_results"

    id = Column(Integer, primary_key=True, index=True)
    design_request_id = Column(Integer, ForeignKey("design_requests.id"), nullable=False)
    output_json = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    design_request = relationship("DesignRequest", back_populates="results")

