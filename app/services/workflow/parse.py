from typing import Dict, Any, Optional
import asyncio

from app.services.workflow.rules import load_rules, evaluate_rules
from app.services import llm_service


async def parse_logs(
    json_log: Dict[str, Any],
    model: Optional[str] = None,
    db: Any = None,
    llm_timeout: float = 30.0,
) -> Dict[str, Any]:
    """两步解析（结构化 JSON 日志）：
    1) 规则判定：可配置阈值、可回归测试
    2) LLM 推理：补充规则外和跨字段的可疑点

    返回结构：
    {
      "rules_findings": {"findings": [...], "summary": str},
      "llm_hypotheses": [{"hypothesis": str, "confidence": float, "why": str}],
      "summary": str
    }
    """
    # 1) 规则判定
    rules = load_rules(db=db)
    rules_res = evaluate_rules(json_log, rules)

    # 2) LLM 推理（容错：如果 llm_service 未实现对应方法，则降级为空结果）
    llm_res = {"hypotheses": [], "summary": ""}
    try:
        if hasattr(llm_service, "infer_issues_from_json"):
            infer_fn = getattr(llm_service, "infer_issues_from_json")
            if callable(infer_fn):
                raw = infer_fn(json_log=json_log, rules=rules, model=model)
                # async function
                if hasattr(raw, "__await__"):
                    try:
                        raw = await asyncio.wait_for(raw, timeout=llm_timeout)  # type: ignore
                    except (asyncio.TimeoutError, asyncio.CancelledError):
                        raw = {}
                else:
                    # sync fallback placed into thread + timeout
                    try:
                        raw = await asyncio.wait_for(asyncio.to_thread(lambda: infer_fn(json_log=json_log, rules=rules, model=model)), timeout=llm_timeout)
                    except (asyncio.TimeoutError, asyncio.CancelledError):
                        raw = {}
                if isinstance(raw, dict):
                    llm_res = {"hypotheses": raw.get("hypotheses", []), "summary": raw.get("summary", "")}
    except Exception:
        llm_res = {"hypotheses": [], "summary": ""}

    # 合并摘要
    parts = [rules_res.get("summary", ""), llm_res.get("summary", "")]
    summary = "；".join([p for p in parts if p]).strip("；")

    return {
        "rules_findings": rules_res,
        "llm_hypotheses": llm_res.get("hypotheses", []),
        "summary": summary,
    }
