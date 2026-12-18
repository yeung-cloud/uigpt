FROM node:22-bookworm-slim AS web
WORKDIR /build
COPY veylo-web/package.json veylo-web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY veylo-web/ ./
RUN npm run build

FROM python:3.12-slim-bookworm AS api
WORKDIR /build
COPY veylo-api/ ./
RUN pip install --no-cache-dir --prefix=/install .

# Miren builds one primary image. The two services run in separate sandboxes.
FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends \
    nginx ffmpeg bubblewrap util-linux ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd -g 10001 veylo && useradd -u 10001 -g veylo -m veylo
WORKDIR /opt/veylo
COPY --from=api /install/ /usr/local/
COPY --from=web /build/dist/ ./public/
COPY api.sh web.sh nginx.conf ./
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001:10001
HEALTHCHECK --interval=20s --timeout=5s --start-period=40s --retries=3 \
    CMD python -c "import os,http.client; c=http.client.HTTPConnection('127.0.0.1',8090 if os.getenv('VEYLO_TARGET') else 8080,timeout=3); c.request('GET','/api/v1/health',headers={'X-Forwarded-Proto':'https'}); exit(c.getresponse().status!=200)"
CMD ["/bin/sh", "/opt/veylo/web.sh"]
