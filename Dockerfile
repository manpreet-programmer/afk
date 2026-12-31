FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

# Playwright's node driver needs libatomic1 before it can start.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libatomic1 \
 && rm -rf /var/lib/apt/lists/*

# Chromium and the libraries it needs, installed once at build time.
RUN pip install playwright && playwright install --with-deps chromium

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .

ENV PORT=8000
EXPOSE 8000
CMD ["python", "app.py"]
