from app.services import rag_service
from app.models.schema import GenerateRequest, UploadTextAndGenerateRequest, EBLAIFullAnalysisData
from datetime import datetime, timezone, timedelta
import logging
from typing import Dict, Optional, Any, List
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import (
    OLLAMA_BASE_URL,
    OLLAMA_CONNECT_TIMEOUT,
    OLLAMA_READ_TIMEOUT,
)
from app.models.schema import GenerateResponse
import requests
import json
import asyncio

from app.services import db_service
from app.services.llm_prompts.prompts import get_formatted_prompt


logger = logging.getLogger(__name__)
tz_utc_8 = timezone(timedelta(hours=8))

def make_ollama_request(endpoint: str, payload: Dict[str, Any],base_url: str = OLLAMA_BASE_URL) -> Dict[str, Any]:
    url = f"{base_url}/api/{endpoint}"
    try:
        # 使用 (connect, read) 双段超时，防止长时间挂起
        response = requests.post(
            url,
            json=payload,
            timeout=(OLLAMA_CONNECT_TIMEOUT, OLLAMA_READ_TIMEOUT),
        )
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


# ===========================================
# 新增的专用函数：使用模板化prompt
# ===========================================

async def call_ollama_async(
    model: str,
    prompt: str,
    temperature: float = 0.3,
    max_tokens: Optional[int] = None,
    connect_timeout: float = None,
    read_timeout: float = None,
) -> str:
    """异步调用Ollama的底层函数"""
    ct = connect_timeout or OLLAMA_CONNECT_TIMEOUT
    rt = read_timeout or OLLAMA_READ_TIMEOUT

    def _sync_call():
        payload = {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "options": {}
        }
        if temperature is not None:
            payload["options"]["temperature"] = temperature
        if max_tokens is not None:
            payload["options"]["num_predict"] = max_tokens
            
        # 临时覆写全局超时：直接调用 requests 以传递局部超时
        url = f"{OLLAMA_BASE_URL}/api/generate"
        try:
            response = requests.post(
                url,
                json=payload,
                timeout=(ct, rt),
            )
            response.raise_for_status()
            data = response.json()
        except requests.exceptions.Timeout as e:
            raise RuntimeError(f"LLM调用超时(connect={ct}, read={rt})") from e
        except requests.exceptions.RequestException as e:
            raise RuntimeError(f"LLM请求失败: {e}") from e
        return data.get("response", "")
    
    # 使用线程池执行同步调用，避免阻塞事件循环
    return await asyncio.to_thread(_sync_call)


async def infer_issues_from_json(
    json_log: Dict[str, Any], 
    rules: Dict[str, Any], 
    model: str
) -> Dict[str, Any]:
    """使用LLM对JSON日志进行深度推理分析"""
    
    # 确定模型类型以选择合适的prompt
    model_key = "ollama" if "ollama" in model.lower() else "default"
    
    # 准备规则摘要
    rules_summary = ""
    if isinstance(rules, dict) and "findings" in rules:
        findings = rules["findings"][:5]  # 限制规则数量
        rules_summary = "\n".join([f"- {f.get('reason', 'Unknown')}" for f in findings])
    elif isinstance(rules, dict) and "summary" in rules:
        rules_summary = rules["summary"]
    
    # 格式化JSON日志（限制大小）
    json_str = json.dumps(json_log, ensure_ascii=False, indent=2)
    if len(json_str) > 3000:  # 限制输入大小
        json_str = json_str[:3000] + "\n... (内容已截断)"
    
    prompt = get_formatted_prompt(
        "infer_issues", 
        model_key,
        rules_summary=rules_summary or "无",
        json_log=json_str
    )
    
    try:
        response = await call_ollama_async(model, prompt, temperature=0.3, max_tokens=1000)
        
        # 尝试解析JSON响应
        try:
            result = json.loads(response)
            # 验证响应格式
            if not isinstance(result.get("hypotheses"), list):
                result["hypotheses"] = []
            if not result.get("summary"):
                result["summary"] = "LLM分析完成"
            return result
        except json.JSONDecodeError:
            # JSON解析失败，提取文本内容
            return {
                "hypotheses": [{"hypothesis": response[:200], "confidence": 0.5, "why": "LLM原始输出"}],
                "summary": "LLM输出格式异常，但仍包含有用信息"
            }
            
    except Exception as e:
        logger.warning(f"LLM推理失败: {e}")
        return {
            "hypotheses": [],
            "summary": f"LLM推理失败: {str(e)}"
        }


async def judge_support_with_cases(
    parse_result: Dict[str, Any],
    hits: List[Dict[str, Any]], 
    model: Optional[str] = None
) -> Dict[str, Any]:
    """判断检索案例对当前分析的支持程度"""
    
    if not hits:
        return {"hits": [], "summary": "无相关案例"}
    
    model = model or "ollama:local-model"
    model_key = "ollama" if "ollama" in model.lower() else "default"
    
    # 准备案例信息
    hits_info_lines = []
    for i, hit in enumerate(hits[:5]):  # 限制处理数量
        doc = hit.get("doc", {})
        score = hit.get("score", 0)
        hits_info_lines.append(f"案例{i+1} (相似度:{score:.2f}): {json.dumps(doc, ensure_ascii=False)[:200]}")
    
    hits_info = "\n".join(hits_info_lines)
    
    prompt = get_formatted_prompt(
        "judge_support",
        model_key,
        parse_summary=parse_result.get("summary", ""),
        hits_info=hits_info
    )
    
    try:
        response = await call_ollama_async(model, prompt, temperature=0.2, max_tokens=800)
        
        try:
            result = json.loads(response)
            
            # 确保每个hit都有完整的字段
            judged_hits = []
            result_hits = result.get("hits", [])
            for i, hit in enumerate(hits):
                judge_info = result_hits[i] if i < len(result_hits) else {}
                judged_hit = {
                    **hit,
                    "support": judge_info.get("support", "neutral"),
                    "why": judge_info.get("why", ""),
                    "relevance": judge_info.get("relevance", 0.5)
                }
                judged_hits.append(judged_hit)
            
            return {
                "hits": judged_hits,
                "summary": result.get("summary", "案例支持度分析完成")
            }
            
        except json.JSONDecodeError:
            # 降级：解析文本响应
            return {
                "hits": [{**hit, "support": "neutral", "why": f"LLM输出解析失败"} for hit in hits],
                "summary": f"案例支持度判断完成，但输出格式异常"
            }
            
    except Exception as e:
        logger.warning(f"案例支持度判断失败: {e}")
        # 降级：返回原始hits并标记为neutral
        return {
            "hits": [{**hit, "support": "neutral", "why": f"判断失败: {e}"} for hit in hits],
            "summary": f"案例支持度判断失败: {e}"
        }


async def generate_report_from_context(
    payload: Dict[str, Any], 
    model: str
) -> tuple[str, Dict[str, Any]]:
    """基于结构化上下文生成分析报告"""
    
    model_key = "ollama" if "ollama" in model.lower() else "default"
    
    parse_data = payload.get("parse", {})
    anomaly_data = payload.get("anomaly", {})
    
    # 准备规则检查结果
    rules_findings = []
    for finding in parse_data.get("rules_findings", {}).get("findings", []):
        rules_findings.append(
            f"- **{finding.get('id', 'Unknown')}** ({finding.get('severity', 'medium')}): {finding.get('reason', '')}"
        )
    rules_findings_text = "\n".join(rules_findings) if rules_findings else "无规则违规"
    
    # 准备LLM推理结果
    llm_hypotheses = []
    for hyp in parse_data.get("llm_hypotheses", []):
        confidence = hyp.get("confidence", 0)
        llm_hypotheses.append(
            f"- **{hyp.get('hypothesis', '')}** (置信度: {confidence:.2f})\n  原因: {hyp.get('why', '')}"
        )
    llm_hypotheses_text = "\n".join(llm_hypotheses) if llm_hypotheses else "无AI推理发现"
    
    # 准备相似案例
    similar_cases = []
    for hit in anomaly_data.get("hits", []):
        if hit.get("support") == "support":
            similar_cases.append(f"- {hit.get('why', '支持案例')}")
    similar_cases_text = "\n".join(similar_cases) if similar_cases else "无支持案例"
    
    prompt = get_formatted_prompt(
        "generate_report",
        model_key,
        rules_findings=rules_findings_text,
        llm_hypotheses=llm_hypotheses_text,
        similar_cases=similar_cases_text
    )
    
    try:
        report_md = await call_ollama_async(model, prompt, temperature=0.4, max_tokens=2000)
        
        meta = {
            "model": model,
            "template_used": "generate_report",
            "context_size": len(str(payload)),
            "rules_count": len(parse_data.get("rules_findings", {}).get("findings", [])),
            "hypotheses_count": len(parse_data.get("llm_hypotheses", [])),
            "cases_count": len(anomaly_data.get("hits", []))
        }
        
        return report_md, meta
        
    except Exception as e:
        logger.warning(f"报告生成失败: {e}")
        # 降级生成简单报告
        fallback_report = f"""# 日志分析报告

## 问题摘要
{parse_data.get('summary', '无摘要')}

## 异常发现  
{anomaly_data.get('summary', '无异常')}

## 注意
报告生成时遇到问题：{e}

请检查日志详情并手动分析。
"""
        return fallback_report, {"error": str(e), "fallback": True}


    