import logging
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from qdrant_client.models import Distance
from langchain_qdrant import QdrantVectorStore

from app.core.config import QDRANT_COLLECTION_NAME
from .vectorstore import make_vector_store, embedding_model_lc

logger = logging.getLogger(__name__)

@dataclass
class ModeConfig:
    name: str
    collection_name: str
    embedding: Any
    distance: Distance = Distance.COSINE
    k: int = 5
    score_threshold: float = 0.0

MODE_REGISTRY: Dict[str, ModeConfig] = {}
VECTOR_STORES: Dict[str, QdrantVectorStore] = {}
SERIALIZERS: Dict[str, Callable[[Any], Iterable[Tuple[str, Dict[str, Any], str]]]] = {}

def register_mode(name: str, collection_name: str, embedding: Optional[Any] = None, **kwargs):
    emb = embedding or embedding_model_lc
    cfg = ModeConfig(name=name, collection_name=collection_name, embedding=emb, **kwargs)
    MODE_REGISTRY[name] = cfg
    VECTOR_STORES[name] = make_vector_store(collection_name, emb)
    logger.info("Registered mode '%s' -> collection='%s'", name, collection_name)

def get_mode_config(mode: str) -> ModeConfig:
    if mode not in MODE_REGISTRY:
        raise ValueError(f"未注册的 RAG 模式: {mode}")
    return MODE_REGISTRY[mode]

def get_vector_store(mode: str) -> QdrantVectorStore:
    if mode not in VECTOR_STORES:
        raise ValueError(f"未注册的 RAG 模式: {mode}")
    return VECTOR_STORES[mode]

def register_serializer(mode: str, serializer: Callable[[Any], Iterable[Tuple[str, Dict[str, Any], str]]]):
    SERIALIZERS[mode] = serializer

def get_serializer(mode: str):
    if mode not in SERIALIZERS:
        raise ValueError(f"未为模式 '{mode}' 注册 serializer")
    return SERIALIZERS[mode]

# 默认注册一个 CR 模式（使用全局默认集合名）
def init_default_modes():
    register_mode("cr", QDRANT_COLLECTION_NAME, embedding=embedding_model_lc)