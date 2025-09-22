import logging
from contextlib import asynccontextmanager
from app.api import endpoints
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.database import async_engine
from app.models.db_models import Base
from sqlalchemy import text
from app.services.rag_service import qdrant_client
from app.core.config import QDRANT_COLLECTION_NAME
from qdrant_client import models
import uvicorn

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",)
logger = logging.getLogger(__name__)

NOISY_LOGGERS = [
    "httpx",
    "urllib3",
    "qdrant_client",
    "langchain",
    "langchain_core",
    "langchain_community",
    "sentence_transformers",
    "transformers",
    "tokenizers",
]

for name in NOISY_LOGGERS:
    logging.getLogger(name).setLevel(logging.WARNING)



async def create_tables():
    """
    创建数据库表的异步函数。
    在应用启动时调用，确保所有模型的表都已创建。
    """
    async with async_engine.begin() as conn:
        # 找到所有继承自 Base 的模型类
        # 然后在数据库中创建对应的表（如果表不存在的话）
        await conn.run_sync(Base.metadata.create_all)
        # 运行时轻量迁移：为 test_workflow_results 增加缺失列（current_phase, updated_at）
        try:
            await conn.execute(text("ALTER TABLE test_workflow_results ADD COLUMN IF NOT EXISTS current_phase VARCHAR(32)"))
            await conn.execute(text("ALTER TABLE test_workflow_results ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT NOW()"))
        except Exception as e:
            logger.warning(f"轻量迁移(添加列)失败: {e}")

async def setup_qdrant():
    try:
        collections = qdrant_client.get_collections()
        collection_names = [c.name for c in collections.collections]
        if QDRANT_COLLECTION_NAME not in collection_names:
            logger.info(f"Qdrant集合 '{QDRANT_COLLECTION_NAME}' 不存在，正在创建...")
            qdrant_client.create_collection(
                collection_name=QDRANT_COLLECTION_NAME,
                vectors_config=models.VectorParams(size=384, distance=models.Distance.COSINE) # size要和你的模型输出维度一致
            )
            logger.info("Qdrant集合创建成功。")
    except Exception as e:
        logger.error(f"初始化Qdrant时出错: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("##  Application startup")
    await create_tables()  # 在启动时调用创建表的函数
    await setup_qdrant()
    yield
    logger.info("##  Application shutdown")
    await async_engine.dispose()  # 关闭数据库连接池

    

# 创建 FastAPI 应用实例
app = FastAPI(
    title="LogsAnalyzerServer",
    description="日志分析系统API服务器",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/api/v1/docs",
    redoc_url="/api/v1/redoc",
    openapi_url="/api/v1/openapi.json"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(endpoints.router, prefix="/api/v1")

if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=34210,
        reload=True,
        log_level="debug",
        reload_dirs=["app"],
    )