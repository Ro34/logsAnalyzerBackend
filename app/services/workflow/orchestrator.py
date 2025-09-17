import time
import asyncio
from typing import Dict, Any, Optional
from app.services.workflow.parse import parse_logs
from app.services.workflow.anomaly import scan_anomalies
from app.services.rag_service_lc import invoke_rag_chain
from app.services.llm_service import generate_analysis
from app.services import db_service
from sqlalchemy.ext.asyncio import AsyncSession


async def orchestrate_workflow(
    content: str,
    model: str = "ollama:local-model",
    db: Optional[AsyncSession] = None,
    sync: bool = True,
) -> Dict[str, Any]:
    """编排 parse -> anomaly -> rag -> generate。返回统一结构。"""
    start_time = time.time()
    steps = []
    try:
        structured = parse_logs(content)
        steps.append({"step": "parse", "status": "done", "detail": f"segments: {len(structured.get('segments', []))}"})

        anomalies = scan_anomalies(structured)
        steps.append({"step": "anomaly", "status": "done", "detail": f"found {anomalies.get('count', 0)} items"})

        query = anomalies.get("summary") or structured.get("summary", "")
        try:
            answer, docs = await invoke_rag_chain(query, mode="cr")
            steps.append({"step": "rag", "status": "done", "detail": f"hit {len(docs)} docs"})
        except Exception as e:
            steps.append({"step": "rag", "status": "fail", "detail": str(e)})
            answer, docs = None, []

        # 构造 prompt/payload 并调用 LLM 服务生成报告
        prompt_payload = {"structured": structured, "anomalies": anomalies, "references": docs, "model": model}
        # generate_analysis 期望一个 GenerateRequest；这里暂用同步调用封装
        report = generate_analysis(
            type("R", (), {"model": model, "prompt": str(prompt_payload), "stream": False, "temperature": None, "max_tokens": None})
        )
        report_md = getattr(report, "response", "")
        steps.append({"step": "generate", "status": "done", "detail": f"model:{model}"})

        context_marker = None
        if db is not None:
            try:
                context_marker = await db_service.create_generate_log(db, request_model=model, prompt=str(prompt_payload), result=report)
            except Exception:
                context_marker = None

        elapsed = time.time() - start_time
        return {"steps": steps, "report_md": report_md, "context_marker": context_marker or f"ctx-{int(time.time())}", "model": model, "elapsed": elapsed}
    except Exception as e:
        steps.append({"step": "error", "status": "fail", "detail": str(e)})
        raise
