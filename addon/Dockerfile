# Home Assistant app image for UnifiOptimizer.
#
# PREBUILT IN CI, NOT ON THE HOME ASSISTANT MACHINE. addon/config.yaml names an
# `image`, so the Supervisor pulls ghcr.io/bandit/unifioptimizer-<arch>:<version>
# instead of building this file. The Release workflow
# (.github/workflows/release.yml) builds it once per architecture on a version
# tag, on a native runner for each, and pushes it; on a pull request it builds
# both without pushing, so a broken image fails the PR rather than a release.
#
# The build context is addon/ with the release wheel copied into it. The wheel
# is the same file the GitHub release ships: the package with the dashboard
# already bundled (netadmin/_webui/), built once by the workflow's wheel job.
# So this image needs neither Node nor git nor the source tree. To build it by
# hand for a local test:
#
#   python tools/build_web.py && python -m build --wheel
#   cp dist/unifioptimizer-<version>-py3-none-any.whl addon/
#   docker build -t unifioptimizer-app:test \
#     --build-arg BUILD_FROM=ghcr.io/home-assistant/amd64-base-python:3.12-alpine3.19 \
#     addon/
#
# BUILD_FROM is the per-architecture base listed in ./build.yaml; the workflow
# reads it from there.
ARG BUILD_FROM
FROM ${BUILD_FROM}

# The app's persistent directory, mounted by the Supervisor and preserved
# across app updates. Everything mutable lands here: secrets.env, config.yaml,
# the SQLite store, and the logs.
ENV NETADMIN_DATA_DIR=/data \
    DB_PATH=/data/netadmin.db \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# Kept in lockstep with addon/config.yaml and pyproject.toml (a test enforces
# it). A missing wheel under this exact name means the wheel in the context is
# from a different version; fail rather than ship a mismatch.
ARG NETADMIN_VERSION=0.9.4

# --no-cache keeps the wheel cache out of the layer. --only-binary=:all: is the
# guard that matters on musl: it fails loudly if any dependency lacks a
# musllinux wheel, instead of silently starting a source build that would need a
# toolchain this image does not have.
#
# [mcp] pulls in the optional MCP SDK (docs/MCP_SERVER.md) so the remote mount
# at /mcp works out of the box, same as Dockerfile.netadmin. It stays an extra
# in pyproject.toml, not a core dependency: the daemon never imports it, and
# the route stays absent (404) until the app's mcp_token option is set
# (netadmin/server/mcp_mount.py). The SDK is pure-Python (py3-none-any), so it
# does not weaken the --only-binary=:all: musllinux guard above.
COPY unifioptimizer-*.whl /tmp/wheels/
RUN set -eu \
    && wheel="/tmp/wheels/unifioptimizer-${NETADMIN_VERSION}-py3-none-any.whl" \
    && test -f "${wheel}" \
    && python3 -c 'import sys, zipfile; names = zipfile.ZipFile(sys.argv[1]).namelist(); sys.exit(0 if "netadmin/_webui/index.html" in names else "wheel is missing netadmin/_webui/index.html")' "${wheel}" \
    && pip install --no-cache-dir --only-binary=:all: "${wheel}[mcp]" \
    && rm -rf /tmp/wheels

COPY run.sh /run.sh
RUN chmod a+x /run.sh

# s6-overlay is the base image's entrypoint and runs CMD as the app's service.
CMD [ "/run.sh" ]
