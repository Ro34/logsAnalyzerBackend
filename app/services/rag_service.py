from app.models.db_models import CRCollection, EBLAIAnalysis

import logging
from qdrant_client import QdrantClient, models
from sentence_transformers import SentenceTransformer
from app.core.config import (
    CR_RAG_INCLUDE_FIELDS,
    CR_RAG_INCLUDE_LOGEXTRACT_KEYS,
    QDRANT_URL,
    QDRANT_API_KEY,
    QDRANT_COLLECTION_NAME,
    EMBEDDING_MODEL_NAME,
    CR_QDRANT_COLLECTION_NAME,
)
from app.models.db_models import EBLAIAnalysis
from app.services import db_service
from app.core.database import AsyncSessionLocal
from sqlalchemy import select ,update
from sqlalchemy.ext.asyncio import AsyncSession

from langchain_community.vectorstores import Qdrant



logger = logging.getLogger(__name__)
# 初始化 Qdrant 客户端和嵌入模型 (全局单例)
qdrant_client = QdrantClient(url=QDRANT_URL)
embedding_model = SentenceTransformer(EMBEDDING_MODEL_NAME)
embedding_model_lc = SentenceTransformer(EMBEDDING_MODEL_NAME)
# 将 Qdrant 客户端封装成 LangChain VectorStore 接口
qdrant_lc = Qdrant(
    client=qdrant_client,
    collection_name=CR_QDRANT_COLLECTION_NAME,
    embeddings=embedding_model_lc,
)


def search_knowledge_base(
    query: str,
    top_k: int = 5,
    sources: list[str] = ("ebl_ai", "cr"),
    min_score: float = 0.0,
) -> list[dict]:
    """
    基于用户query到 Qdrant 中检索上下文，返回聚合后的 top_k 片段。
    sources: "ebl_ai" -> QDRANT_COLLECTION_NAME, "cr" -> CR_QDRANT_COLLECTION_NAME
    """
    vector = embedding_model.encode(query).tolist()
    all_hits: list[dict] = []

    def _safe_search(collection_name: str):
        try:
            return qdrant_client.search(
                collection_name=collection_name,
                query_vector=vector,
                limit=top_k,
            )
        except Exception:
            return []

    # ebl_ai
    if "ebl_ai" in sources:
        hits = _safe_search(QDRANT_COLLECTION_NAME)
        for h in hits:
            if h.score is not None and h.score >= min_score:
                all_hits.append({
                    "source": "ebl_ai",
                    "id": h.id,
                    "score": float(h.score),
                    "text": (h.payload or {}).get("document", ""),
                })

    # cr
    if "cr" in sources:
        hits = _safe_search(CR_QDRANT_COLLECTION_NAME)
        for h in hits:
            if h.score is not None and h.score >= min_score:
                all_hits.append({
                    "source": "cr",
                    "id": h.id,
                    "score": float(h.score),
                    "text": (h.payload or {}).get("document", ""),
                })

    # 融合排序，取 top_k
    all_hits.sort(key=lambda x: x["score"], reverse=True)
    return all_hits[:top_k]

def build_rag_prompt(user_prompt: str, contexts: list[dict]) -> str:
    """
    将检索到的 contexts 拼接为提示词前置上下文。
    """
    if not contexts:
        return user_prompt
    ctx = "\n\n---\n\n".join(
        f"[{c['source']}|score={c['score']:.3f}] {c['text']}".strip()
        for c in contexts if c.get("text")
    )
    return (
        "你将看到若干参考上下文片段，请优先基于这些内容作答；若参考中无答案，请明确说明。\n"
        f"参考资料：\n{ctx}\n\n"
        f"问题：\n{user_prompt}"
        f"使用中文回答！"
    )


def format_cr_for_rag(record: CRCollection) -> str:
    # 将 CR 条目格式化为可向量化文本
    comments_text = "\n".join(record.comments or [])
    log_extract_text = ""
    if record.log_extract:
        # 格式化 log_extract 为文本
        for key, value in record.log_extract.items():
            if isinstance(value, list):
                log_extract_text += f"{key}: {'; '.join(value)}\n"
            else:
                log_extract_text += f"{key}: {value}\n"
    
    return (
        f"CR ISSUE_KEY: {record.issue_key}\n"
        f"Summary: {record.summary or ''}\n"
        f"Comments:\n{comments_text}\n"
        f"Log Extract:\n{log_extract_text}"
    )

async def add_to_knowledge_base(document: str, record_id: int):
    logger.info(f"RAG任务开始：处理记录 ID {record_id}")
    async with AsyncSessionLocal() as db:
            try:
                # 1. 获取数据库记录
                record = await db_service.get_analysis_record_by_id(db, record_id)
                if not record:
                    logger.error(f"RAG任务失败：未找到记录 ID {record_id}")
                    return

                # 2. 将记录格式化为文本文档
                document = format_cr_for_rag(record)

                # 3. 生成向量
                vector = embedding_model.encode(document).tolist()
                
                # 4. 准备存入Qdrant的数据点 (Point)
                point = models.PointStruct(
                    id=record.id,  # 与 CR 表 id 对应（CR 使用独立集合避免冲突）
                    vector=vector,
                    payload={
                        "type": "cr",
                        "issue_key": record.issue_key,
                        "summary": record.summary,
                        "comments": record.comments,
                        "log_extract": record.log_extract,  # 新增字段
                        "document": document,
                        "created_at": record.created_at.isoformat()
                    }
                )
                
                # 5. 上传到Qdrant
                qdrant_client.upsert(
                    collection_name=QDRANT_COLLECTION_NAME,
                    points=[point],
                    wait=True # 等待操作完成
                )
                
                # 6. 更新主数据库中的RAG状态
                await db_service.update_rag_status(db, record_id, "completed")
                logger.info(f"RAG任务成功：记录 ID {record_id} 已存入知识库")

            except Exception as e:
                logger.error(f"RAG任务异常：处理记录 ID {record_id} 时出错: {e}", exc_info=True)
                # 即使失败也要更新状态，避免重复处理
                await db_service.update_rag_status(db, record_id, "failed")
                

# CR collection name default
if not CR_QDRANT_COLLECTION_NAME:
    CR_QDRANT_COLLECTION_NAME = f"CR_Logs_KnowledgeBase"

def format_cr_for_rag(record: CRCollection) -> str:
    # 将 CR 条目格式化为可向量化文本
    comments_text = "\n".join(record.comments or [])
    return (
        f"CR ISSUE_KEY: {record.issue_key}\n"
        f"Summary: {record.summary or ''}\n"
        f"Comments:\n{comments_text}\n"
    )

def _ensure_cr_collection():
    """
    确保 CR 的 Qdrant collection 存在。若不存在则创建（保留已有 collection 不做删除）。
    """
    try:
        # 尝试获取 collection 信息
        existing = qdrant_client.get_collection(collection_name=CR_QDRANT_COLLECTION_NAME)
        logger.debug(f"CR collection info: {existing}")
        logger.debug(f"CR collection exists: {CR_QDRANT_COLLECTION_NAME}")
    except Exception:
        # 创建 collection，需要向量维度
        try:
            dim = embedding_model.get_sentence_embedding_dimension()
        except Exception:
            # 兜底值
            dim = 768
        logger.info(f"创建 CR Qdrant collection: {CR_QDRANT_COLLECTION_NAME}, dim={dim}")
        qdrant_client.create_collection(
            collection_name=CR_QDRANT_COLLECTION_NAME,
            vectors=models.VectorParams(size=dim, distance=models.Distance.COSINE)
        )
def _build_cr_document_for_rag(record: CRCollection) -> str:
    """
    根据配置 CR_RAG_INCLUDE_FIELDS 与 CR_RAG_INCLUDE_LOGEXTRACT_KEYS 生成用于向量化的纯文本 document。
    CR_RAG_INCLUDE_FIELDS 控制哪些顶层字段会被包含（order matters）。
    对 log_extract 仅挑选 CR_RAG_INCLUDE_LOGEXTRACT_KEYS 中指定的子键（别名，如 'power statistics'）。
    """
    parts = []
    for field in CR_RAG_INCLUDE_FIELDS:
        field = field.strip()
        if field == "issue_key":
            parts.append(f"ISSUE_KEY: {record.issue_key}")
        elif field == "summary":
            parts.append(f"Summary: {record.summary or ''}")
        elif field == "comments":
            comments_text = "\n".join(record.comments or [])
            parts.append(f"Comments:\n{comments_text}")
        elif field == "log_extract":
            if record.log_extract:
                # record.log_extract 存储在 DB 中是 JSON（别名键）
                le_parts = []
                for subkey in CR_RAG_INCLUDE_LOGEXTRACT_KEYS:
                    subkey = subkey.strip()
                    if subkey in (record.log_extract or {}):
                        val = record.log_extract.get(subkey)
                        if isinstance(val, list):
                            le_parts.append(f"{subkey}: {'; '.join(val)}")
                        else:
                            le_parts.append(f"{subkey}: {val}")
                if le_parts:
                    parts.append("Log Extract:\n" + "\n".join(le_parts))
    # 最终拼接成一段文本
    return "\n\n".join(parts).strip()



async def add_cr_to_knowledge_base(record_id: int):
    """
    把指定 CRCollection 记录向量化并写入 Qdrant。
    """
    logger.info(f"CR RAG 任务开始：处理记录 ID {record_id}")
    _ensure_cr_collection()

    async with AsyncSessionLocal() as db:
        stmt = select(CRCollection).where(CRCollection.id == record_id)
        res = await db.execute(stmt)
        record = res.scalar_one_or_none()
        if not record:
            logger.warning(f"未找到 CR 记录 id={record_id}")
            return

        document = _build_cr_document_for_rag(record)
        if not document:
            logger.info(f"记录 id={record_id} 无需加入 RAG（按配置未选择任何字段或内容为空）")
            # 如果需要，可以把 rag_status 标记为 skipped
            await update_cr_rag_status_local(db, record_id, "skipped")
            return

        # 向量化
        try:
            vector = embedding_model.encode(document).tolist()
        except Exception as e:
            logger.exception(f"向量化失败 id={record_id}: {e}")
            await update_cr_rag_status_local(db, record_id, "failed")
            return

        # 组装 point 并 upsert
        point = models.PointStruct(
            id=record.id,
            vector=vector,
            payload={
                "type": "cr",
                "issue_key": record.issue_key,
                "summary": record.summary,
                "comments": record.comments,
                "log_extract": record.log_extract,
                "document": document,
                "created_at": record.created_at.isoformat() if record.created_at else None,
            }
        )
        try:
            qdrant_client.upsert(collection_name=CR_QDRANT_COLLECTION_NAME, points=[point])
            await update_cr_rag_status_local(db, record_id, "completed")
            logger.info(f"CR id={record_id} 已写入 Qdrant collection={CR_QDRANT_COLLECTION_NAME}")
        except Exception as e:
            logger.exception(f"写入 Qdrant 失败 id={record_id}: {e}")
            await update_cr_rag_status_local(db, record_id, "failed")

async def update_cr_rag_status_local(db: AsyncSession, record_id: int, status: str):
    """
    内部使用：在已有 async session 中更新 CRCollection.rag_status。
    """
    try:
        stmt = (
            update(CRCollection)
            .where(CRCollection.id == record_id)
            .values(rag_status=status)
        )
        await db.execute(stmt)
        await db.commit()
    except Exception:
        await db.rollback()
        logger.exception(f"更新 CR rag_status 失败 id={record_id}")