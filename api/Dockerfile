# syntax=docker/dockerfile:1

FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.4 /uv /uvx /bin/

WORKDIR /src/damnit-web

ENV \
  PYTHONOPTIMIZE=2 \
  UV_COMPILE_BYTECODE=1 \
  UV_LINK_MODE=copy \
  UV_CACHE_DIR=/opt/uv-cache/

# Copy workspace root + member metadata for dependency install
COPY pyproject.toml uv.lock ./
COPY api/pyproject.toml api/
COPY libs/core/pyproject.toml libs/core/
COPY libs/damnit/pyproject.toml libs/damnit/
COPY libs/databases/pyproject.toml libs/databases/
COPY libs/mymdc/pyproject.toml libs/mymdc/
COPY workers/proposal-sync/pyproject.toml workers/proposal-sync/

# Not --frozen: it also installs the root project's dev group, which the next sync drops
RUN --mount=type=cache,target=/opt/uv-cache/ \
  uv sync --locked --package damnit-api --no-install-workspace

# Copy only the files needed to install the project
COPY libs/ libs/
COPY api/README.md api/
COPY api/src/ api/src/

RUN --mount=type=cache,target=/opt/uv-cache/ \
  uv sync --locked --package damnit-api

ARG DAMNIT_WEB_VERSION
RUN test -n "$DAMNIT_WEB_VERSION" || { echo "Set DAMNIT_WEB_VERSION from scripts/version.sh, as api/docs/deployment.md shows" >&2; exit 1; }
ENV DAMNIT_WEB_VERSION=$DAMNIT_WEB_VERSION

EXPOSE 8443

WORKDIR /src/damnit-web/api
CMD ["uv", "run", "-m", "damnit_api.main"]
