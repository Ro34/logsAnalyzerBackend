import streamlit as st
import requests
import time
import json
from typing import Dict, Any

# 简单的 Streamlit 前端原型，用于快速验证：
# - 文本粘贴或上传
# - 提交到后端 /workflow/generate（若不可用则走本地 stub）
# - 展示分步日志（解析->检索->生成）
# - 显示最终报告（Markdown）并提供下载

BACKEND_WORKFLOW_URL = "http://10.110.7.81:34210/api/v1/workflow/generate"
BACKEND_MODELS_URL = "http://10.110.7.81:34210/api/v1/models"

st.set_page_config(page_title="AI Logs Analyzer", layout="wide")

st.title("AI Logs Analyzer(Streamlit)")

with st.sidebar:
    st.header("设置")
    # 先让用户选择是否使用后端
    use_backend = st.checkbox("调用后端 /workflow/generate", value=True)
    # 是否展示后端原始响应
    show_raw = st.checkbox("显示原始响应", value=False)

    # 尝试从后端拉取模型列表（若选择调用后端）
    DEFAULT_MODELS = ["gemma3:27b"]

    # 使用 Streamlit 的缓存装饰器（st.cache_data 优先，回退到 st.cache）
    try:
        cache_decorator = st.cache_data
    except Exception:
        cache_decorator = st.cache

    @cache_decorator(ttl=300)
    def fetch_models_from_backend(url: str):
        try:
            r = requests.get(url, timeout=5)
            r.raise_for_status()
            data = r.json()
            models = data.get("models", []) if isinstance(data, dict) else (data or [])
            # 规范化为字符串列表
            names = []
            for m in models:
                if isinstance(m, str):
                    names.append(m)
                elif isinstance(m, dict):
                    name = m.get("name") or m.get("id") or m.get("model")
                    if name:
                        names.append(name)
            return names
        except Exception as e:
            # 失败返回空列表，调用处会回退到默认
            return []

    # 只调用一次 selectbox：先构建 options 列表
    options = DEFAULT_MODELS
    if use_backend:
        with st.spinner("拉取模型列表..."):
            models = fetch_models_from_backend(BACKEND_MODELS_URL)
        if models:
            options = models
        else:
            st.warning("未能从后端获取模型列表，已使用默认模型。")

    model = st.selectbox("模型", options=options, index=options.index("gemma3:27b"))

st.markdown("输入日志（粘贴或上传 txt）并点击 `分析`：")

input_col, btn_col = st.columns([6, 1])
with input_col:
    text_area = st.text_area("日志内容", height=360, key="log_input")
    uploaded = st.file_uploader("或上传文件（txt）", type=["txt", "log", "json"])
    if uploaded is not None:
        try:
            content = uploaded.read().decode(errors="ignore")
            text_area = content
            st.session_state['log_input'] = content
        except Exception:
            st.error("无法读取上传文件，请确保为文本文件。")
with btn_col:
    analyze_btn = st.button("分析", use_container_width=True)


def local_stub_workflow(content: str, model: str) -> Dict[str, Any]:
    """本地 stub：模拟解析、检索与生成的步骤输出。"""
    steps = []
    # parse
    steps.append({"step": "parse", "status": "done", "detail": "分段: 3 段, 提取 kernel_wakelock, cpu_proc"})
    time.sleep(0.4)
    # anomaly
    steps.append({"step": "anomaly", "status": "done", "detail": "发现 2 条可疑 wakelock, 1 个高 CPU 进程"})
    time.sleep(0.4)
    # rag
    steps.append({"step": "rag", "status": "done", "detail": "命中 2 个相似历史案例 (score: 0.82, 0.77)"})
    time.sleep(0.4)
    # generate
    report_md = """# 分析报告\n\n- 结论：疑似 wakelock 导致电量异常\n- 根因：进程 com.example.foo 在 screen_on 时频繁唤醒\n- 建议：检查该进程的 wakelock 使用并优化"""
    result = {"steps": steps, "report_md": report_md, "context_marker": "local-stub-1"}
    return result


if analyze_btn:
    content = st.session_state.get('log_input', '')
    if not content or content.strip() == "":
        st.warning("请先输入或上传日志内容。")
    else:
        placeholder = st.empty()
        with placeholder.container():
            st.info("开始分析...")
        try:
            if use_backend:
                payload = {"content": content, "model": model}
                try:
                    resp = requests.post(BACKEND_WORKFLOW_URL, json=payload, timeout=120)
                    resp_status = resp.status_code
                    st.info(resp_status)
                except requests.exceptions.RequestException as e:
                    st.error(f"调用后端失败: {e}. 将使用本地 stub。")
                    resp = None

                if resp is None or resp.status_code != 200:
                    result = local_stub_workflow(content, model)
                else:
                    data = resp.json()
                    if show_raw:
                        st.json(data)
                    result = data
            else:
                # 直接在本地运行 stub
                result = local_stub_workflow(content, model)

            # 显示步骤
            st.subheader("处理步骤")
            for s in result.get("steps", []):
                st.write(f"- {s['step']}: {s.get('detail', '')}")

            # 显示报告
            st.subheader("生成报告")
            report_md = result.get("report_md", "")
            st.markdown(report_md)

            # 下载按钮
            st.download_button("下载报告 (Markdown)", report_md, file_name=f"report_{result.get('context_marker','x')}.md")

        except Exception as e:
            st.error(f"分析过程中发生错误: {e}")
