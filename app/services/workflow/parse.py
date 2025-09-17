import re
from typing import Dict, Any


def parse_logs(content: str) -> Dict[str, Any]:
    """最小实现：按空行分段，提取关键词，生成简单 summary"""
    segments = [s.strip() for s in re.split(r"\n\s*\n", content) if s.strip()]
    evidence = [s for s in segments if ("wakelock" in s.lower() or "cpu" in s.lower())][:5]
    summary = evidence[0][:300] if evidence else (segments[0][:300] if segments else "")
    return {"segments": segments, "evidence": evidence, "summary": summary}
