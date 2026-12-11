FROM python:3.12-slim@sha256:37fc60d303cb9294d3718b5b48998a0210bb1c73611c1399ef5eb7964c0536e5
# RC10 Trivy remediation candidate: exact Debian security revisions; fail closed.
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        fonts-dejavu-core \
        libc-bin=2.41-12+deb13u6 \
        libc6=2.41-12+deb13u6 \
        libssl3t64=3.5.10-1~deb13u1 \
        openssl=3.5.10-1~deb13u1 \
        openssl-provider-legacy=3.5.10-1~deb13u1 \
        libzstd1=1.5.7+dfsg-1+deb13u1 \
        login.defs=1:4.17.4-2+deb13u1 \
        passwd=1:4.17.4-2+deb13u1 \
    && for spec in \
        libc-bin=2.41-12+deb13u6 \
        libc6=2.41-12+deb13u6 \
        libssl3t64=3.5.10-1~deb13u1 \
        openssl=3.5.10-1~deb13u1 \
        openssl-provider-legacy=3.5.10-1~deb13u1 \
        libzstd1=1.5.7+dfsg-1+deb13u1 \
        login.defs=1:4.17.4-2+deb13u1 \
        passwd=1:4.17.4-2+deb13u1; do \
        test "$(dpkg-query -W -f='${Version}' "${spec%%=*}")" = "${spec#*=}" || exit 1; \
    done \
    && rm -rf /var/lib/apt/lists/*
# Pin the installer independently of application dependency locks (official PyPI wheel).
RUN printf '%s\n' 'pip==26.3.1 --hash=sha256:5a08f47025d7d2502ca1434017098ba9ad26ab253cbfde8065aa4accc0d22afb' > /tmp/pusula-pip-security.txt \
    && python -m pip --isolated --disable-pip-version-check install --no-cache-dir --require-hashes --only-binary=:all: --no-deps --index-url https://pypi.org/simple -r /tmp/pusula-pip-security.txt \
    && python -c "import importlib.metadata as m; assert m.version('pip') == '26.3.1'" \
    && rm -f /tmp/pusula-pip-security.txt
WORKDIR /app
COPY requirements*.txt ./
COPY locks ./locks
COPY qa/dependency_lock.py ./qa/dependency_lock.py
COPY qa/runtime_inventory.py ./qa/runtime_inventory.py
ARG PUSULA_ENABLE_PUSH=0
# Installer is a build-time tool only. Keep the complete locked install gate before removal.
RUN set -e; if [ "$PUSULA_ENABLE_PUSH" = "1" ]; then profile=runtime-push; elif [ "$PUSULA_ENABLE_PUSH" = "0" ]; then profile=runtime; else exit 1; fi \
    && python qa/dependency_lock.py install "$profile" \
    && python -m pip --isolated --disable-pip-version-check uninstall --yes pip \
    && python qa/runtime_inventory.py "$profile"
COPY server ./server
COPY static ./static
COPY manage.py ./manage.py
COPY ops_cycle.py ./ops_cycle.py
COPY ops_monitor.py ./ops_monitor.py
RUN mkdir -p /app/data /app/data-backups && useradd --system --uid 10001 pusula && chown -R pusula:pusula /app/data /app/data-backups
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER pusula
EXPOSE 8000
CMD ["uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--limit-concurrency", "64", "--timeout-keep-alive", "5"]
