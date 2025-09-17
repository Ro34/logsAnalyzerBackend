# Streamlit 原型说明

简单说明如何运行 Streamlit 原型页面（用于交互式验证日志分析流程）。

依赖

- Python 3.8+
- streamlit
- requests

安装（推荐使用虚拟环境）

```bash
pip install streamlit requests
```

运行

```bash
cd Backend/streamlit
streamlit run streamlit_app.py
```

说明

- 页面允许粘贴日志或上传文本文件（txt/log/json），选择模型并点击 `分析`。
- 默认为调用后端 `POST http://localhost:8000/workflow/generate`。如后端不可用，会回退到本地 `stub` 模拟。
- 分步显示解析/检索/生成信息，并渲染最终 Markdown 报告，可直接下载。

示例输入

- 一段带有 wakelock / cpu proc / power statistics 的日志片段。

