from fastapi import APIRouter
from app.models.schema import (
    GenerateRequest,
    UploadTextAndGenerateRequest,
    EBLAIFullAnalysisData
)
from app.services.llm_services import ebl_and_ai_analysis_handler,generate_analysis, upload_text_and_generate_handler
from app.core.database import get_db
from fastapi import Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession



router = APIRouter()

@router.get("/hello")
async def hello():
    return {"message": "Hello, world!"}

@router.get("/")
async def root():
    return {"message": "AnalyzerModelServer"}

@router.get("/health")
async def health():
    return {"status": "ok"}

@router.post("/generate")
async def generate(request: GenerateRequest):
    try:
        response = generate_analysis(request)
        return response
    except Exception as e:
        return {"error": str(e)}

@router.post("/upload_text_and_generate")
async def upload_text_and_generate(request: UploadTextAndGenerateRequest):
    try:
        response = upload_text_and_generate_handler(request)
        return response
    except Exception as e:
        return {"error": str(e)}

@router.post("/ebl_ai_results", summary="保存EBL+AI分析结果")
async def ebl_ai_analysis(
    data: EBLAIFullAnalysisData,
    db: AsyncSession = Depends(get_db)
    ):
    """
    接收并存储一份完整的EBL和AI分析结果。
    """
    try:
        record = await ebl_and_ai_analysis_handler(db, data)
        return record
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
