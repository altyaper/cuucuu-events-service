FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*

WORKDIR /app

RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Bundle the same classifier used by the service; the legacy relative path
# also resolves here because the image uses /app as its working directory.
RUN HF_HUB_DISABLE_XET=1 python -c "from huggingface_hub import snapshot_download; snapshot_download(repo_id='AltYaper/beto-events', revision='4372ddce570072a3fccfe02e0e615588e68b0e74', local_dir='/app/models/beto-events', allow_patterns=['config.json', 'model.safetensors', 'tokenizer.json', 'tokenizer_config.json'])" \
    && rm -rf /app/models/beto-events/.cache
ENV EVENT_MODEL_PATH=/app/models/beto-events

COPY app/ app/

EXPOSE 8001

CMD ["uvicorn", "app.api:app", "--host", "0.0.0.0", "--port", "8001"]
