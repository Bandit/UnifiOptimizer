# Home Assistant add-on image for UnifiOptimizer.
#
# BUILD_FROM is substituted per architecture by the Home Assistant builder from
# ./build.yaml. To build it by hand for a local test, pass the base explicitly:
#
#   docker build -t unifioptimizer-addon:test \
#     --build-arg BUILD_FROM=ghcr.io/home-assistant/aarch64-base-python:3.12-alpine3.19 \
#     addon/
#
# BUILT FROM THE BANDIT FORK AT ONE PINNED COMMIT, NOT FROM PyPI. The fork
# carries fixes (setup instructions, Settings-page notes) that are not in any
# published `unifioptimizer` wheel, and the dashboard ships inside the package
# (netadmin/_webui/), so the only way to get them is to build the package here.
#
# The Home Assistant builder only gives this build the addon/ directory, so the
# source is fetched with git at UNIFIOPTIMIZER_COMMIT and checked: the build
# fails unless HEAD is exactly that commit (git verifies the content against
# the hash). A commit cannot name itself, so the pin always points at an
# earlier commit on main; bump it after merging any change outside addon/.
#
# Three stages, so neither Node nor git nor the source tree reaches the image:
#   1. web   -- fetch the pinned commit, build the dashboard (tools/build_web.py
#               does the same: `npm ci && npm run build`, then copy web/dist to
#               netadmin/_webui/).
#   2. wheel -- build the unifioptimizer wheel from that tree and check it
#               bundles the dashboard and carries NETADMIN_VERSION.
#   3. final -- install that one local wheel plus its [mcp] extra.
#
# To go back to the published package (e.g. once upstream ships these fixes),
# restore the PyPI install with its sha256 pin from git history (#1).
ARG BUILD_FROM

# --------------------------------------------------------------------------- #
# 1. Source at the pinned commit, plus the built dashboard
# --------------------------------------------------------------------------- #
FROM node:22-alpine AS web

ARG UNIFIOPTIMIZER_REPO=https://github.com/Bandit/UnifiOptimizer.git
ARG UNIFIOPTIMIZER_COMMIT=111b056729b09e05bcd181eb3e4ea093581913a7

RUN apk add --no-cache git

WORKDIR /src
RUN set -eu \
    && git init -q . \
    && git remote add origin "${UNIFIOPTIMIZER_REPO}" \
    && git fetch -q --depth 1 origin "${UNIFIOPTIMIZER_COMMIT}" \
    && git checkout -q FETCH_HEAD \
    && test "$(git rev-parse HEAD)" = "${UNIFIOPTIMIZER_COMMIT}" \
    && rm -rf .git

RUN set -eu \
    && cd web \
    && npm ci --no-audit --no-fund \
    && npm run build \
    && rm -rf ../netadmin/_webui \
    && cp -r dist ../netadmin/_webui \
    && rm -rf node_modules dist

# --------------------------------------------------------------------------- #
# 2. The wheel, built from that tree
# --------------------------------------------------------------------------- #
FROM ${BUILD_FROM} AS wheel

ARG NETADMIN_VERSION=0.9.3

COPY --from=web /src /src
# A missing wheel under this exact name means pyproject.toml's version moved
# without NETADMIN_VERSION (or the reverse); fail rather than ship a mismatch.
RUN set -eu \
    && pip wheel --no-cache-dir --no-deps --wheel-dir /wheels /src \
    && wheel="/wheels/unifioptimizer-${NETADMIN_VERSION}-py3-none-any.whl" \
    && test -f "${wheel}" \
    && python3 -c 'import sys, zipfile; names = zipfile.ZipFile(sys.argv[1]).namelist(); sys.exit(0 if "netadmin/_webui/index.html" in names else "wheel is missing netadmin/_webui/index.html")' "${wheel}"

# --------------------------------------------------------------------------- #
# 3. The add-on image
# --------------------------------------------------------------------------- #
FROM ${BUILD_FROM}

# The add-on's persistent directory, mounted by the Supervisor and preserved
# across add-on updates. Everything mutable lands here: secrets.env, config.yaml,
# the SQLite store, and the logs.
ENV NETADMIN_DATA_DIR=/data \
    DB_PATH=/data/netadmin.db \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# Kept in lockstep with addon/config.yaml and pyproject.toml (a test enforces
# it); stage 2 fails if the pinned commit's package has a different version.
ARG NETADMIN_VERSION=0.9.3

# --no-cache keeps the wheel cache out of the layer. --only-binary=:all: is the
# guard that matters on musl: it fails loudly if any dependency lacks a
# musllinux wheel, instead of silently starting a source build that would need a
# toolchain this image does not have. The unifioptimizer wheel itself is the
# local, already-built file from stage 2.
#
# [mcp] pulls in the optional MCP SDK (docs/MCP_SERVER.md) so the remote mount
# at /mcp works out of the box, same as Dockerfile.netadmin. It stays an extra
# in pyproject.toml, not a core dependency: the daemon never imports it, and
# the route stays absent (404) until the add-on's mcp_token option is set
# (netadmin/server/mcp_mount.py). The SDK is pure-Python (py3-none-any), so it
# does not weaken the --only-binary=:all: musllinux guard above.
COPY --from=wheel /wheels /tmp/wheels
RUN set -eu \
    && pip install --no-cache-dir --only-binary=:all: \
         "/tmp/wheels/unifioptimizer-${NETADMIN_VERSION}-py3-none-any.whl[mcp]" \
    && rm -rf /tmp/wheels

COPY run.sh /run.sh
RUN chmod a+x /run.sh

# s6-overlay is the base image's entrypoint and runs CMD as the add-on's service.
CMD [ "/run.sh" ]
