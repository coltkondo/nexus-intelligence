FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv
FROM python:3.14.9-slim-trixie@sha256:35caba83af2fe6da9a5d922f9b0156f21d1246a48278c58a08bd253303ba42e8 AS python

FROM python AS dependencies
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-cache

FROM python AS runtime
ARG NEXUS_GIT_COMMIT=unknown
ARG NEXUS_BUILD_DATE=unknown
LABEL org.opencontainers.image.revision="$NEXUS_GIT_COMMIT" \
      org.opencontainers.image.created="$NEXUS_BUILD_DATE" \
      org.opencontainers.image.title="nexus-intelligence-backend"
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    NEXUS_GIT_COMMIT=$NEXUS_GIT_COMMIT NEXUS_BUILD_DATE=$NEXUS_BUILD_DATE
WORKDIR /app
COPY --from=dependencies /app/.venv .venv
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
USER 10001:10001
CMD ["uvicorn", "app.api:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers"]
