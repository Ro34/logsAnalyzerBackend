OLLAMA_BASE_URL = "http://10.110.7.81:11434"
import os

DATABASE_URL = os.getenv(
	"DATABASE_URL",
	"postgresql+asyncpg://testuser:testpass@10.110.7.81:35432/testdb"
)

# Qdrant 配置
QDRANT_URL = "http://10.110.7.81:6333"  # 你的 Qdrant 服务地址
QDRANT_API_KEY = None # 如果你的Qdrant需要API Key
QDRANT_COLLECTION_NAME = "ebl_ai_knowledge_base" # 定义集合名称
EMBEDDING_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"