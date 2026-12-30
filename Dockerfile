# ZQAutoNXG for a server
# Copyright © 2025 Zubin Qayam — ZQAutoNXG Powered by ZQ AI LOGIC
# Licensed under the Apache License, Version 2.0

FROM python:3.12-slim-bookworm

LABEL org.opencontainers.image.title="ZQAutoNXG" \
      org.opencontainers.image.description="Everyday automations that anyone can set up" \
      org.opencontainers.image.vendor="ZQ AI LOGIC™" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.source="https://github.com/zubinqayam/ZQAutoNXG-V1"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8000 \
    ZQ_NO_BROWSER=1 \
    ZQ_DATA_DIR=/data

WORKDIR /app
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY zqautonxg/ ./zqautonxg/

RUN groupadd -r -g 1001 zquser \
    && useradd -r -g zquser -u 1001 -m -s /usr/sbin/nologin zquser \
    && mkdir /data && chown zquser:zquser /data
USER zquser
VOLUME /data
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f\"http://127.0.0.1:{os.environ['PORT']}/readyz\", timeout=4)"]

# It does not start without ZQ_ACCESS_CODE, so a server is never open to everyone.
CMD ["python", "-m", "zqautonxg"]
