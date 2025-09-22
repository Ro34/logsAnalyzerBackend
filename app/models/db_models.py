from sqlalchemy import Column, Integer, String, DateTime, func, Text ,Float ,JSON ,Boolean ,BigInteger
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
    __tablename__ = "cr_log_collection"

    id = Column(Integer, primary_key=True, index=True)
    issue_key = Column(String(128), nullable=False, index=True)
    summary = Column(Text, nullable=True)
    comments = Column(JSONB, nullable=False, default=list)
    log_extract = Column(JSONB, nullable=True)  # 新增字段，存储 LogExtract 数据
    score = Column(Float, nullable=True)  # 可后续评分
    rag_status = Column(String(32), nullable=False, default="pending", index=True)  # pending/completed/failed
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    def __repr__(self):
        return f"<CRCollection(id={self.id}, issue_key={self.issue_key}, rag_status={self.rag_status})>"

    
class IssueReport(Base):
    __tablename__ = "issue_reports"

    id = Column(Integer, primary_key=True, index=True)
    context_marker = Column(Text, index=True, nullable=False)
    critical_issues = Column(JSONB, nullable=False)
    other_issues = Column(JSONB, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    feedback_score = Column(Integer, default=0, nullable=True)  # 反馈分数
    def __repr__(self):
        return f"<IssueReport(id={self.id}, context_marker='{self.context_marker}')>"

class GenerateLogs(Base):
    __tablename__ = "generation_logs"

    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    request_model = Column(String(255), nullable=False, index=True)
    prompt = Column(Text, nullable=False)
    response = Column(Text)
    response_created_at = Column(DateTime(timezone=True))
    done = Column(Boolean)
    total_duration = Column(BigInteger)
    load_duration = Column(BigInteger)
    prompt_eval_count = Column(Integer)
    prompt_eval_duration = Column(BigInteger)

class TestWorkflowResult(Base):
    """用于存放 workflow/generate 接口 test_mode 下的完整 trace 与报告，方便后续迁移。"""
    __tablename__ = "test_workflow_results"

    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    context_marker = Column(String(255), index=True, nullable=False)
    model = Column(String(255), nullable=False)
    input_log = Column(JSON)  # 原始传入的 json_log/content
    steps = Column(JSON)      # 工作流步骤 trace
    report_md = Column(Text)  # 生成的 markdown 报告
    elapsed = Column(Float)   # 耗时（秒）
    async_mode = Column(Boolean, default=False)
    status = Column(String(32), default="completed", index=True)  # completed / running / failed
    error = Column(Text, nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    current_phase = Column(String(32), nullable=True)  # parse / anomaly / generate / done
    
