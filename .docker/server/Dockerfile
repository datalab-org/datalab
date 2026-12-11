# syntax=docker/dockerfile:1

# Pinned, as each new uv release would otherwise invalidate the cached layers below it,
# including the dependency install
FROM ghcr.io/astral-sh/uv:0.13.10 AS uv_image

FROM python:3.11.18-slim-trixie AS build
ARG TARGETARCH
SHELL ["/bin/bash", "--login", "-c"]

# Useful for installing deps from git, preventing big downloads and bandwith quotas
ENV GIT_LFS_SKIP_SMUDGE=1

# Install system dependencies
RUN apt update && \
    apt install -y \
        git \
        gnupg \
        curl \
        tree \
        mdbtools \
        ca-certificates \
        netbase \
        tzdata \
    && apt clean && rm -rf /var/lib/apt/lists/*

# Install MongoDB tools in the official way
WORKDIR /opt

RUN if [ "$TARGETARCH" = "arm64" ]; then \
      ARCH="arm64"; \
    else \
      ARCH="x86_64"; \
    fi && \
    curl -fsSL https://fastdl.mongodb.org/tools/db/mongodb-database-tools-ubuntu2204-${ARCH}-100.9.0.deb -o mongodb-tools.deb && \
    apt update && \
    (apt install -y ./mongodb-tools.deb || apt --fix-broken install -y) && \
    rm -f mongodb-database-tools-*.deb && \
    apt clean &&  \
    mongodump --help

COPY --from=uv_image /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/.venv \
    UV_PYTHON=python3.11

# Used to fake the version of the package in cases where datalab is only
# available as a git submodule or worktree
ARG SETUPTOOLS_SCM_PRETEND_VERSION
ENV SETUPTOOLS_SCM_PRETEND_VERSION=${SETUPTOOLS_SCM_PRETEND_VERSION}

WORKDIR /app
COPY ./pydatalab/tasks.py .
COPY ./pydatalab/pyproject.toml .
COPY ./pydatalab/uv.lock .


# plugins.toml lives at the repo root; copy it one level above WORKDIR so that
# `invoke dev.install` finds it via `<tasks.py>/../plugins.toml` (i.e. /plugins.toml),
# and retain the conventional in-repository plugin source location.
COPY ./plugins.tom[l] /plugins.toml
COPY ./pydatalab/plugins/ /pydatalab/plugins/

# Install the base datalab venv with dev dependencies (to include invoke)
# then expose a temporary build-context mount while resolving local plugin
# sources. BuildKit discards writes to this mount after the layer. Local path
# plugins are installed non-editably, so neither the mount nor their sources
# are retained in the image.
RUN --mount=type=bind,source=.,target=/source,rw \
    uv sync --extra server --locked && \
    PYDATALAB_PLUGIN_SOURCE_ROOT=/source uv run invoke dev.install --no-dev

WORKDIR /app

# Install the local version of the package and mount the repository data to get version info
COPY ./pydatalab/ ./
RUN git config --global --add safe.directory /

# Install in editable mode so the development image can use source changes without reinstalling the package.
# setuptools-scm gets its version from SETUPTOOLS_SCM_PRETEND_VERSION (build arg above) rather than
# a `.git` bind mount, so this layer doesn't invalidate on every commit.
RUN uv pip install --python /opt/.venv/bin/python --no-deps --editable .


FROM build AS dev
# Hot-reloading dev server

ENV PORT=5001
CMD ["/bin/bash", "-c", "/opt/.venv/bin/invoke dev.serve --host 0.0.0.0 --port ${PORT}"]
HEALTHCHECK --interval=30s --timeout=30s --start-interval=15s --start-period=30s --retries=3 CMD curl --fail http://localhost:${PORT}/healthcheck/is_ready || exit 1

FROM build AS api
# Production gunicorn server

# Define some default gunicorn runtime args
ENV WEB_CONCURRENCY=4
ENV GUNICORN_CMD_ARGS="--preload --timeout 120 --graceful-timeout 90"
ENV PORT=5001

CMD ["/bin/bash", "-c", "/opt/.venv/bin/python -m gunicorn -b 0.0.0.0:${PORT} -w ${WEB_CONCURRENCY} ${GUNICORN_CMD_ARGS} 'pydatalab.main:create_app()'"]
HEALTHCHECK --interval=30s --timeout=30s --start-interval=15s --start-period=30s --retries=3 CMD curl --fail http://localhost:${PORT}/healthcheck/is_ready || exit 1
