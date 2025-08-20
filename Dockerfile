FROM dockerhub.mot.com/python:3.11-slim


ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    POETRY_VIRTUALENVS_CREATE=false

WORKDIR /app

# 安装构建依赖（如果需要编译扩展，可增加）
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    gcc \
    curl \
    && rm -rf /var/lib/apt/lists/*
# 安装 uv
RUN pip install uv
# RUN find / -name uv
# ENV PATH="/root/.cargo/bin:${PATH}"

# 安装依赖
# COPY requirements.txt /app/requirements.txt
COPY pyproject.toml /app/


# 使用 uv 安装依赖，并挂载缓存
# 这是关键步骤：--mount 会在构建期间挂载一个缓存目录
# target=/root/.cache/uv 是 uv 默认的缓存位置
# 用 shell 方式保证 uv 能被找到
RUN uv pip install --system -r /app/pyproject.toml
# 默认工作目录已经是 /app（main.py 在此）
EXPOSE 11034

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "11034", "--reload", "--reload-dir", "/app"] 