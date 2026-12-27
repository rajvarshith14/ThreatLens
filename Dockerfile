FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 THREATLENS_HOSTED=1 THREATLENS_LITE=1 THREATLENS_STORAGE=/tmp/threatlens OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
WORKDIR /opt/threatlens
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY requirements-free.txt .
RUN python -m pip install -r requirements-free.txt && python -m pip check
COPY engine/ engine/
COPY static/ static/
COPY templates/ templates/
COPY app.py yolov8n.onnx yolov8n-pose.onnx tinylens.onnx ./
RUN python -c "from engine.stream import DEFAULTS; from engine.surveillance_engine import AdvancedEventSurveillanceEngine; assert len(AdvancedEventSurveillanceEngine(DEFAULTS).models)>=2"
CMD ["sh","-c","exec gunicorn --bind 0.0.0.0:${PORT:-10000} --workers 1 --worker-class gthread --threads 6 --timeout 180 --graceful-timeout 30 app:app"]
