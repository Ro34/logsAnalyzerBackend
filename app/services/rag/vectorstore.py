import logging
from typing import Any, Optional
from qdrant_client import QdrantClient
from qdrant_client.models import VectorParams, Distance
from langchain_ollama import OllamaEmbeddings
from langchain_qdrant import QdrantVectorStore

from app.core.config import QDRANT_URL, OLLAMA_EMBEDDING_MODEL_NAME

logger = logging.getLogger(__name__)

# 单例 client 与默认 Embeddings
qdrant_client = QdrantClient(url=QDRANT_URL)
embedding_model_lc = OllamaEmbeddings(model=OLLAMA_EMBEDDING_MODEL_NAME)

def _get_embedding_dim(embedding) -> int:
    # 尽量兼容各种实现
    vec = None
    try:
        vec = embedding.embed_query("ping")
    except Exception:
        try:
            if hasattr(embedding, "embed_documents"):
                tmp = embedding.embed_documents(["ping"])
                vec = tmp[0] if tmp else None
            elif hasattr(embedding, "dimension"):
                return int(embedding.dimension)
        except Exception:
            pass
    if vec is None:
        raise RuntimeError("无法获取嵌入向量以确定维度。")
    try:
        if hasattr(vec, "__len__") and (not hasattr(vec[0], "__len__")):
            return len(vec)
        if hasattr(vec[0], "__len__"):
            return len(vec[0])
    except Exception:
        pass
    raise RuntimeError("无法解析 embedding 返回值以确定维度。")

def ensure_qdrant_collection(collection_name: str, embedding: Any, force_recreate: bool = False, distance: Distance = Distance.COSINE):
    try:
        info = qdrant_client.get_collection(collection_name=collection_name)
        existing_dim = None
        try:
            cfg = info.vectors_config
            cfg_dict = cfg.to_dict() if hasattr(cfg, "to_dict") else cfg
            if isinstance(cfg_dict, dict):
                vector_info = cfg_dict.get("default") or cfg_dict.get(collection_name) or cfg_dict
                existing_dim = vector_info.get("size") if isinstance(vector_info, dict) else getattr(vector_info, "size", None)
        except Exception:
            existing_dim = None
    except Exception:
        info = None
        existing_dim = None

    dim = _get_embedding_dim(embedding)

    if info is None:
        qdrant_client.create_collection(
            collection_name=collection_name,
            vectors_config=VectorParams(size=dim, distance=distance),
        )
        logger.info("Created Qdrant collection '%s' dim=%s", collection_name, dim)
        return

    if existing_dim is None:
        logger.warning("无法确定现有 collection %s 的向量维度，建议手动检查。", collection_name)
        return

    if existing_dim != dim:
        msg = f"Existing collection dim={existing_dim}, current embedding dim={dim}."
        if force_recreate:
            logger.warning("%s 将删除并重建 collection（数据将丢失）", msg)
            qdrant_client.delete_collection(collection_name=collection_name)
            qdrant_client.create_collection(
                collection_name=collection_name,
                vectors_config=VectorParams(size=dim, distance=distance),
            )
            logger.info("Recreated Qdrant collection '%s' dim=%s", collection_name, dim)
        else:
            raise RuntimeError(msg + " 设置 force_recreate=True 可自动重建，或更换新的 collection 并重建索引。")

def make_vector_store(collection_name: str, embedding: Optional[Any] = None) -> QdrantVectorStore:
    emb = embedding or embedding_model_lc
    ensure_qdrant_collection(collection_name, emb, force_recreate=False)
    return QdrantVectorStore(client=qdrant_client, collection_name=collection_name, embedding=emb)