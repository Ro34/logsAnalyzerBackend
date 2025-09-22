from datetime import datetime, timezone

import logging
from app.models.schema import EBLAIFullAnalysisData,FeedbackScore,CRItemCreate
from app.core.database import AsyncSession
from app.models.db_models import EBLAIAnalysis, CRCollection, GenerateLogs, IssueReport, TestWorkflowResult

# from sqlalchemy.future import select ,update
from sqlalchemy import select, update ,desc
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
    """
    批量插入 CRItemCreate 列表。
    返回 (inserted_ids, skipped_keys)
    - 插入时会把 log_extract 按 alias（包含空格的键）序列化存入 JSONB 字段。
    - 如果 issue_key 已存在则跳过该条记录。
    """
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
        if item.issue_key in existing_keys:
            skipped_keys.append(item.issue_key)
            continue

        # 将 model 转为 dict，顶层使用 field name，log_extract 用 alias（保留空格字段名）
        item_dict = item.model_dump(by_alias=False)
        if item.log_extract is not None:
            # item.log_extract 是 LogExtract model，使用 by_alias=True 保留带空格的键
            try:
                item_dict["log_extract"] = item.log_extract.model_dump(by_alias=True)
            except Exception:
                # 回退到普通 dict
                item_dict["log_extract"] = item.log_extract.model_dump()

        # 数据库列名与 schema 字段名的映射：issue_key -> issue_key, comments -> comments, summary -> summary, log_extract -> log_extract
        new_items_to_insert.append({
            "issue_key": item_dict.get("issue_key"),
            "summary": item_dict.get("summary"),
            "comments": item_dict.get("comments") or [],
            "log_extract": item_dict.get("log_extract"),
            "rag_status": "pending"
        })

    if not new_items_to_insert:
        return [], skipped_keys

    # 批量插入新记录并返回插入 id 列表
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
    
async def get_issue_report_by_context_marker(db: AsyncSession, context_marker: str):
    """
    根据 context_marker 查询 issue_reports，返回结构化数据。
    """
    stmt = (
        select(IssueReport)
        .where(IssueReport.context_marker == context_marker)
        .order_by(desc(IssueReport.created_at))
        .limit(1)
    )
    result = await db.execute(stmt)
    row = result.scalar_one_or_none()
    if row is None:
        return None

    return {
        "critical_issues": row.critical_issues or [],
        "other_issues": row.other_issues or [],
    }
    
async def update_issue_report_feedback_score(
    db: AsyncSession, context_marker: str, score: int
):
    """
    根据 context_marker 更新最近一条 issue_report 的 feedback_score。
    返回被更新记录的关键信息；未找到则返回 None。
    """
    result = await db.execute(
        select(IssueReport)
        .where(IssueReport.context_marker == context_marker)
        .order_by(desc(IssueReport.created_at))
        .limit(1)
    )
    report = result.scalar_one_or_none()
    if report is None:
        return None

    report.feedback_score = score
    await db.commit()
    await db.refresh(report)

    return {
        "id": report.id,
        "context_marker": report.context_marker,
        "feedback_score": report.feedback_score,
    }


async def create_generate_log(db: AsyncSession, request_model: str, prompt: str, result):
    """
    创建生成日志记录
    """
    try:
        if hasattr(result, "model_dump"):
            data = result.model_dump()
        elif isinstance(result, dict):
            data = result
        else:
            # 回退：尝试属性访问
            data = {
                "response": getattr(result, "response", None),
                "created_at": getattr(result, "created_at", None),
                "done": getattr(result, "done", None),
                "total_duration": getattr(result, "total_duration", None),
                "load_duration": getattr(result, "load_duration", None),
                "prompt_eval_count": getattr(result, "prompt_eval_count", None),
                "prompt_eval_duration": getattr(result, "prompt_eval_duration", None),
            }

        # 尝试解析响应时间
        response_created_at = None
        created_at_str = data.get("created_at")
        if created_at_str:
            try:
                # 兼容 'Z' 结尾
                response_created_at = datetime.fromisoformat(
                    created_at_str.replace("Z", "+00:00")
                )
            except Exception:
                response_created_at = datetime.now(timezone.utc)

        log = GenerateLogs(
            request_model=request_model,
            prompt=prompt,
            response=data.get("response"),
            response_created_at=response_created_at,
            done=data.get("done"),
            total_duration=data.get("total_duration"),
            load_duration=data.get("load_duration"),
            prompt_eval_count=data.get("prompt_eval_count"),
            prompt_eval_duration=data.get("prompt_eval_duration"),
        )

        db.add(log)
        await db.commit()
        await db.refresh(log)
        return log
    except Exception as e:
        await db.rollback()
        logger.error(f"保存 generate_logs 失败: {e}")
        raise

async def create_test_workflow_entry(
    db: AsyncSession,
    context_marker: str,
    model: str,
    input_log: dict,
    status: str = "running",
    async_mode: bool = False,
):
    entry = TestWorkflowResult(
        context_marker=context_marker,
        model=model,
        input_log=input_log,
        status=status,
        async_mode=async_mode,
    )
    db.add(entry)
    await db.commit()
    await db.refresh(entry)
    return entry

async def update_test_workflow_entry(
    db: AsyncSession,
    context_marker: str,
    **fields,
):
    stmt = select(TestWorkflowResult).where(TestWorkflowResult.context_marker == context_marker).limit(1)
    res = await db.execute(stmt)
    row = res.scalar_one_or_none()
    if not row:
        return None
    for k, v in fields.items():
        if hasattr(row, k):
            setattr(row, k, v)
    await db.commit()
    await db.refresh(row)
    return row

async def get_test_workflow_result(db: AsyncSession, context_marker: str):
    stmt = select(TestWorkflowResult).where(TestWorkflowResult.context_marker == context_marker).limit(1)
    res = await db.execute(stmt)
    return res.scalar_one_or_none()

async def list_recent_test_workflows(db: AsyncSession, limit: int = 20):
    stmt = (
        select(TestWorkflowResult)
        .order_by(desc(TestWorkflowResult.created_at))
        .limit(limit)
    )
    res = await db.execute(stmt)
    return res.scalars().all()