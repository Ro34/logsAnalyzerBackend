import time
import uuid
from typing import List, Dict, Any


def make_context_marker(prefix: str = "ctx") -> str:
    return f"{prefix}-{int(time.time())}-{uuid.uuid4().hex[:8]}"


def format_steps(steps: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return steps
