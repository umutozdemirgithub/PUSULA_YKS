FROM python:3.12-slim@sha256:37fc60d303cb9294d3718b5b48998a0210bb1c73611c1399ef5eb7964c0536e5
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements*.txt ./
COPY locks ./locks
COPY qa/dependency_lock.py ./qa/dependency_lock.py
ARG PUSULA_ENABLE_PUSH=0
RUN if [ "$PUSULA_ENABLE_PUSH" = "1" ]; then python qa/dependency_lock.py install runtime-push; elif [ "$PUSULA_ENABLE_PUSH" = "0" ]; then python qa/dependency_lock.py install runtime; else exit 1; fi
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
