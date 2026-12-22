FROM python:3.12-slim AS dependencies
COPY pyproject.toml uv.lock /srv/
RUN --mount=from=ghcr.io/astral-sh/uv:0.13.9,source=/uv,target=/usr/bin/uv \
    --mount=type=secret,id=ca,target=/etc/ssl/certs/ca-certificates.crt \
    cd /srv && uv --system-certs sync --locked --no-cache --no-install-project

FROM python:3.12-slim
ENV PATH="/srv/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTEST_ADDOPTS="-p no:cacheprovider"
COPY --chown=10001:10001 . /srv/
COPY --from=dependencies /srv/.venv /srv/.venv
WORKDIR /srv
USER 10001
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
