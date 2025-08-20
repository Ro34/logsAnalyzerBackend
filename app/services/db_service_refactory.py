import logging
from typing import Any, Dict, List, Optional, Tuple, Type, TypeVar

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from app.core.database import AsyncSession
from app.models.db_models import Base, EBLAIAnalysis, CRCollection
from app.models.schema import EBLAIFullAnalysisData, FeedbackScore, CRItemCreate

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ---- 通用类型 ----
T = TypeVar("T", bound=Base)

# ---- 通用DAO工具函数 ----
async def _get_by_id(db: AsyncSession, model: Type[T], record_id: int) -> Optional[T]:
    """按主键获取记录"""
    result = await db.execute(select(model).where(model.id == record_id))
    return result.scalar_one_or_none()

async def _update_by_id(db: AsyncSession, model: Type[T], record_id: int, values: Dict[str, Any]) -> int:
    """按主键更新指定列，返回影响行数"""
    stmt = update(model).where(model.id == record_id).values(**values)
    result = await db.execute(stmt)
    await db.commit()
    return int(result.rowcount or 0)

async def _bulk_insert_unique(
    db: AsyncSession,
    model: Type[T],
    items: List[Dict[str, Any]],
    unique_column,
) -> Tuple[List[int], List[Any]]:
    """
    基于唯一列去重的批量插入，返回 (inserted_ids, skipped_unique_values)
    - model: ORM 模型类
    - items: dict 列表
    - unique_column: 唯一列（例如 CRCollection.issue_key）
    """
    if not items:
        return [], []

    # 1) 找出已存在的唯一键
    unique_key = unique_column.key
    unique_values = [row[unique_key] for row in items if unique_key in row]

    existed_rows = await db.execute(
        select(unique_column).where(unique_column.in_(unique_values))
    )
    existed_set = {r[0] for r in existed_rows.fetchall()}

    # 2) 过滤待插入列表
    to_insert = [row for row in items if row.get(unique_key) not in existed_set]
    skipped = [val for val in unique_values if val in existed_set]

    if not to_insert:
        return [], skipped

    # 3) 插入并返回新ID
    stmt = insert(model).values(to_insert).returning(model.id)
    res = await db.execute(stmt)
    inserted_ids = res.scalars().all()
    await db.commit()
    return inserted_ids, skipped

# ---- EBL/AI 专属函数 ----
async def create_ebl_ai_analysis_record(db: AsyncSession, analysis_data: EBLAIFullAnalysisData):
    """
    创建一条 EBL/AI 分析记录
    """
    try:
        origin_result_json = analysis_data.origin_result.model_dump()
        ai_result_json = analysis_data.AI_result.model_dump()

        db_record = EBLAIAnalysis(
            context_marker=analysis_data.context_marker,
            origin_result=origin_result_json,
            ai_result=ai_result_json,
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
    """根据ID获取单条 EBL/AI 分析记录"""
    return await _get_by_id(db, EBLAIAnalysis, record_id)

async def update_feedback(db: AsyncSession, record_id: int, score: int, comment: Optional[str]) -> Optional[EBLAIAnalysis]:
    """更新 EBL/AI 的反馈分数和评论"""
    record = await get_analysis_record_by_id(db, record_id)
    if record:
        record.feedback_score = score
        record.feedback_comment = comment
        await db.commit()
        await db.refresh(record)
    return record

async def update_rag_status(db: AsyncSession, record_id: int, status: str):
    """更新 EBL/AI 的 RAG 状态"""
    await _update_by_id(db, EBLAIAnalysis, record_id, {"rag_status": status})

async def update_feedback_score(db: AsyncSession, context_marker: str, feedback_data: FeedbackScore):
    """
    根据 context_marker 更新 EBL/AI 的反馈评分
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

# ---- CR 专属函数（复用通用方法）----
async def bulk_create_cr_items(db: AsyncSession, items: List[CRItemCreate]):
    """
    批量创建 CR 记录（按 issue_key 去重）
    返回: (inserted_ids, skipped_keys)
    """
    if not items:
        return [], []

    rows = [it.model_dump(by_alias=False) for it in items]
    inserted_ids, skipped = await _bulk_insert_unique(db, CRCollection, rows, CRCollection.issue_key)
    return inserted_ids, skipped

async def get_cr_record_by_id(db: AsyncSession, record_id: int) -> Optional[CRCollection]:
    """根据ID获取单条 CR 记录"""
    return await _get_by_id(db, CRCollection, record_id)

async def update_cr_rag_status(db: AsyncSession, record_id: int, status: str):
    """更新 CR 的 RAG 状态"""
    await _update_by_id(db, CRCollection, record_id, {"rag_status": status})