# AI Wildlife Monitoring & Drone BMS Backend (Render / Docker)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    MPLCONFIGDIR=/tmp/matplotlib \
    YOLO_CONFIG_DIR=/tmp/Ultralytics \
    PIP_NO_CACHE_DIR=1

# OpenCV, PostgreSQL, and curl runtime libraries
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender1 \
    libpq5 \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python 3.12 production dependencies (CPU-only PyTorch wheels keep Render images compact)
COPY requirements-local.txt ./requirements-local.txt
COPY requirements.txt ./requirements.txt
RUN pip install --upgrade pip && \
    pip install numpy==1.26.4 && \
    pip install --index-url https://download.pytorch.org/whl/cpu torch==2.4.0 torchvision==0.19.0 && \
    pip install -r requirements-local.txt

COPY . .

RUN mkdir -p outputs/annotated outputs/detections outputs/reports outputs/snapshots outputs/uploads logs

EXPOSE 10000

HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
  CMD curl -fsS "http://localhost:${PORT:-10000}/health" || exit 1

CMD ["sh", "-c", "alembic upgrade head || python -c 'from database.database import init_db; init_db()'; exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-10000}"]
