import logging
from contextlib import asynccontextmanager
from app.api import endpoints
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.database import async_engine
from app.models.db_models import Base
import uvicorn

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

async def create_tables():
    """
    创建数据库表的异步函数。
    在应用启动时调用，确保所有模型的表都已创建。
    """
    async with async_engine.begin() as conn:
        # 找到所有继承自 Base 的模型类
        # 然后在数据库中创建对应的表（如果表不存在的话）
        await conn.run_sync(Base.metadata.create_all)

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("##  Application startup")
    await create_tables()  # 在启动时调用创建表的函数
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
        port=11034,
        reload=True,
        log_level="debug",
        reload_dirs=["app"],
    )