# syntax=docker/dockerfile:1

FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.4 /uv /uvx /bin/

WORKDIR /src/damnit-web

ENV \
  PYTHONOPTIMIZE=2 \
  UV_COMPILE_BYTECODE=1 \
  UV_LINK_MODE=copy \
  UV_CACHE_DIR=/opt/uv-cache/

# --locked checks the lock against every member's metadata, so copy each one
COPY pyproject.toml uv.lock ./
COPY api/pyproject.toml api/
COPY libs/core/pyproject.toml libs/core/
COPY libs/damnit/pyproject.toml libs/damnit/
COPY libs/databases/pyproject.toml libs/databases/
COPY libs/mymdc/pyproject.toml libs/mymdc/
COPY workers/proposal-sync/pyproject.toml workers/proposal-sync/

RUN --mount=type=cache,target=/opt/uv-cache/ \
  uv sync --locked --package damnit-web-proposal-sync --no-install-workspace

COPY libs/ libs/
COPY workers/proposal-sync/src/ workers/proposal-sync/src/

RUN --mount=type=cache,target=/opt/uv-cache/ \
  uv sync --locked --package damnit-web-proposal-sync

WORKDIR /src/damnit-web/workers/proposal-sync
CMD ["uv", "run", "-m", "damnit_web.proposal_sync"]
