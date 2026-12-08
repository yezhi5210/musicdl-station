FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Asia/Shanghai

# ffmpeg 用于部分 HLS/封装音频的转封装与探测
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY musicdl_gui ./musicdl_gui
COPY musicdl_web ./musicdl_web
COPY 音源清单.json ./

EXPOSE 8000

CMD ["uvicorn", "musicdl_web.server:app", "--host", "0.0.0.0", "--port", "8000"]
