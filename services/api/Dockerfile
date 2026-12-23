# syntax=docker/dockerfile:1.7
# Build context: repository root (see infra/docker-compose.yml and infra/prod/).
# Stage 1 builds the virtualenv with uv; stage 2 is a slim, non-root runtime without uv or pip.
FROM python:3.12-slim AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /src
COPY pyproject.toml uv.lock .python-version ./
COPY packages/core packages/core
COPY packages/fee-rules packages/fee-rules
COPY services/api services/api
COPY services/workers/pyproject.toml services/workers/pyproject.toml
# Optional build secret "extra_ca": a CA bundle for TLS-intercepting proxies (see README).
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export SSL_CERT_FILE=/run/secrets/extra_ca PIP_CERT=/run/secrets/extra_ca UV_SYSTEM_CERTS=1; fi; \
    pip install --no-cache-dir "uv>=0.9,<1" && \
    uv sync --frozen --no-dev --package aslitotal-api --no-editable

FROM python:3.12-slim AS runtime
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 \
    FEE_RULES_DIR=/src/packages/fee-rules CONSENT_TEXTS_DIR=/src/docs/consent
ARG GIT_SHA=dev
ENV RELEASE=$GIT_SHA
RUN useradd --create-home --uid 10001 app
COPY --from=build /opt/venv /opt/venv
COPY packages/fee-rules /src/packages/fee-rules
COPY docs/consent /src/docs/consent
COPY services/api /src/services/api
USER app
WORKDIR /src/services/api
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/v1/health', timeout=4).status == 200 else 1)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
