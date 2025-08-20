import logging
from app.models.schema import EBLAIFullAnalysisData,FeedbackScore,CRItemCreate
from app.core.database import AsyncSession
from app.models.db_models import EBLAIAnalysis, CRCollection

# from sqlalchemy.future import select ,update
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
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
        
async def update_feedback_score(db: AsyncSession, context_marker: str, feedback_data: FeedbackScore):
    """
    根据 context_marker 更新日志条目的反馈评分。
    """
    query = select(EBLAIAnalysis).where(EBLAIAnalysis.context_marker == context_marker)
    result = await db.execute(query)
    log_entry = result.scalar_one_or_none()

    if not log_entry:
        return None

    log_entry.feedback_score = feedback_data.feedback_score
    await db.commit()
    await db.refresh(log_entry)
    return log_entry


async def bulk_create_cr_items(db: AsyncSession, items: list[CRItemCreate]):
    if not items:
        return [], []

    # 提取所有 issue_key 用于查询
    issue_keys = [item.issue_key for item in items]

    # 查找数据库中已经存在的 issue_key
    stmt = select(CRCollection.issue_key).where(CRCollection.issue_key.in_(issue_keys))
    result = await db.execute(stmt)
    existing_keys = {row[0] for row in result.fetchall()}

    new_items_to_insert = []
    skipped_keys = []

    for item in items:
        if item.issue_key not in existing_keys:
            new_items_to_insert.append(item.dict(by_alias=False))
        else:
            skipped_keys.append(item.issue_key)

    if not new_items_to_insert:
        return [], skipped_keys

    # 批量插入新记录
    insert_stmt = insert(CRCollection).values(new_items_to_insert).returning(CRCollection.id)
    
    result = await db.execute(insert_stmt)
    inserted_ids = result.scalars().all()
    await db.commit()

    return inserted_ids, skipped_keys

async def get_cr_record_by_id(db: AsyncSession, record_id: int) -> Optional[CRCollection]:
    stmt = select(CRCollection).where(CRCollection.id == record_id)
    res = await db.execute(stmt)
    return res.scalar_one_or_none()

async def update_cr_rag_status(db: AsyncSession, record_id: int, status: str):
    stmt = (
        update(CRCollection)
        .where(CRCollection.id == record_id)
        .values(rag_status=status)
    )
    await db.execute(stmt)
    await db.commit()