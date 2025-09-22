from typing import Dict, Any, List
import asyncio

from app.services.rag_service_lc import invoke_rag_chain
from app.core.config import (
    ANOMALY_QUERY_TIMEOUT,
    ANOMALY_OVERALL_TIMEOUT,
    ANOMALY_MAX_CONCURRENCY,
)
from app.services import llm_service


def _build_queries(parse_result: Dict[str, Any], include_rule_cases: bool = False) -> List[str]:
    qs: List[str] = []
    
    # 优先策略：主要检索LLM假设（不确定性问题需要历史案例佐证）
    for h in parse_result.get("llm_hypotheses", []) or []:
        hyp = h.get("hypothesis") or h.get("desc") or ""
        confidence = h.get("confidence", 1.0)
        # 只检索高置信度的假设，避免噪音
        if hyp and confidence >= 0.6:
            qs.append(hyp)
    
    # 可选：对高严重级别规则补充检索（获取处置经验/解决方案）
    if include_rule_cases:
        for f in parse_result.get("rules_findings", {}).get("findings", []) or []:
            severity = f.get("severity", "")
            if severity in ["high", "critical"]:
                rule_id = f.get("id", "")
                reason = f.get("reason", "")
                # 构造面向解决方案的查询
                qs.append(f"解决方案 {rule_id} {reason}")
    
    # 3) Fallback to summary（仅在没有具体假设时）
    if not qs and parse_result.get("summary"):
        qs.append(parse_result["summary"])
    
    # deduplicate and trim
    dedup = []
    seen = set()
    for q in qs:
        qn = q.strip()
        if qn and qn not in seen:
            seen.add(qn)
            dedup.append(qn)
    return dedup[:8]


async def scan_anomalies(
    parse_result: Dict[str, Any], 
    mode: str = "cr", 
    top_k: int = 4,
    include_rule_cases: bool = False,
    query_timeout: float = ANOMALY_QUERY_TIMEOUT,
    overall_timeout: float = ANOMALY_OVERALL_TIMEOUT,
    max_concurrency: int = ANOMALY_MAX_CONCURRENCY,
) -> Dict[str, Any]:
    """Query vector store for evidence and optionally judge support with LLM.

    Args:
        parse_result: 解析结果，包含rules_findings和llm_hypotheses
        mode: RAG模式
        top_k: 每个查询返回的最大结果数
        include_rule_cases: 是否对规则结果也进行检索（默认False，只检索LLM假设）
        query_timeout: 单个查询的超时时间（秒）

    Returns:
        {
          "queries": [...],
          "hits": [{"query": str, "doc": Any, "score": float, "support": str, "why": str}],
          "summary": str
        }
    """
    queries = _build_queries(parse_result, include_rule_cases=include_rule_cases)
    hits: List[Dict[str, Any]] = []
    
    semaphore = asyncio.Semaphore(max(1, max_concurrency))

    async def _do_query(q: str):
        async with semaphore:
            try:
                answer, docs = await asyncio.wait_for(
                    invoke_rag_chain(q, mode=mode), timeout=query_timeout
                )
                local_hits = []
                for d in (docs or [])[:top_k]:
                    rec = {"query": q, "doc": d, "score": float(d.get("score", 0) if isinstance(d, dict) else 0.0)}
                    local_hits.append(rec)
                return local_hits
            except asyncio.TimeoutError:
                return [{"query": q, "doc": {"error": "timeout"}, "score": 0.0}]
            except Exception as e:
                return [{"query": q, "doc": {"error": f"fail:{e}"}, "score": 0.0}]

    async def _gather_with_overall(qs):
        tasks = [asyncio.create_task(_do_query(q)) for q in qs]
        done, pending = await asyncio.wait(tasks, timeout=overall_timeout)
        for p in pending:
            p.cancel()
        all_hits = []
        for d in done:
            try:
                all_hits.extend(d.result())
            except Exception:
                continue
        if pending:
            # 为被整体超时取消的 Query 添加占位
            cancelled_count = len(pending)
            for _ in range(cancelled_count):
                all_hits.append({"query": "(cancelled)", "doc": {"error": "overall-timeout"}, "score": 0.0})
        return all_hits

    hits = await _gather_with_overall(queries)

    # Optional LLM judging
    judged = {"hits": hits, "summary": ""}
    try:
        if hasattr(llm_service, "judge_support_with_cases") and hits:
            fn = getattr(llm_service, "judge_support_with_cases")
            if callable(fn):
                # 只对有效hits进行判断（排除timeout等错误）
                valid_hits = [h for h in hits if not h.get("doc", {}).get("error")]
                if valid_hits:
                    res = fn(parse_result=parse_result, hits=valid_hits, model=None)
                    if hasattr(res, "__await__"):
                        res = await res  # type: ignore
                    if isinstance(res, dict):
                        judged = {"hits": res.get("hits", hits), "summary": res.get("summary", "")}
    except Exception:
        # 判断失败不影响流程，保留原始hits
        judged = {"hits": hits, "summary": ""}

    return {"queries": queries, "hits": judged.get("hits", hits), "summary": judged.get("summary", "")}
