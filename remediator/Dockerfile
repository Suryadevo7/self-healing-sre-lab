# syntax=docker/dockerfile:1
# Build context: repository root (needs remediator/ only).
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY remediator/requirements.txt .
# Optional CA for TLS-intercepting proxies, passed as a build secret (never stored in a layer).
RUN --mount=type=secret,id=pip_ca \
    if [ -s /run/secrets/pip_ca ]; then export PIP_CERT=/run/secrets/pip_ca; fi; \
    pip install --no-cache-dir -r requirements.txt
COPY remediator/remediator ./remediator
COPY remediator/runbooks ./runbooks
RUN useradd -u 10001 -m app
USER 10001
EXPOSE 8080
ENTRYPOINT ["python", "-m", "remediator"]
