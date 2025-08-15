from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from app.models.schema import (
    GenerateRequest,
    UploadTextAndGenerateRequest,
    EBLAIFullAnalysisData,
    EBLAIFeedBackRequest
)
from app.services import rag_service,db_service
from app.services.llm_service import ebl_and_ai_analysis_handler,generate_analysis, upload_text_and_generate_handler
from app.core.database import get_db
from fastapi import Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
import logging

logger = logging.getLogger(__name__)

router = APIRouter()

@router.get("/hello")
async def hello():
    return {"message": "Hello, world!"}

@router.get("/")
async def root():
    return {"message": "AnalyzerModelServer"}

@router.get("/health")
async def health():
    return {"status": "ok"}

@router.post("/generate")
async def generate(request: GenerateRequest):
    try:
        response = generate_analysis(request)
        return response
    except Exception as e:
        return {"error": str(e)}

@router.post("/upload_text_and_generate")
async def upload_text_and_generate(request: UploadTextAndGenerateRequest):
    try:
        response = await upload_text_and_generate_handler(request)
        return response
    except Exception as e:
        return {"error": str(e)}

@router.post("/ebl_ai_results", summary="保存EBL+AI分析结果")
async def ebl_ai_analysis(
    data: EBLAIFullAnalysisData,
    db: AsyncSession = Depends(get_db)
    ):
    """
    接收并存储一份完整的EBL和AI分析结果。
    """
    try:
        record = await ebl_and_ai_analysis_handler(db, data)
        return record
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))

@router.post("/ebl_ai_results/{record_id}/feedback", summary="提交对分析结果的反馈")
async def submit_feedback(
    record_id: int,
    feedback: EBLAIFeedBackRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
):
    """
    接收用户对某条分析结果的评分和评论。
    如果评分达标，则在后台触发RAG入库任务。
    """
    # 1. 更新数据库中的反馈信息
    updated_record = await db_service.update_feedback(db, record_id, feedback.score, feedback.comment)
    
    if not updated_record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="未找到指定的记录")

    # 2. 检查分数，如果达标则添加后台任务
    if feedback.score >= 6:
        logger.info(f"记录 {record_id} 评分达标({feedback.score})，准备加入RAG知识库。")
        background_tasks.add_task(rag_service.add_record_to_knowledge_base, record_id)
        
    return {"status": "success", "message": "反馈已成功接收"}