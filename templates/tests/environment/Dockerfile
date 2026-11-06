FROM python:3.12-slim

WORKDIR /app
COPY app/ /app/

RUN python3 -m pytest --version >/dev/null 2>&1 || pip install --no-cache-dir pytest==8.4.1
