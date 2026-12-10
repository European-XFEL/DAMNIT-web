# -------------------------------------------------
# Base: Node + pnpm + dependencies
# -------------------------------------------------
FROM node:24-alpine AS base
ARG APP_DIR
RUN test -n "$APP_DIR" || { echo "Set APP_DIR to apps/app, apps/demo or apps/site" >&2; exit 1; }

RUN corepack enable
WORKDIR /usr/src/app

# Prepare workspace. pnpm hashes every file named by patchedDependencies before
# it resolves anything, so patches/ must land before the source tree does.
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY patches/ patches/
COPY ${APP_DIR}/package.json ${APP_DIR}/
COPY packages/ui/package.json packages/ui/
COPY packages/shared/package.json packages/shared/
COPY packages/config/package.json packages/config/
COPY packages/testing/package.json packages/testing/

# Install workspace dependencies
RUN pnpm install --recursive --frozen-lockfile

# -------------------------------------------------
# Build: Create static web pages using Vite
# -------------------------------------------------
FROM base AS build
ARG APP_DIR

# An argument with no default stays unset when compose does not pass it, so
# each app builds with only its own variables.
ARG VITE_BASE_URL
ARG VITE_APP_URL
ARG VITE_DEMO_URL
ARG VITE_UMAMI_ENABLED=false
ARG VITE_UMAMI_WEBSITE_ID
ARG VITE_UMAMI_HOST_URL
ARG DAMNIT_WEB_VERSION
RUN test -n "$DAMNIT_WEB_VERSION" || { echo "Set DAMNIT_WEB_VERSION from scripts/version.sh, as frontend/README.md shows" >&2; exit 1; }

# Copy the rest of the codebase
COPY . .

WORKDIR /usr/src/app/${APP_DIR}
RUN pnpm build

# -------------------------------------------------
# Preview: Serve static web pages using Vite
# -------------------------------------------------
FROM base AS preview
ARG APP_DIR

ARG PREVIEW_PORT=4173
ENV PREVIEW_PORT=${PREVIEW_PORT}

ARG VITE_BASE_URL
ENV VITE_BASE_URL=${VITE_BASE_URL}

ARG VITE_API
ENV VITE_API=${VITE_API}

# Copy the rest of the codebase
COPY . .

# Copy built dist from build stage
COPY --from=build /usr/src/app/${APP_DIR}/dist /usr/src/app/${APP_DIR}/dist

# Start preview server
WORKDIR /usr/src/app/${APP_DIR}

EXPOSE ${PREVIEW_PORT}
CMD ["pnpm", "preview", "--host", "0.0.0.0", "--port", "$PREVIEW_PORT"]
