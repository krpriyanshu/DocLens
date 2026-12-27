# The public demo server: pre-ingested reports, no uploads, no Chroma. Fits in 512 MB.
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    OMP_NUM_THREADS=1 \
    MALLOC_ARENA_MAX=2 \
    DATA_DIR=/srv/demo \
    PUBLIC_MODE=1 \
    PUBLIC_UPLOADS=0 \
    STATIC_VECTORS=1 \
    EMBED_LOW_MEMORY=1 \
    ANSWER_MODELS=gemini:gemini-3.5-flash-lite,groq:openai/gpt-oss-120b,groq:qwen/qwen3.8-27b \
    DAILY_CALL_LIMITS=gemini:gemini-3.5-flash-lite=18,groq:openai/gpt-oss-120b=90,groq:qwen/qwen3.8-27b=90

WORKDIR /srv
COPY requirements-server.txt .
RUN pip install --no-cache-dir -r requirements-server.txt

COPY app app
COPY eval/results/results.json eval/results/results.json
COPY demo demo

# Download the embedding model now, so a cold start never has to.
RUN python -c "from app.retrieval.embed import get_embedder; get_embedder().embed_query('warm up')" \
    && python -m compileall -q app \
    && useradd --create-home doclens && chown -R doclens demo
USER doclens

ENV HF_HUB_OFFLINE=1 PORT=8000
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port $PORT --no-access-log"]
