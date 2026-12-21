FROM python:3.12-slim-trixie
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements-oidc.txt .
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --no-cache-dir -r requirements-oidc.txt \
    && groupadd --gid 10001 enmesh \
    && useradd --uid 10001 --gid enmesh --home-dir /data --no-create-home enmesh \
    && mkdir -p /data \
    && chown enmesh:enmesh /data
COPY workbench ./workbench
COPY LICENSE THIRD_PARTY_NOTICES.md ./
COPY --chmod=755 container-start.sh /usr/local/bin/enmesh-studio-start
USER 10001:10001
VOLUME ["/data"]
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/health', timeout=3).close()"
CMD ["/usr/local/bin/enmesh-studio-start"]
