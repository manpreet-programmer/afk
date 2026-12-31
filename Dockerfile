FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

# Chromium and the libraries it needs, installed once at build time.
RUN pip install playwright && playwright install --with-deps chromium

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .

ENV PORT=8000
EXPOSE 8000
CMD ["python", "app.py"]
