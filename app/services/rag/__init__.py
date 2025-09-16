from .registry import (
    init_default_modes,
    register_mode,
    register_serializer,
    get_mode_config,
    get_vector_store,
)
from .serializers import init_serializers
from .ingestion import upsert_items
from .chains import invoke_rag_chain, stream_rag_chain
from .admin import delete_collection_data

# 初始化默认模式与序列化器
init_default_modes()
init_serializers()

__all__ = [
    "register_mode",
    "register_serializer",
    "get_mode_config",
    "get_vector_store",
    "upsert_items",
    "invoke_rag_chain",
    "stream_rag_chain",
    "delete_collection_data",
]


# 懒加载
import importlib

# def _mod(name: str):
#     return importlib.import_module(f"app.services.rag.{name}")

# def register_mode(*args, **kwargs): return _mod("registry").register_mode(*args, **kwargs)
# def register_serializer(*args, **kwargs): return _mod("registry").register_serializer(*args, **kwargs)
# def get_mode_config(*args, **kwargs): return _mod("registry").get_mode_config(*args, **kwargs)
# def get_vector_store(*args, **kwargs): return _mod("registry").get_vector_store(*args, **kwargs)
# def upsert_items(*args, **kwargs): return _mod("ingestion").upsert_items(*args, **kwargs)
# def invoke_rag_chain(*args, **kwargs): return _mod("chains").invoke_rag_chain(*args, **kwargs)
# def stream_rag_chain(*args, **kwargs): return _mod("chains").stream_rag_chain(*args, **kwargs)
# def delete_collection_data(*args, **kwargs): return _mod("admin").delete_collection_data(*args, **kwargs)