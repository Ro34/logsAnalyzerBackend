# 临时兼容层：转发到新模块（建议后续删除本文件，改为从 app.services.rag 导入）
from app.services.rag import (
    register_mode,
    register_serializer,
    get_mode_config,
    get_vector_store,
    upsert_items,
    invoke_rag_chain,
    stream_rag_chain,
    delete_collection_data,
)