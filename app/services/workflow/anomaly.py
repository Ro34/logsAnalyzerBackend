from typing import Dict, Any


def scan_anomalies(structured: Dict[str, Any]) -> Dict[str, Any]:
    """规则化检测：返回证据和摘要（供 RAG 查询）"""
    evidence = structured.get("evidence", [])
    topk = evidence[:2]
    summary = "；".join([e[:200] for e in topk])
    return {"topk": topk, "summary": summary, "count": len(topk)}
