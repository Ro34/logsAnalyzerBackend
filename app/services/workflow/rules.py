"""Rules loading and evaluation utilities for structured JSON logs.

Design:
- Rules can come from DB in the future; currently provide in-memory defaults with TTL cache.
- Evaluate JSON logs against threshold-based rules and return structured findings and summary.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Tuple, Optional

# Simple in-memory cache for rules (TTL-based)
_RULES_CACHE: Optional[Tuple[float, Dict[str, Any]]] = None
_RULES_TTL_SECONDS = 300

# Default fallback rules. These are examples and should be adapted to your schema.
DEFAULT_RULES: Dict[str, Any] = {
    "wakelock.max_hold_ms": 10_000,  # Maximum acceptable wakelock hold duration
    "cpu.proc.max_pct": 85,  # Maximum acceptable CPU percentage for a single process
}


def load_rules(db: Any = None) -> Dict[str, Any]:
    """Load rules from DB (future) or fallback to defaults, with TTL caching.

    Args:
        db: Optional DB session/handle, reserved for future extension.

    Returns:
        Dict of rule key -> value.
    """
    global _RULES_CACHE
    now = time.time()
    if _RULES_CACHE and (now - _RULES_CACHE[0] < _RULES_TTL_SECONDS):
        return _RULES_CACHE[1]

    # TODO: Replace with DB fetch when available.
    rules = dict(DEFAULT_RULES)
    _RULES_CACHE = (now, rules)
    return rules


def evaluate_rules(json_log: Dict[str, Any], rules: Dict[str, Any]) -> Dict[str, Any]:
    """Evaluate JSON log with provided rules and return structured findings.

    Expected JSON shape (examples, adapt to your schema):
    {
        "cpu": {"processes": [{"name": "xxx", "pct": 92.1}, ...]},
        "wakelocks": [{"name": "xxx", "hold_ms": 12345}, ...],
        ...
    }

    Returns:
        {
          "findings": [
             {"id": str, "severity": str, "evidence": dict, "reason": str}
          ],
          "summary": str
        }
    """
    findings: List[Dict[str, Any]] = []

    # CPU process utilization rule
    cpu_max = rules.get("cpu.proc.max_pct", 90)
    for proc in json_log.get("cpu", {}).get("processes", []) or []:
        pct = float(proc.get("pct", 0) or 0)
        if pct >= float(cpu_max):
            findings.append({
                "id": "cpu.proc.max_pct",
                "severity": "high" if pct >= cpu_max + 10 else "medium",
                "evidence": {"proc": proc.get("name"), "pct": pct},
                "reason": f"进程 {proc.get('name')} CPU {pct}% 超过阈值 {cpu_max}%",
            })

    # Wakelock hold duration rule
    wl_max = int(rules.get("wakelock.max_hold_ms", 10_000) or 10_000)
    for wl in json_log.get("wakelocks", []) or []:
        hold_ms = int(wl.get("hold_ms", 0) or 0)
        if hold_ms >= wl_max:
            findings.append({
                "id": "wakelock.max_hold_ms",
                "severity": "medium" if hold_ms < wl_max * 2 else "high",
                "evidence": {"name": wl.get("name"), "hold_ms": hold_ms},
                "reason": f"wakelock {wl.get('name')} 持有 {hold_ms}ms 超过阈值 {wl_max}ms",
            })

    summary = "；".join([f["reason"] for f in findings])[:500]
    return {"findings": findings, "summary": summary}
