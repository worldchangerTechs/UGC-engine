FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY ugc_engine ugc_engine
COPY static static
ENV PORT=8080 DB_PATH=/data/ugc_engine.db OUTPUT_DIR=/data/videos PYTHONUNBUFFERED=1
RUN mkdir -p /data/videos && chown -R 1000:1000 /data
VOLUME ["/data"]
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.getenv('PORT','8080')+'/api/health',timeout=3)" || exit 1
CMD ["sh", "-c", "uvicorn ugc_engine.api:app --host 0.0.0.0 --port $PORT --workers 1"]
# For the scheduled agent jobs, override the command: python -m ugc_engine.cli create|learn|publish
