"""
LLM Prompt Templates
模板化的prompt定义，支持不同模型和场景的差异化提示词。
"""

from typing import Dict, Any, Optional

# Prompt模板定义
PROMPTS: Dict[str, Dict[str, str]] = {
    "infer_issues": {
        "default": """分析以下JSON日志，找出潜在问题和异常模式：

已知规则检查结果：
{rules_summary}

JSON日志内容：
{json_log}

请输出JSON格式：
{{
  "hypotheses": [
    {{
      "hypothesis": "具体问题描述",
      "confidence": 0.8,
      "why": "推理依据",
      "evidence": ["相关证据1", "相关证据2"]
    }}
  ],
  "summary": "整体问题摘要"
}}""",
        
        "ollama": """你是一个日志分析专家。分析以下JSON格式的系统日志，找出可能的问题。

规则检查已发现：
{rules_summary}

待分析日志：
{json_log}

请重点关注：
1. 跨字段的关联异常
2. 时序模式异常  
3. 资源使用异常
4. 规则未覆盖的潜在问题

输出格式为JSON：
{{
  "hypotheses": [
    {{
      "hypothesis": "问题描述",
      "confidence": 0.0-1.0,
      "why": "分析依据"
    }}
  ],
  "summary": "综合问题摘要"
}}"""
    },
    
    "judge_support": {
        "default": """判断以下检索到的案例是否支持当前的分析结论：

当前分析摘要：
{parse_summary}

检索到的相关案例：
{hits_info}

请为每个案例判断支持程度并输出JSON：
{{
  "hits": [
    {{
      "support": "support|refute|neutral",
      "why": "判断依据",
      "relevance": 0.0-1.0
    }}
  ],
  "summary": "综合支持度分析"
}}""",
        
        "ollama": """你是一个技术专家，需要判断历史案例对当前问题的支持程度。

当前问题：
{parse_summary}

相关历史案例：
{hits_info}

对每个案例，判断是否支持当前分析：
- support: 案例支持当前结论
- refute: 案例与当前结论矛盾
- neutral: 案例与当前问题无直接关联

JSON格式输出：
{{
  "hits": [
    {{
      "support": "support/refute/neutral",
      "why": "判断理由",
      "relevance": 0.9
    }}
  ],
  "summary": "整体支持度评估"
}}"""
    },
    
    "generate_report": {
        "default": """基于以下分析结果生成详细的日志分析报告：

## 规则检查结果
{rules_findings}

## LLM推理结果
{llm_hypotheses}

## 相似案例参考
{similar_cases}

请生成一份专业的Markdown格式分析报告，包含：
1. 问题摘要
2. 详细分析
3. 根本原因
4. 解决建议
5. 参考案例

要求：
- 结构清晰，逻辑严谨
- 突出重要问题和风险
- 提供可操作的建议
- 引用具体证据和案例""",
        
        "ollama": """你是系统运维专家，基于日志分析结果生成专业报告。

规则检查发现：
{rules_findings}

AI分析发现：
{llm_hypotheses}

历史案例参考：
{similar_cases}

请生成Markdown格式的专业分析报告：

# 日志分析报告

## 🔍 问题摘要
[简要描述主要发现]

## 📊 详细分析
[基于规则和AI分析的详细说明]

## 🔧 解决建议
[具体的操作建议]

## 📚 参考案例
[相关历史案例]

要求：
- 突出关键问题和风险级别
- 提供具体可执行的解决方案
- 引用证据支撑结论"""
    }
}


def get_prompt(prompt_type: str, model_key: str = "default") -> str:
    """获取指定类型和模型的prompt模板
    
    Args:
        prompt_type: prompt类型 (infer_issues, judge_support, generate_report)
        model_key: 模型标识 (default, ollama, chatgpt等)
    
    Returns:
        prompt模板字符串
    """
    prompt_group = PROMPTS.get(prompt_type, {})
    return prompt_group.get(model_key, prompt_group.get("default", ""))


def format_prompt(template: str, **kwargs) -> str:
    """格式化prompt模板，填入变量值
    
    Args:
        template: prompt模板
        **kwargs: 模板变量
    
    Returns:
        格式化后的prompt
    """
    try:
        return template.format(**kwargs)
    except KeyError as e:
        # 缺少必要变量时的降级处理
        return f"模板格式化失败，缺少变量: {e}\n\n原始模板:\n{template}"


def get_formatted_prompt(prompt_type: str, model_key: str = "default", **kwargs) -> str:
    """获取并格式化prompt的便捷函数
    
    Args:
        prompt_type: prompt类型
        model_key: 模型标识  
        **kwargs: 模板变量
    
    Returns:
        格式化后的prompt
    """
    template = get_prompt(prompt_type, model_key)
    return format_prompt(template, **kwargs)