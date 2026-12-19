# Running in Docker

UnifiOptimizer is built to run as a Home Assistant app (see the
[README](../README.md#install-in-home-assistant)). This page is for running the
same daemon in Docker instead, with Compose or plain `docker run`, on a host
without Home Assistant. The app's own build is described in
[`HOME_ASSISTANT_APP.md`](HOME_ASSISTANT_APP.md).

No image is published to a registry, so both paths build locally. The Compose
build takes about ten seconds on a warm Docker cache.

---

## Docker Compose

From a clone of the repository:

```bash
git clone https://github.com/Bandit/UnifiOptimizer.git
cd UnifiOptimizer
docker compose up -d
```

Then open <http://127.0.0.1:8765/> and complete the first-run setup, which
writes your controller credentials into the data volume.

`docker-compose.yml` is deliberately not the shortest file that would work.
Three of its choices matter:

**The port is published to loopback only.** `127.0.0.1:8765:8765`, not
`8765:8765`. GET reads on the API are open by design once configured, so the
short form would publish your full network inventory to everyone on the LAN.
State-changing routes already refuse to work without `NETADMIN_API_TOKEN`, and
the remote MCP server at `/mcp` is separately gated by `NETADMIN_MCP_TOKEN`
(see "Enabling the remote MCP server" below), but neither of those makes the
read surface above safe to publish. For remote access, put a reverse proxy
that authenticates in front of it.

**Storage is a named volume.** The image runs as a non-root user, uid 501 by
default. Docker seeds a new named volume from the image with that ownership
already correct, on any host, so there is no uid bookkeeping for you to get
wrong. `secrets.env`, `config.yaml`, `netadmin.db`, and the logs all live in it
and survive `docker compose pull && docker compose up -d`.

**`NETADMIN_DATA_DIR` is set explicitly.** `/app/data` is also where the default
cwd-relative lookup lands, but pinning it means an upgrade cannot quietly start
writing somewhere else.

### Everyday commands

```bash
docker compose logs -f              # follow the daemon log
docker compose restart              # restart after a config change
docker compose down                 # stop; the named volume survives
docker compose down -v              # stop and DELETE the database
docker compose up -d --build        # rebuild after pulling new code
```

### Reaching files in the volume

```bash
docker compose exec netadmin cat /app/data/secrets.env
docker compose cp netadmin:/app/data/netadmin.db ./netadmin-backup.db
```

### Enabling fix apply over HTTP

Reads work without a token. Every mutating endpoint is refused until one is set,
which is the safe default. To enable them, uncomment `NETADMIN_API_TOKEN` in
`docker-compose.yml` and put the value in a gitignored `.env` next to it:

```bash
echo "NETADMIN_API_TOKEN=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')" >> .env
docker compose up -d
```

### Enabling the remote MCP server

The image ships the optional `mcp` extra already, so a Claude client on the LAN
can read the history store over `/mcp` once you set a token. `NETADMIN_MCP_TOKEN`
is a **separate** credential from `NETADMIN_API_TOKEN`, and never falls back to
it in either direction, since it authorizes read-only MCP tool calls, not
controller mutations. Uncomment `NETADMIN_MCP_TOKEN` in `docker-compose.yml` the
same way:

```bash
echo "NETADMIN_MCP_TOKEN=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')" >> .env
docker compose up -d
```

Unset, `/mcp` answers `404`: the feature is simply absent, not merely
unauthenticated. See `docs/MCP_SERVER.md` for the client-side setup.

### If you want the data on the host instead

A bind mount only works when the host directory is writable by the container's
uid. Build the image for your own uid and gid, then mount:

```bash
docker compose build --build-arg APP_UID="$(id -u)" --build-arg APP_GID="$(id -g)"
```

and replace the `volumes:` block with `- ./data:/app/data`. Create `./data`
yourself first, otherwise Docker creates it owned by root and the daemon cannot
write. On Docker Desktop for macOS this is unnecessary: the file sharing layer
maps ownership for you.

---

## Plain `docker run`

Same result without Compose. Build once, then run:

```bash
docker build -f Dockerfile.netadmin -t unifioptimizer:local .

docker run -d --name unifioptimizer --restart unless-stopped \
  -p 127.0.0.1:8765:8765 \
  -v netadmin-data:/app/data \
  -e NETADMIN_DATA_DIR=/app/data \
  unifioptimizer:local
```

The same three rules apply: loopback-only publish, named volume,
`NETADMIN_DATA_DIR` pinned. `docker logs -f unifioptimizer` follows the log.

---

## Building for other architectures and hosts

`./deploy/build-multiarch.sh` builds arm64 and amd64 from the same Dockerfile to
a local OCI tarball, prints the manifest list to prove both are present, and
pushes nothing. Set `SMOKE=1` to also load the host-native arch and run an
import test. The image has no arch-specific binaries, so the same Dockerfile
also builds with Apple's `container` CLI on Apple Silicon.

Whichever way you build it, the image holds no secrets: credentials and the
SQLite store live on the mounted data volume, and `.dockerignore` keeps
`secrets.env` and the database out of every layer.
