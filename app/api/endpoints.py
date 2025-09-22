from typing import List
from fastapi import APIRouter, Body, Depends, HTTPException, status, BackgroundTasks ,Query ,Path
from app.models.schema import (
    BulkCreateResponse,
    CRItemCreate,
    GenerateRequest,
    UploadTextAndGenerateRequest,
    EBLAIFullAnalysisData,
    EBLAIFeedBackRequest,
    FeedbackScore,
)
from app.services import rag_service,db_service
from app.services.llm_service import ebl_and_ai_analysis_handler,generate_analysis, upload_text_and_generate_handler,generate_response_with_rag
from app.core.database import get_db
from fastapi import Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
import logging

from app.services.rag_service_lc import invoke_rag_chain, upsert_items, delete_collection_data
from uuid import uuid4
from app.services.workflow.orchestrator import orchestrate_workflow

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


@router.get("/models", summary="列出 Ollama 可用模型")
async def list_models():
    try:
        from app.services.llm_service import list_ollama_models
        models = list_ollama_models()
        return {"models": models}
    except Exception as e:
        logger.exception("获取模型列表失败")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/workflow/generate", summary="最小 Workflow 编排接口 (真实执行)")
async def workflow_generate(
    payload: dict = Body(..., description="{content|json_log, model, async, test_mode, context_marker}"),
    background_tasks: BackgroundTasks = None,
    db: AsyncSession = Depends(get_db)
):
    """编排 parse -> anomaly -> generate.

    参数:
      content/json_log: 输入日志(字符串或结构化JSON)。
      model: 使用的模型名称 (可选)。
      async: 是否异步执行(后台)。
      test_mode: 是否写入测试表 test_workflow_results。
      context_marker: 外部指定的上下文标识(可选)。
    返回:
      同步: 完整 steps + report_md
      异步: 接受信息 + context_marker, 可用 /workflow/test_result/{context_marker} 轮询。
    """
    try:
        model = payload.get("model") or "ollama:local-model"
        async_mode = bool(payload.get("async", False))
        test_mode = bool(payload.get("test_mode", False))
        context_marker = payload.get("context_marker") or f"ctx-{uuid4().hex[:10]}"

        # 兼容 content 文本或 json_log dict
        if "json_log" in payload and isinstance(payload["json_log"], dict):
            json_log = payload["json_log"]
        else:
            json_log = {"content": payload.get("content", "")}

        if test_mode:
            # 预先插入 running 状态
            try:
                await db_service.create_test_workflow_entry(
                    db,
                    context_marker=context_marker,
                    model=model,
                    input_log=json_log,
                    status="running" if async_mode else "pending",
                    async_mode=async_mode,
                )
            except Exception:
                logger.warning("创建测试工作流记录失败", exc_info=True)

        async def _run_and_persist():
            async def progress_callback(phase: str, partial_steps: list):
                if test_mode:
                    try:
                        await db_service.update_test_workflow_entry(
                            db,
                            context_marker,
                            steps=partial_steps,
                            current_phase=phase,
                            status="running",
                        )
                    except Exception:
                        pass

            try:
                result = await orchestrate_workflow(
                    json_log=json_log,
                    model=model,
                    db=db,
                    progress_callback=progress_callback if test_mode else None,
                )
                if test_mode:
                    await db_service.update_test_workflow_entry(
                        db,
                        context_marker,
                        steps=result.get("steps"),
                        report_md=result.get("report_md"),
                        elapsed=result.get("elapsed"),
                        status="completed",
                        current_phase="done",
                    )
                return result
            except Exception as e:
                if test_mode:
                    await db_service.update_test_workflow_entry(
                        db,
                        context_marker,
                        status="failed",
                        error=str(e),
                        current_phase="failed",
                    )
                raise

        if async_mode:
            # 后台执行
            if background_tasks is not None:
                background_tasks.add_task(_run_and_persist)
            else:
                import asyncio
                asyncio.create_task(_run_and_persist())
            return {"status": "accepted", "context_marker": context_marker, "async": True, "model": model, "test_mode": test_mode}

        # 同步执行
        result = await _run_and_persist()
        # 将 context_marker 覆盖为我们指定的（orchestrator 内部可能生成自己的）
        result["context_marker"] = context_marker
        result["test_mode"] = test_mode
        result["async"] = False
        return result

    except Exception as e:
        logger.exception("workflow_generate 处理失败")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/workflow/test_result/{context_marker}", summary="查询 test_mode workflow 结果")
async def get_test_workflow_result(context_marker: str, db: AsyncSession = Depends(get_db)):
    row = await db_service.get_test_workflow_result(db, context_marker)
    if not row:
        raise HTTPException(status_code=404, detail="未找到测试结果")
    return {
        "context_marker": row.context_marker,
        "model": row.model,
        "status": row.status,
        "steps": row.steps,
        "report_md": row.report_md,
        "elapsed": row.elapsed,
        "async_mode": row.async_mode,
        "error": row.error,
        "created_at": str(row.created_at) if getattr(row, "created_at", None) else None,
    }

@router.get("/workflow/last", summary="最近 N 条 test workflow 结果")
async def list_last_workflows(
    n: int = Query(20, ge=1, le=100, description="返回条数"),
    db: AsyncSession = Depends(get_db),
):
    rows = await db_service.list_recent_test_workflows(db, limit=n)
    data = []
    for r in rows:
        data.append({
            "context_marker": r.context_marker,
            "model": r.model,
            "status": r.status,
            "current_phase": getattr(r, "current_phase", None),
            "created_at": str(r.created_at),
            "updated_at": str(getattr(r, "updated_at", None)) if getattr(r, "updated_at", None) else None,
            "async_mode": r.async_mode,
        })
    return {"items": data, "count": len(data)}

@router.post("/generate_rag")
async def generate(request: GenerateRequest, knowledge_sources: list[str]):
    try:
        response = generate_response_with_rag(request=request, knowledge_sources=knowledge_sources)
        return response
    except Exception as e:
        return {"error": str(e)}

@router.post("/upload_text_and_generate")
async def upload_text_and_generate(request: UploadTextAndGenerateRequest,db:AsyncSession = Depends(get_db)):
    try:
        response = await upload_text_and_generate_handler(request,db)
        print(response)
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

@router.post("/ebl_ai_results/feedback/{context_marker}", summary="提交反馈评分")
async def submit_feedback_score(
    context_marker: str,
    feedback: FeedbackScore,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
):
    """
    接收用户对某条分析结果的评分。
    如果评分达标，则在后台触发RAG入库任务。
    """
    # 1. 更新数据库中的反馈信息
    updated_record = await db_service.update_feedback_score(db, context_marker, feedback)
    if not updated_record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="未找到指定的记录")

    # 2. 检查分数，如果达标则添加后台任务
    if feedback.feedback_score >= 4:
        logger.info(f"记录 {context_marker} 评分达标({feedback.feedback_score})，准备加入RAG知识库。")
        background_tasks.add_task(rag_service.add_record_to_knowledge_base, context_marker)

    return {"status": "success", "message": "反馈已成功接收"}


@router.post(
    "/cr/save_to_sql_and_rag",
    response_model=BulkCreateResponse,
    summary="批量接收CR数据并存入数据库",
    description="接收一个CR数据列表，将其存入数据库。如果ISSUE_KEY已存在，则跳过该条记录。",
)
async def save_cr_data_to_sql_and_rag(
    items: List[CRItemCreate],
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
):
    inserted_ids, skipped_keys = await db_service.bulk_create_cr_items(db, items)

    # 为新插入的记录触发RAG入库后台任务
    for record_id in inserted_ids:
        background_tasks.add_task(rag_service.add_cr_to_knowledge_base, record_id)


    return {
        "inserted_count": len(inserted_ids),
        "skipped_count": len(skipped_keys),
        "inserted_ids": inserted_ids,
        "skipped_keys": skipped_keys,
    }
    
@router.get("/get_issue_report", summary="根据 context_marker 查询报告")
async def get_issue_report(
    context_marker: str = Query(..., description="上下文标识"),
    db: AsyncSession = Depends(get_db),
):
    try:
        data = await db_service.get_issue_report_by_context_marker(db, context_marker)
        if not data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="未找到对应的数据")
        return data
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("查询 issue_reports 失败")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))

@router.post("/issue_report/feedback/{context_marker}", summary="根据 context_marker 更新评分")
async def update_issue_report_feedback(
    context_marker: str = Path(..., description="上下文标识"),
    feedback: FeedbackScore = ...,
    db: AsyncSession = Depends(get_db),
):
    """
    请求体示例: { "feedback_score": 4 }
    """
    try:
        updated = await db_service.update_issue_report_feedback_score(
            db, context_marker, feedback.feedback_score
        )
        if not updated:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="未找到指定的记录")
        return {"status": "success", "data": updated}
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("更新反馈失败")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))

@router.post("/lc/upsert", summary="通用RAG入库（按模式）")
async def lc_upsert(
    items: List[CRItemCreate] = Body(..., description="待入库条目列表；不同模式对应不同schema"),
    mode: str = Query("cr", description="RAG模式，如 cr/ebl_ai/...")
):
    try:
        ids = await upsert_items(items, mode=mode)
        return {"inserted_ids": ids, "count": len(ids), "mode": mode}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/lc/invoke_rag", summary="RAG 链问答（按模式）")
async def invoke_rag(
    question: str = Query(..., description="问题文本"),
    mode: str = Query("cr", description="RAG模式，如 cr/ebl_ai/..."),
    background_tasks: BackgroundTasks = None,
):
    try:
        # 可选：后台并行一次（如需缓存热身）
        if background_tasks:
            background_tasks.add_task(invoke_rag_chain, question, mode)
        answer, formatted_docs = await invoke_rag_chain(question, mode)
        return {"status": "success", "answer": answer, "mode": mode, "docs": formatted_docs}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/lc/delete", summary="删除指定 RAG 模式的所有数据")
async def delete_rag_data(
    confirm: bool = Query(True, description="是否确认删除"),
    collection_name: str = Query(..., description="要删除的集合名称"),
    recreate: bool = Query(False, description="是否在删除后重新创建集合"),
):
    try:
        deleted_count = await delete_collection_data(collection_name, recreate, confirm)
        return {"status": "success", "deleted_count": deleted_count, "collection_name": collection_name}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))