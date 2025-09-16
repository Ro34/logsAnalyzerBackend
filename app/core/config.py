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
OLLAMA_EMBEDDING_MODEL_NAME = "nomic-embed-text:latest"


# Qdrant / CR RAG 配置
CR_QDRANT_COLLECTION_NAME = os.environ.get("CR_QDRANT_COLLECTION_NAME")  # 如果未配置，rag_service 会自动使用 {QDRANT_COLLECTION_NAME}_cr
QDRANT_COLLECTION_NAME = "CR_Logs_KnowledgeBase_LC_test"

# 指定哪些顶层字段要加入到用于向量化的文本中（顺序会影响上下文拼接）
# 支持的顶层字段示例： "issue_key", "summary", "comments", "log_extract"
CR_RAG_INCLUDE_FIELDS = os.environ.get("CR_RAG_INCLUDE_FIELDS", "issue_key,summary,comments,log_extract").split(",")

# 如果要只挑选 log_extract 的子键（别名形式，例如 "power statistics","kernel wakelock" 等）
CR_RAG_INCLUDE_LOGEXTRACT_KEYS = os.environ.get(
    "CR_RAG_INCLUDE_LOGEXTRACT_KEYS",
    "power statistics,kernel wakelock,partial wakelock,cpu proc,gps,wifi,estimated power use"
).split(",")