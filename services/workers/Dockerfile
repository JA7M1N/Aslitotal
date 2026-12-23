# syntax=docker/dockerfile:1.7
# Build context: repository root. Multi-stage: uv builds the venv, the runtime is slim and non-root.
FROM python:3.12-slim AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /src
COPY pyproject.toml uv.lock .python-version ./
COPY packages/core packages/core
COPY packages/fee-rules packages/fee-rules
COPY services/workers services/workers
COPY services/api services/api
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export SSL_CERT_FILE=/run/secrets/extra_ca PIP_CERT=/run/secrets/extra_ca UV_SYSTEM_CERTS=1; fi; \
    pip install --no-cache-dir "uv>=0.9,<1" && \
    uv sync --frozen --no-dev --package aslitotal-workers --no-editable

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
COPY services/workers /src/services/workers
USER app
WORKDIR /src/services/workers
CMD ["arq", "worker.main.WorkerSettings"]
