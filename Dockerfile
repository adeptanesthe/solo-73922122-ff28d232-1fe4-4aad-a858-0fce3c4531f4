FROM python:3.12-slim

WORKDIR /app

# 先装依赖，利用 Docker 层缓存
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 复制应用代码（求解器、样例、模板、静态资源、测试）
COPY . .

ENV PORT=8000 \
    PYTHONUNBUFFERED=1

EXPOSE 8000

# 容器内健康检查（slim 镜像不带 curl，用标准库）
HEALTHCHECK --interval=10s --timeout=5s --start-period=3s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3)" || exit 1

CMD ["python", "server.py"]
