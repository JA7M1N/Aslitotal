# syntax=docker/dockerfile:1.7
# Build context: repository root (see infra/docker-compose.yml).
FROM python:3.12-slim AS base
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv PATH=/opt/venv/bin:$PATH \
    FEE_RULES_DIR=/src/packages/fee-rules CONSENT_TEXTS_DIR=/src/docs/consent
WORKDIR /src
COPY pyproject.toml uv.lock .python-version ./
COPY packages/core packages/core
COPY packages/fee-rules packages/fee-rules
COPY docs/consent docs/consent
COPY services/api services/api
COPY services/workers/pyproject.toml services/workers/pyproject.toml
# Optional build secret "extra_ca": a CA bundle for TLS-intercepting proxies (see README).
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export SSL_CERT_FILE=/run/secrets/extra_ca PIP_CERT=/run/secrets/extra_ca UV_SYSTEM_CERTS=1; fi; \
    pip install --no-cache-dir "uv>=0.9,<1" && \
    uv sync --frozen --no-dev --package aslitotal-api --no-editable
RUN useradd --create-home --uid 10001 app
USER app
WORKDIR /src/services/api
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
