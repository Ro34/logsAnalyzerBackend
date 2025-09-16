import asyncio
from typing import Dict, List, Any, AsyncIterator
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnablePassthrough
from langchain_core.output_parsers import StrOutputParser
from langchain_ollama import ChatOllama
from .registry import get_mode_config, get_vector_store

def _format_docs(docs):
    if not docs:
        return "（无检索到的相关上下文）"
    return "\n\n".join(doc.page_content for doc in docs)

def build_chain(mode: str):
    cfg = get_mode_config(mode)
    vs = get_vector_store(mode)
    retriever = vs.as_retriever(
        search_type="similarity_score_threshold",
        search_kwargs={"score_threshold": cfg.score_threshold, "k": cfg.k},
    )
    template = """
    # 角色
    你是一个专家级的AI诊断助手，能够利用知识库进行增强分析。

    # 任务
    基于我提供的【知识库检索到的相似案例】和你需要分析的【待分析的新日志】，请帮忙分析以下安卓手机的log可能存在什么问题

    请按照如下条目进行分析
    **关键问题总结**
    说明：该部分输出最多不超过十个结果，每一条结果包含如下几个部分：
    1. **应用包名**
    2. **问题描述**
    3. **特征数据**
    4. **严重程度**
    **其他问题总结**
    说明：该部分可以自由输出你发现的其他问题，或者一些潜在的风险
    
    # 知识库检索到的相似案例
    {context}

    # 待分析的新日志
    {question}

    # 输出要求
    分析完成后，以如下json格式进行输出。使用中文。
    {{
      "critical_issues": [
        {{
          "package_name": "string",
          "description": "string",
          "characteristic_data": "string",
          "severity": "string"
        }}
      ],
      "other_issues": ["string"]
    }}
    """
    prompt = ChatPromptTemplate.from_template(template)
    llm = ChatOllama(model="gemma3:27b")
    chain = (
        {"context": retriever | _format_docs, "question": RunnablePassthrough()}
        | prompt
        | llm
        | StrOutputParser()
    )
    return chain

async def invoke_rag_chain(question: str, mode: str = "cr") -> Dict[str, Any]:
    chain = build_chain(mode)
    cfg = get_mode_config(mode)
    vs = get_vector_store(mode)

    # 调试用的预检索（非必须）
    try:
        docs_scores = await asyncio.get_running_loop().run_in_executor(
            None, lambda: vs.similarity_search_with_score(question, cfg.k)
        )
        retrieved = [
            {"metadata": doc.metadata, "score": float(score), "preview": doc.page_content[:200]}
            for doc, score in docs_scores
        ]
    except Exception:
        retrieved = []

    answer = await chain.ainvoke(question)
    return {"answer": answer, "retrieved": retrieved}

async def stream_rag_chain(question: str, mode: str = "cr") -> AsyncIterator[str]:
    chain = build_chain(mode)
    async for chunk in chain.astream(question):
        yield chunk