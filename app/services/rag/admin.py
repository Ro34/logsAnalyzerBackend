import asyncio
from typing import Dict
from qdrant_client.models import VectorParams, Distance
from .vectorstore import qdrant_client, embedding_model_lc, _get_embedding_dim, ensure_qdrant_collection

async def delete_collection_data(collection_name: str, recreate: bool = True, confirm: bool = False) -> Dict[str, bool]:
    if not confirm:
        return {"deleted": False, "recreated": False}
    def _run():
        qdrant_client.delete_collection(collection_name=collection_name)
        recreated = False
        if recreate:
            ensure_qdrant_collection(collection_name, embedding_model_lc, force_recreate=False, distance=Distance.COSINE)
            recreated = True
        return {"deleted": True, "recreated": recreated}
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _run)