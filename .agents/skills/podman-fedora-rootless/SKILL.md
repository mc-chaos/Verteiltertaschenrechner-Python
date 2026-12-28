---
name: podman-fedora-rootless
description: >-
  Use when authoring Containerfiles, podman-compose.yml stacks, bind mounts,
  healthchecks, live-reload scripts, or container E2E tests on Rootless Podman
  6.x with Fedora SELinux Enforcing and netavark/pasta networking.
---

# Rootless Podman & Fedora SELinux Patterns

Battle-tested rules for Rootless Podman (`6.x`, `netavark` + `pasta`) with
`podman-compose` (`1.6.x`) on Fedora Linux (`SELinux Enforcing`).

## 1. SELinux Bind Mounts (`Enforcing`)

- **Always label bind mounts:** Unlabeled host bind mounts fail inside containers
  with silent or fatal `Permission denied` (for example PostgreSQL ignoring
  `/docker-entrypoint-initdb.d/`).
  - Use **`:ro,Z`** (private MCS label) when a host path is mounted into **only one** container.
  - Use **`:ro,z`** (shared label) ONLY when multiple containers genuinely share the same mount.
  - Never run a temporary second `podman run ... -v <same-path>:ro,Z` against a path
    mounted into a live container — `:Z` relabels the MCS category and revokes the
    running container's read access! Validate inside the running container via
    `podman exec <container> <binary> validate ...` instead.
- **Directory mounts for live reload (`SIGHUP`):**
  - Single-file bind mounts bind the **inode**. Atomic editor/tool saves (`vim`,
    `sed -i`, `write`/`edit`) create a new inode on the host while the container
    still sees the old inode.
  - Mount the **parent directory** (`./services/otel:/etc/otelcol-contrib:ro,Z`)
    whenever the service reloads config via `SIGHUP` without container restart.

## 2. Rootless Networking (`pasta` & `netavark`)

- **Unprivileged ports & loopback binding:**
  - Host ports must be `>= 1024` and bound explicitly to loopback with safe defaults:
    `"${LOOPBACK_BIND:-127.0.0.1}:${WEBUI_PORT:-8080}:8080"`.
  - Without `:-` defaults, unset variables cause `podman-compose` to render `::8080`
    (all interfaces + random port).
- **Reaching host-loopback services via `host.containers.internal`:**
  - In Rootless Podman `6.x`, `host.containers.internal` inside a bridge network
    resolves to `pasta`'s gateway (`169.254.1.2`), which does NOT forward to host
    `127.0.0.1` by default.
  - Keep host debug services bound to `127.0.0.1` (never `0.0.0.0`) and pass a
    project-local `CONTAINERS_CONF_OVERRIDE` file with:
    ```toml
    [network]
    pasta_options = ["--map-host-loopback", "169.254.1.2"]
    ```
- **Network segmentation:** Separate public-facing proxy containers (`edge_net`)
  from internal services/datastores (`core_net`).

## 3. `podman-compose` (`1.6.x`) Operational Rules

- **Variable interpolation vs. `env_file`:**
  - `${VAR}` in `podman-compose.yml` (`ports`, `volumes`, etc.) reads the **caller's
    shell environment**, NOT `env_file:`. Startup scripts must fail-fast if the
    secrets file is missing/unpopulated and `set -a; source <secrets>; set +a`
    before invoking `podman-compose`.
  - Escape runtime container env vars inside `command:` / `healthcheck:` as `$$VAR`
    (for example `REDISCLI_AUTH="$$REDIS_PASSWORD"`).
- **`depends_on: condition: service_healthy` has no built-in timeout:**
  - `podman-compose` waits via an unbounded loop (`podman wait --condition=healthy`).
    Every referenced `service_healthy` target MUST define a working `healthcheck`,
    and outer startup scripts MUST enforce a bounded readiness timeout.
  - Distroless images without a shell/curl (`otel/opentelemetry-collector-contrib`,
    `otel-tui`) cannot run `CMD-SHELL` healthchecks; use `condition: service_started`
    and verify readiness over HTTP from a gateway/script.
  - `python:3.12-slim` has no `curl`/`wget`; use Python stdlib `urllib.request.urlopen`
    against a lightweight `/healthz` liveness route.
- **Image updates on running services:**
  - `podman-compose up -d --build <service>` may keep the existing container
    unless `--force-recreate` is passed when only image layers changed.

## 4. Container Hardening & Linux `AF_UNIX` Path Length

- **Hardening baseline:** Pin exact image tags (never `:latest`). Run app containers
  as non-root (`uid 10001` or `nginx-unprivileged` `101`), `read_only: true`,
  `tmpfs: ["/tmp"]`, `cap_drop: ["ALL"]`, `security_opt: ["no-new-privileges:true"]`,
  and `PYTHONDONTWRITEBYTECODE=1`. Add `.containerignore` excluding `.git`, `.venv`,
  `worktrees`, `tmp`, and secret files.
- **107-byte `AF_UNIX` `sun_path` limit:** Deep git worktree paths can push Podman
  `conmon` or headless Chromium `SingletonSocket` paths past 107 bytes. Point
  `TMPDIR` at the main repository root's `tmp/` (or a short relative `../../tmp`
  path) so all sockets stay under 107 bytes while remaining 100 % inside the repo.
