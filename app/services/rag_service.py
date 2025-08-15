from app.models.db_models import EBLAIAnalysis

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