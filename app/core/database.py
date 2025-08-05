from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from .config import DATABASE_URL
from typing import AsyncGenerator


# 创建异步数据库引擎
async_engine = create_async_engine(
    DATABASE_URL, # 使用异步数据库URL 
    echo=True, # 显示生成的SQL语句，调试时很有用
    pool_pre_ping=True,# 检查连接是否可用
    )

# 创建异步会话工厂
AsyncSessionLocal = async_sessionmaker(
    bind=async_engine, # 绑定引擎
    class_=AsyncSession, # 使用异步会话类
    expire_on_commit=False # 提交后不自动过期对象
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI 依赖项，用于获取数据库会话。
    为每个请求创建一个新会话，并在请求结束后关闭它。
    """
    async with AsyncSessionLocal() as session:
        yield session