# Use the signed Wolfi repository to build a clean root without apk or pip.
FROM cgr.dev/chainguard/wolfi-base@sha256:0832f44406b8c9adac5783a829e2cae1daa7a7f32f56e61135f13151995385fc AS packages
RUN mkdir -p /wolfi/usr/lib /wolfi/etc/apk \
    && ln -s usr/lib /wolfi/lib \
    && cp -R /etc/apk/keys /wolfi/etc/apk/ \
    && echo https://apk.cgr.dev/chainguard >/wolfi/etc/apk/repositories \
    && apk --root /wolfi --initdb --no-cache add \
        wolfi-baselayout busybox ca-certificates-bundle python-3.12 \
    && echo 'enmesh:x:10001:10001:Enmesh Studio:/data:/sbin/nologin' >>/wolfi/etc/passwd \
    && echo 'enmesh:x:10001:' >>/wolfi/etc/group \
    && mkdir /wolfi/data && chown 10001:10001 /wolfi/data

RUN apk --no-cache add python-3.12 py3.12-pip
COPY requirements-oidc.txt .
RUN python3.12 -m pip install --no-cache-dir --no-compile --only-binary=:all: \
    --target /wolfi/usr/lib/python3.12/site-packages -r requirements-oidc.txt

FROM scratch
COPY --from=packages /wolfi/ /
ENV HOME=/data PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY workbench ./workbench
COPY LICENSE THIRD_PARTY_NOTICES.md ./
COPY --chmod=755 container-start.sh /usr/local/bin/enmesh-studio-start
USER 10001:10001
VOLUME ["/data"]
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/health', timeout=3).close()"
CMD ["/usr/local/bin/enmesh-studio-start"]
