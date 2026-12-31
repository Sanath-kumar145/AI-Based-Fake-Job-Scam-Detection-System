FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FLASK_ENV=production \
    FLASK_HOST=0.0.0.0 \
    FLASK_PORT=5000

WORKDIR /app

# Create non-root runtime user
RUN addgroup --system appgroup && adduser --system --ingroup appgroup appuser

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy only runtime backend code and the active V1 serving artifact
COPY app ./app
COPY ml/__init__.py ./ml/__init__.py
COPY ml/training/__init__.py ./ml/training/__init__.py
COPY ml/training/preprocess.py ./ml/training/preprocess.py
COPY ml/artifacts/serving_aligned_pipeline.joblib ./ml/artifacts/serving_aligned_pipeline.joblib
COPY ml/artifacts/metadata.json ./ml/artifacts/metadata.json
COPY wsgi.py gunicorn.conf.py ./

RUN chown -R appuser:appgroup /app
USER appuser

EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/api/health', timeout=3)" || exit 1

CMD ["gunicorn", "-c", "gunicorn.conf.py", "wsgi:app"]
