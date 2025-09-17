from app.services import rag_service
from app.models.schema import GenerateRequest, UploadTextAndGenerateRequest, EBLAIFullAnalysisData
from datetime import datetime, timezone, timedelta
import logging
from typing import Dict, Optional, Any
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import OLLAMA_BASE_URL
from app.models.schema import GenerateResponse
import requests
import json

from app.services import db_service


logger = logging.getLogger(__name__)
tz_utc_8 = timezone(timedelta(hours=8))

def make_ollama_request(endpoint: str, payload: Dict[str, Any],base_url: str = OLLAMA_BASE_URL) -> Dict[str, Any]:
    url = f"{base_url}/api/{endpoint}"
    try:
        response = requests.post(url, json=payload,timeout=600)
        response.raise_for_status()
        return {
            "model": response.json().get("model", ""),
            "response": response.json().get("response", ""),
            "created_at": response.json().get("created_at", ""),
            "done": response.json().get("done", ""),
            "total_duration": response.json().get("total_duration", ""),
            "load_duration": response.json().get("load_duration", ""),
            "prompt_eval_count": response.json().get("prompt_eval_count", ""),
            "prompt_eval_duration": response.json().get("prompt_eval_duration", ""),
            "eval_count": response.json().get("eval_count", ""),
            "eval_duration": response.json().get("eval_duration", "")
        }
    except requests.exceptions.ConnectionError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="无法连接到Ollama服务，请确保Ollama正在运行"
        )
    except requests.exceptions.Timeout:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="请求超时，模型推理时间过长"
        )
    except requests.exceptions.HTTPError as e:
        if e.response.status_code == 404:
            print(response.text)
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="指定的模型未找到，请检查模型名称"
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Ollama服务错误: {e.response.text}"
            )


def list_ollama_models(base_url: str = OLLAMA_BASE_URL):
    """从 Ollama 服务列出可用模型名称列表。"""
    url = f"{base_url}/api/tags"
    try:
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        # 支持两种可能的返回结构：{"models":[{...}]} 或 列表
        if isinstance(data, dict):
            models = data.get("models") or data.get("data") or []
        else:
            models = data

        names = []
        for m in models:
            if isinstance(m, dict):
                # 常见字段 name 或 id
                name = m.get("name") or m.get("id") or m.get("model")
                if name:
                    names.append(name)
            elif isinstance(m, str):
                names.append(m)

        return names
    except requests.exceptions.RequestException as e:
        logger.warning(f"无法获取 Ollama 模型列表: {e}")
        return []

def build_ollama_payload(request: GenerateRequest) -> Dict[str, Any]:
    return {
        "model": request.model,
        "prompt": request.prompt,
        "stream": request.stream,
        "options": {}
    }

def generate_response_with_rag(request: GenerateRequest, knowledge_sources: list[str]) -> GenerateResponse:
    context = rag_service.search_knowledge_base(
        query=request.prompt,
        top_k=5,
        sources=knowledge_sources,
        min_score=0.0
    )
    logger.info(f"RAG context: {context}")
    rag_prompt = rag_service.build_rag_prompt(request.prompt, context)
    payload = build_ollama_payload(GenerateRequest(
        model=request.model,
        prompt=rag_prompt,
        stream=request.stream,
        temperature=request.temperature,
        max_tokens=request.max_tokens
    ))
    response = make_ollama_request("generate", payload)
    return response

def _ns_to_ms_int(value):
    """
    将纳秒(ns)转换为毫秒(ms)的整数。无法转换时返回 None。
    """
    try:
        if value in (None, ""):
            return None
        return int(value) // 1_000_000
    except Exception:
        return None

def generate_analysis(request: GenerateRequest) -> GenerateResponse:
    beijing_time = datetime.now(tz_utc_8).strftime('%Y-%m-%d %H:%M:%S')
    logger.info(f"{beijing_time} - Generate analysis for {request.model}")
    logger.info(f"Request details: {request}")
    
    payload = build_ollama_payload(request)
    
    if request.temperature is not None:
        payload["options"]["temperature"] = request.temperature
    if request.max_tokens is not None:
        payload["options"]["num_predict"] = request.max_tokens
        
    response = make_ollama_request("generate", payload)
    # 将 ns -> ms（整数）
    total_duration_ms = _ns_to_ms_int(response.get("total_duration"))
    load_duration_ms = _ns_to_ms_int(response.get("load_duration"))
    prompt_eval_duration_ms = _ns_to_ms_int(response.get("prompt_eval_duration"))
    eval_duration_ms = _ns_to_ms_int(response.get("eval_duration"))
    
    return GenerateResponse(
        model=response.get("model", request.model),
        response=response.get("response", ""),
        created_at=response.get("created_at", datetime.now(tz_utc_8).isoformat()),
        done=response.get("done", True),
        total_duration=total_duration_ms,
        load_duration=load_duration_ms,
        prompt_eval_count=response.get("prompt_eval_count"),
        prompt_eval_duration=prompt_eval_duration_ms,
        eval_count=response.get("eval_count"),
        eval_duration=eval_duration_ms
    )
    

async def upload_text_and_generate_handler(request: UploadTextAndGenerateRequest,db: AsyncSession) -> Dict[str, Any]:
    detected_filetype = request.filetype.lower()
    if detected_filetype not in {"txt", "log", "json"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="不支持的文件类型，仅支持 txt, log, json"
        )
    preview = request.content[:100]  # 截取前100个字符作为预览
    generate_request = GenerateRequest(
        model=request.model,
        prompt=request.content,
    )
    result = generate_analysis(generate_request)
    
        # 将本次对话写入数据库
    try:
        saved = await db_service.create_generate_log(
            db=db,
            request_model=request.model,
            prompt=request.content,
            result=result,
        )
        logger.info(f"保存对话日志成功，ID: {saved.id}")
    except Exception as e:
        logger.exception(f"保存对话日志失败: {e}")


    return {
        "filetype": detected_filetype,
        "preview": preview,
        "result": result
    }
    
async def ebl_and_ai_analysis_handler(db: AsyncSession,request: EBLAIFullAnalysisData) -> Dict[str, Any]:
    """
    处理EBL和AI分析请求
    """
    beijing_time = datetime.now(tz_utc_8)
    logger.info(f"{beijing_time} - EBL and AI analysis for {request.context_marker}")
    
    try:
        # 将分析数据存储到数据库

        db_record = await db_service.create_ebl_ai_analysis_record(db, request)
        
        logger.info(f"EBL and AI analysis record created with ID: {db_record.id}")
        
        return {
            "id": db_record.id,
            "context_marker": db_record.context_marker,
            "created_at": db_record.created_at.isoformat(),
            "status": "success"
        }
    except Exception as e:
        logger.error(f"Error processing EBL and AI analysis: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="处理EBL和AI分析时发生错误"
        )
    
