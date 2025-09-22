import time
import asyncio
from typing import Dict, Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.workflow.parse import parse_logs
from app.services.workflow.anomaly import scan_anomalies
from app.services import llm_service, db_service


async def _generate_report_with_timeout(
    parse_res: Dict[str, Any], 
    anomaly_res: Dict[str, Any], 
    model: str,
    timeout: float = 30.0
) -> tuple[str, Dict[str, Any]]:
    """生成报告的助手函数，带超时处理"""
    payload = {"parse": parse_res, "anomaly": anomaly_res}
    
    try:
        # 尝试使用专门的报告生成函数
        if hasattr(llm_service, "generate_report_from_context"):
            fn = getattr(llm_service, "generate_report_from_context")
            if callable(fn):
                result = await asyncio.wait_for(fn(payload=payload, model=model), timeout=timeout)
                if isinstance(result, tuple):
                    return str(result[0]), result[1] if len(result) > 1 else {}
                elif isinstance(result, dict):
                    return str(result.get("report_md", result)), {}
                else:
                    return str(result), {}
        
        # 降级：使用现有的generate_analysis
        if hasattr(llm_service, "generate_analysis"):
            gen_req = type(
                "_R",
                (),
                {"model": model, "prompt": str(payload), "stream": False, "temperature": None, "max_tokens": None},
            )
            result = await asyncio.wait_for(
                asyncio.to_thread(llm_service.generate_analysis, gen_req), 
                timeout=timeout
            )
            return getattr(result, "response", str(result)), {}
        
        # 最后兜底
        return "(no llm_service available to generate the report)", {}
        
    except asyncio.TimeoutError:
        return f"报告生成超时({timeout}s)", {"error": "timeout"}
    except Exception as e:
        return f"生成报告失败：{e}", {"error": str(e)}


async def orchestrate_workflow(
    json_log: Dict[str, Any],
    model: str = "ollama:local-model",
    db: Optional[AsyncSession] = None,
    parse_timeout: float = 15.0,
    anomaly_timeout: float = 20.0,
    report_timeout: float = 30.0,
    progress_callback: Optional[Any] = None,
) -> Dict[str, Any]:
    """编排 parse -> anomaly -> generate。

    输入为结构化 JSON 日志，内部会：
    1) 规则 + LLM 推理完成 parse
    2) 基于 parse 结果做 RAG 与判读（在 anomaly 中完成）
    3) 汇总上下文调用 LLM 生成最终报告
    """
    start_time = time.time()
    steps: list[Dict[str, Any]] = []

    # 1) parse with timeout
    try:
        parse_res = await asyncio.wait_for(
            parse_logs(
                json_log=json_log,
                model=model,
                db=db,
                llm_timeout=min(8.0, parse_timeout - 1) if parse_timeout > 2 else parse_timeout * 0.6,
            ),
            timeout=parse_timeout,
        )
        steps.append(
            {
                "step": "parse",
                "status": "done",
                "detail": f"rules:{len(parse_res.get('rules_findings',{}).get('findings',[]))}, llm:{len(parse_res.get('llm_hypotheses',[]))}",
                "error": None,
            }
        )
    except asyncio.TimeoutError:
        parse_res = {
            "rules_findings": {"findings": [], "summary": "解析超时"},
            "llm_hypotheses": [],
            "summary": "解析超时",
        }
        steps.append(
            {
                "step": "parse",
                "status": "degraded",
                "detail": f"解析超时({parse_timeout}s) - 使用空结果继续",
                "error": f"timeout:{parse_timeout}s",
            }
        )
    except Exception as e:
        parse_res = {
            "rules_findings": {"findings": [], "summary": f"解析失败: {e}"},
            "llm_hypotheses": [],
            "summary": f"解析失败: {e}",
        }
        steps.append(
            {
                "step": "parse",
                "status": "degraded",
                "detail": f"异常: {e}",
                "error": str(e),
            }
        )

    if progress_callback:
        try:
            await progress_callback("parse", steps.copy())
        except Exception:
            pass

    # 2) anomaly (includes RAG + optional LLM judging) with timeout
    try:
        anomaly_res = await asyncio.wait_for(scan_anomalies(parse_res, mode="cr"), timeout=anomaly_timeout)
        steps.append(
            {
                "step": "anomaly",
                "status": "done",
                "detail": f"queries:{len(anomaly_res.get('queries',[]))}, hits:{len(anomaly_res.get('hits',[]))}",
                "error": None,
            }
        )
    except asyncio.TimeoutError:
        anomaly_res = {"queries": [], "hits": [], "summary": "异常检测超时，跳过RAG检索"}
        steps.append(
            {
                "step": "anomaly",
                "status": "degraded",
                "detail": f"异常检测超时({anomaly_timeout}s) - 使用降级模式继续",
                "error": f"timeout:{anomaly_timeout}s",
            }
        )
    except Exception as e:
        anomaly_res = {"queries": [], "hits": [], "summary": f"异常检测失败: {e}"}
        steps.append(
            {
                "step": "anomaly",
                "status": "degraded",
                "detail": f"异常: {e}",
                "error": str(e),
            }
        )

    if progress_callback:
        try:
            await progress_callback("anomaly", steps.copy())
        except Exception:
            pass

    # 3) generate report with timeout
    report_md, meta = await _generate_report_with_timeout(parse_res, anomaly_res, model, report_timeout)
    if meta.get("error"):
        steps.append({"step": "generate", "status": "fail", "detail": meta["error"], "error": meta.get("error")})
    else:
        steps.append({"step": "generate", "status": "done", "detail": f"model:{model}", "error": None})

    if progress_callback:
        try:
            await progress_callback("generate", steps.copy())
        except Exception:
            pass

    context_marker = None
    if db is not None:
        try:
            context_marker = await db_service.create_generate_log(
                db, request_model=model, prompt={"parse": parse_res, "anomaly": anomaly_res}, result={"report_md": report_md, "steps": steps}
            )
        except Exception:
            context_marker = None

    elapsed = time.time() - start_time
    return {
        "steps": steps,
        "report_md": report_md,
        "context_marker": context_marker or f"ctx-{int(time.time())}",
        "model": model,
        "elapsed": elapsed,
    }
