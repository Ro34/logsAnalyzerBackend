import asyncio
from typing import Any, Dict, List
from .registry import get_vector_store, get_serializer

async def _to_thread(func, *args, **kwargs):
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: func(*args, **kwargs))

async def upsert_items(items: List[Any], mode: str = "cr") -> List[str]:
    serializer = get_serializer(mode)
    vs = get_vector_store(mode)

    texts: List[str] = []
    metadatas: List[Dict[str, Any]] = []
    ids: List[str] = []
    for obj in items:
        for text, meta, vid in serializer(obj):
            texts.append(text)
            metadatas.append(meta)
            ids.append(vid)

    written_ids = await _to_thread(vs.add_texts, texts=texts, metadatas=metadatas, ids=ids)
    return written_ids