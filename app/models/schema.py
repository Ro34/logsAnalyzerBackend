from pydantic import BaseModel, Field
from typing import Optional, List,Dict, Any
from fastapi import Body
from datetime import datetime


class GenerateRequest(BaseModel):
    model: str = Field(..., description="model name")
    prompt: str = Field(..., description="prompt")
    stream: bool = Field(False, description="stream response")
    temperature: Optional[float] = Field(0.7, ge=0.0, le=2.0, description="temperature for generation")
    max_tokens: Optional[int] = Field(default=128000, gt=0, description="max tokens for generation")
    
    
class GenerateResponse(BaseModel):
    model: str = Field(..., description="model name")
    response: str = Field(..., description="response")
    created_at: str = Field(..., description="created at")
    done: bool = Field(..., description="done")
    total_duration: Optional[int] = Field(None, description="total duration")
    load_duration: Optional[int] = Field(None, description="load duration")
    prompt_eval_count: Optional[int] = Field(None, description="prompt eval count")
    prompt_eval_duration: Optional[int] = Field(None, description="prompt eval duration")
    
class UploadTextAndGenerateRequest(BaseModel):
    content: str = Body(..., description="text content to upload",embed=True)
    filetype: str = Body(..., description="file type", embed=True)
    model: str = Body(..., description="model name", embed=True)
    
# EBL + AI Result Data Models
    
class PowerStatistic(BaseModel):
    """功耗统计数据模型"""
    bugReport_id: str
    screen_on_time: str
    screen_off_time: str
    EBL: str
    Son6_EBL: str
    Son7_EBL: str
    Son8_EBL: str
    screen_on_current: str
    screen_off_current: str

class OriginResult(BaseModel):
    """原始结果数据模型"""
    power_statistics: List[PowerStatistic]

class CriticalIssue(BaseModel):
    """关键问题数据模型"""
    package_name: str
    description: str
    characteristic_data: str
    severity: str

class AnalysisResultDetail(BaseModel):
    """分析结果详情模型"""
    critical_issues: List[CriticalIssue]
    other_issues: List[str]

class AIResult(BaseModel):
    """AI分析结果数据模型"""
    proc_result: AnalysisResultDetail
    partial_result: AnalysisResultDetail
    kernel_result: AnalysisResultDetail

class EBLAIFullAnalysisData(BaseModel):
    """完整的分析数据请求/响应体模型"""
    context_marker: str
    origin_result: OriginResult
    AI_result: AIResult

class EBLAIFeedBackRequest(BaseModel):
    """EBL AI反馈模型"""
    context_marker: str
    feedback_score: int
    feedback_comment: str
    
class FeedbackScore(BaseModel):
    feedback_score: int = Field(..., ge=1, le=5, description="用户评分，范围从1到5")


# CR
class CRCollectionResponse(BaseModel):
    id: int
    context_marker: str
    rag_status: str
    ai_result: dict
    

class LogExtract(BaseModel):
    power_statistics: Optional[List[str]] = Field(None, alias="power statistics")
    kernel_wakelock: Optional[List[str]] = Field(None, alias="kernel wakelock")
    partial_wakelock: Optional[List[str]] = Field(None, alias="partial wakelock")
    cpu_proc: Optional[List[str]] = Field(None, alias="cpu proc")
    gps: Optional[List[str]] = Field(None, alias="gps")
    wifi: Optional[List[str]] = Field(None, alias="wifi")
    estimated_power_use: Optional[List[str]] = Field(None, alias="estimated power use")

    class Config:
        validate_by_name = True
        validate_by_alias = True


class CRItemCreate(BaseModel):
    issue_key: str = Field(..., alias="ISSUE_KEY")
    summary: Optional[str] = None
    comments: Optional[List[str]] = None
    log_extract: Optional[LogExtract] = None

    class Config:
        validate_by_name = True
        validate_by_alias = True


class BulkCreateResponse(BaseModel):
    inserted_count: int
    skipped_count: int
    inserted_ids: List[int]
    skipped_keys: List[str]