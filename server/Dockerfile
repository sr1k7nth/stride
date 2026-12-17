# syntax=docker/dockerfile:1
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    STRIDE_DB=/data/stride.db \
    STRIDE_HOST=0.0.0.0 \
    STRIDE_PORT=8080

# tzdata provides the IANA zone database for STRIDE_TZ.
# The server has no Python dependencies; the image is just the stdlib.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --home-dir /data --shell /usr/sbin/nologin stride \
    && mkdir -p /data \
    && chown stride:stride /data

WORKDIR /app
COPY stride_server ./stride_server

USER stride
VOLUME ["/data"]
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/healthz' % os.environ.get('STRIDE_PORT', '8080'), timeout=3)"]

CMD ["python", "-m", "stride_server"]
