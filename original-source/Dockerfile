FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY ugc_engine ugc_engine
COPY static static
ENV PORT=8080
CMD ["sh", "-c", "uvicorn ugc_engine.api:app --host 0.0.0.0 --port $PORT"]
# For the scheduled agent jobs, override the command: python -m ugc_engine.cli create|learn|publish
