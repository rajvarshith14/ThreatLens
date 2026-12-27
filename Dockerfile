FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 THREATLENS_HOSTED=1 THREATLENS_STORAGE=/var/data/threatlens OMP_NUM_THREADS=2
WORKDIR /opt/threatlens
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN python -m pip install --index-url https://download.pytorch.org/whl/cpu torch torchvision && python -m pip install -r requirements.txt "gunicorn>=23,<30" && python -m pip check
COPY engine/ engine/
COPY static/ static/
COPY templates/ templates/
COPY app.py yolov8n.pt yolov8n-pose.pt ./
RUN python -c "from engine.stream import DEFAULTS; from engine.surveillance_engine import AdvancedEventSurveillanceEngine; assert len(AdvancedEventSurveillanceEngine(DEFAULTS).models)>=2"
CMD ["sh","-c","exec gunicorn --bind 0.0.0.0:${PORT:-10000} --workers 1 --worker-class gthread --threads 8 --timeout 180 --graceful-timeout 30 app:app"]
