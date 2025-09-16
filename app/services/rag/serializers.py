from typing import Any, Dict, Iterable, Tuple
import uuid
from app.models.schema import CRItemCreate
from .registry import register_serializer

def _to_dict(model_obj) -> Dict[str, Any]:
    if hasattr(model_obj, "model_dump"):
        return model_obj.model_dump(by_alias=True)
    return model_obj.__dict__ if hasattr(model_obj, "__dict__") else dict(model_obj)

def cr_item_to_text_and_meta(item: CRItemCreate) -> Tuple[str, Dict[str, Any]]:
    issue_key = item.issue_key
    summary = item.summary or ""
    comments = item.comments or []

    log_extract_text = ""
    if item.log_extract:
        le = _to_dict(item.log_extract)
        parts = []
        for k, v in le.items():
            if not v:
                continue
            if isinstance(v, list):
                parts.append(f"{k}: " + "; ".join(v))
            else:
                parts.append(f"{k}: {v}")
        log_extract_text = "\n".join(parts)

    comments_text = "\n".join(comments)
    text = (
        f"ISSUE_KEY: {issue_key}\n"
        f"Summary:\n{summary}\n\n"
        f"Comments:\n{comments_text}\n\n"
        f"Log Extract:\n{log_extract_text}"
    ).strip()

    metadata = {
        "type": "cr",
        "issue_key": issue_key,
        "has_log_extract": bool(item.log_extract),
    }
    return text, metadata

def cr_serializer(item: CRItemCreate) -> Iterable[Tuple[str, Dict[str, Any], str]]:
    text, meta = cr_item_to_text_and_meta(item)
    uid = uuid.uuid5(uuid.NAMESPACE_URL, f"cr::{item.issue_key}")
    yield text, meta, str(uid)

def init_serializers():
    register_serializer("cr", cr_serializer)