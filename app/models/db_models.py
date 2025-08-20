from sqlalchemy import Column, Integer, String, DateTime, func, Text ,Float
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
    
    # ---RAG & feedback
    feedback_score = Column(Integer, default=0, nullable=True)  # 反馈分数
    feedback_comment = Column(Text, nullable=True)  # 反馈评论
    rag_status = Column(String, default='pending', nullable=False) # pending, completed, failed

    
    def __repr__(self):
        return f"<EBLAIAnalysis(id={self.id}, context_marker='{self.context_marker}')>"

class CRCollection(Base):
    __tablename__ = "cr_collection"

    id = Column(Integer, primary_key=True, index=True)
    issue_key = Column(String(128), nullable=False, index=True)
    summary = Column(Text, nullable=True)
    comments = Column(JSONB, nullable=False, default=list)
    score = Column(Float, nullable=True)  # 可后续评分
    rag_status = Column(String(32), nullable=False, default="pending", index=True)  # pending/completed/failed
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    def __repr__(self):
        return f"<CRCollection(id={self.id}, context_marker='{self.context_marker}')>"