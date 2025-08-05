import logging
from app.models.schema import EBLAIFullAnalysisData
from app.core.database import AsyncSession, get_db
from app.models.db_models import EBLAIAnalysis


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

async def create_ebl_ai_analysis_record(db: AsyncSession, analysis_data: EBLAIFullAnalysisData):
    try:
        origin_result_json = analysis_data.origin_result.model_dump()
        ai_result_json = analysis_data.AI_result.model_dump()
        
        db_record = EBLAIAnalysis(
            context_marker=analysis_data.context_marker,
            origin_result=origin_result_json,
            ai_result=ai_result_json
        )
        db.add(db_record)
        await db.commit()
        await db.refresh(db_record)
        
        logger.info(f"Saved EBL and AI analysis record with ID: {db_record.id}")
        
        return db_record
    except Exception as e:
        await db.rollback()
        logger.error(f"Error saving analysis data: {e}")
        raise