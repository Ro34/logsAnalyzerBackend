from app.models.db_models import CRCollection, EBLAIAnalysis

import logging
from qdrant_client import QdrantClient, models
from sentence_transformers import SentenceTransformer
from app.core.config import QDRANT_URL, QDRANT_API_KEY, QDRANT_COLLECTION_NAME, EMBEDDING_MODEL_NAME
from app.models.db_models import EBLAIAnalysis
from app.services import db_service
from app.core.database import AsyncSessionLocal

logger = logging.getLogger(__name__)
# 初始化 Qdrant 客户端和嵌入模型 (全局单例)
qdrant_client = QdrantClient(url=QDRANT_URL)
embedding_model = SentenceTransformer(EMBEDDING_MODEL_NAME)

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
    )


def format_for_rag(record: EBLAIAnalysis) -> str:
    ai_results = record.ai_result
    formatted_text = f"问题场景标识: {record.context_marker}\n\n"
    for issue in ai_results.get('proc_result', {}).get('critical_issues', []):
        formatted_text += f"关键问题(proc): {issue['description']}\n特征: {issue['characteristic_data']}\n\n"

    return formatted_text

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
                document = format_for_rag(record)

                # 3. 生成向量
                vector = embedding_model.encode(document).tolist()
                
                # 4. 准备存入Qdrant的数据点 (Point)
                point = models.PointStruct(
                    id=record.id,  # 使用主数据库的ID作为Qdrant中的点ID
                    vector=vector,
                    payload={
                        "context_marker": record.context_marker,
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
                

CR_QDRANT_COLLECTION_NAME = f"{QDRANT_COLLECTION_NAME}_cr"

def format_cr_for_rag(record: CRCollection) -> str:
    # 将 CR 条目格式化为可向量化文本
    comments_text = "\n".join(record.comments or [])
    return (
        f"CR ISSUE_KEY: {record.issue_key}\n"
        f"Summary: {record.summary or ''}\n"
        f"Comments:\n{comments_text}\n"
    )

def _ensure_cr_collection():
    # 确保 CR 专用向量集合存在
    try:
        qdrant_client.get_collection(CR_QDRANT_COLLECTION_NAME)
    except Exception:
        dim = embedding_model.get_sentence_embedding_dimension()
        qdrant_client.recreate_collection(
            collection_name=CR_QDRANT_COLLECTION_NAME,
            vectors_config=models.VectorParams(size=dim, distance=models.Distance.COSINE),
        )

async def add_cr_to_knowledge_base(record_id: int):
    logger.info(f"CR RAG任务开始：处理记录 ID {record_id}")
    _ensure_cr_collection()
    async with AsyncSessionLocal() as db:
        try:
            # 1. 取DB记录
            record = await db_service.get_cr_record_by_id(db, record_id)
            if not record:
                logger.error(f"CR RAG失败：未找到记录 ID {record_id}")
                return

            # 2. 格式化文档
            document = format_cr_for_rag(record)

            # 3. 生成向量
            vector = embedding_model.encode(document).tolist()

            # 4. 组装点
            point = models.PointStruct(
                id=record.id,  # 与 CR 表 id 对应（CR 使用独立集合避免冲突）
                vector=vector,
                payload={
                    "type": "cr",
                    "issue_key": record.issue_key,
                    "summary": record.summary,
                    "comments": record.comments,
                    "document": document,
                    "created_at": record.created_at.isoformat()
                }
            )

            # 5. 写入 Qdrant
            qdrant_client.upsert(
                collection_name=CR_QDRANT_COLLECTION_NAME,
                points=[point],
                wait=True
            )

            # 6. 更新CR表中的RAG状态
            await db_service.update_cr_rag_status(db, record_id, "completed")
            logger.info(f"CR RAG任务成功：记录 ID {record_id} 已入库")
        except Exception as e:
            logger.error(f"CR RAG任务异常：记录 ID {record_id} 出错: {e}", exc_info=True)
            await db_service.update_cr_rag_status(db, record_id, "failed")
