import logging
from app.models.schema import EBLAIFullAnalysisData
from app.core.database import AsyncSession, get_db
from app.models.db_models import EBLAIAnalysis

from sqlalchemy.future import select
from typing import Optional



logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

async def create_ebl_ai_analysis_record(db: AsyncSession, analysis_data: EBLAIFullAnalysisData):
    try:
        origin_result_json = analysis_data.origin_result.model_dump()
        ai_result_json = analysis_data.AI_result.model_dump()
        
        db_record = EBLAIAnalysis(
            context_marker=analysis_data.context_marker,
            origin_result=origin_result_json,
            ai_result=ai_result_json
        )
        db.add(db_record)
        await db.commit()
        await db.refresh(db_record)
        
        logger.info(f"Saved EBL and AI analysis record with ID: {db_record.id}")
        
        return db_record
    except Exception as e:
        await db.rollback()
        logger.error(f"Error saving analysis data: {e}")
        raise
    
    
async def get_analysis_record_by_id(db: AsyncSession, record_id: int) -> Optional[EBLAIAnalysis]:
    """根据ID获取单条分析记录"""
    result = await db.execute(select(EBLAIAnalysis).filter(EBLAIAnalysis.id == record_id))
    return result.scalar_one_or_none()

async def update_feedback(db: AsyncSession, record_id: int, score: int, comment: Optional[str]) -> Optional[EBLAIAnalysis]:
    """更新记录的反馈分数和评论"""
    record = await get_analysis_record_by_id(db, record_id)
    if record:
        record.feedback_score = score
        record.feedback_comment = comment
        await db.commit()
        await db.refresh(record)
    return record

async def update_rag_status(db: AsyncSession, record_id: int, status: str):
    """更新记录的RAG状态"""
    record = await get_analysis_record_by_id(db, record_id)
    if record:
        record.rag_status = status
        await db.commit()