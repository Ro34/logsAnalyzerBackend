from sqlalchemy import Column, Integer, String, DateTime, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import declarative_base
import datetime

Base = declarative_base()

class EBLAIAnalysis(Base):
    __tablename__ = "ebl_ai_analysis"

    id = Column(Integer, primary_key=True, index=True)
    context_marker = Column(String, index=True, nullable=False)
    origin_result = Column(JSONB, nullable=False)
    ai_result = Column(JSONB, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    def __repr__(self):
        return f"<EBLAIAnalysis(id={self.id}, context_marker='{self.context_marker}')>"
