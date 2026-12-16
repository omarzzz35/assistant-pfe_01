FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-fra tesseract-ocr-ara && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
RUN useradd -m app && mkdir data && chown app data
USER app
ENV HOST=0.0.0.0 PORT=8000 CORPUS_DIR=/corpus PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["sh", "-c", "python -m app.ingest & exec python -m app.server"]
