# 🏗️ NjordDeploy: SnapOtter

[![Curated & Verified](https://img.shields.io/badge/Curated-Verified%20on%20Proxmox%20VE-10b981.svg)](/docs/test-reports/LATEST_RUN.md)
[![Architecture](https://img.shields.io/badge/Arch-ARM64%20%7C%20AMD64-blue.svg)]()
[![Container Engine](https://img.shields.io/badge/Engine-Docker%20%7C%20Rootless%20Podman-orange.svg)]()
[![Data Sovereignty](https://img.shields.io/badge/Data%20Sovereignty-100%25%20Self--Hosted-green.svg)]()
[![Category](https://img.shields.io/badge/Category-Productivity-purple.svg)]()

> Privacy-first, open-source self-hosted file and media toolkit with 200+ tools for PDFs, images, video, audio, and local AI (OCR, background removal, upscaling, transcription). Supports both Embedded Mode (single container with built-in loopback PostgreSQL 17 & Redis 8 for quick homelab/Raspberry Pi setups) and Production Stack (3 containers with dedicated PostgreSQL 17 & Redis 8 for VPS/cloud hosting, teams, and automated backups).

- **Upstream Project:** [SnapOtter](https://snapotter.com)
- **Source Repository:** [github.com/snapotter-hq/SnapOtter](https://github.com/snapotter-hq/SnapOtter)
- **Container Image:** `snapotter/snapotter`

---

## ✨ Why this Configuration?

- **True Data Sovereignty:** 100% GDPR/AVG-compliant on-premises deployment.
  You own your configuration, local persistent data, and operational audit
  trail without Big Tech vendor lock-in.
- **Hardware Agnostic:** Optimized and verified across low-power ARM64 Single
  Board Computers (Raspberry Pi 5) and x86_64 hypervisors (Proxmox VE LXC & VM).
- **Engine Freedom:** Curated and supported under standard **Docker Engine**
  as well as unprivileged rootless **Podman** environments.
- **Resource Footprint:**
  - **RAM Profile:** 2048mb
  - **CPU Profile:** 1000m
  - **Storage:** Ssd
> **Platform Verification Notes:**
> Tested on Proxmox LXC: docker (2.4.0, 2026-12-04).
---

## 🚀 Quick Start (Standalone Docker Compose)

```yaml
services:
  snapotter:
    image: "snapotter/snapotter:2.4.0"
    container_name: njorddeploy-snapotter
    restart: unless-stopped
    ports:
      - "1349:1349"
    volumes:
      - "data_root/snapotter/data:/data"
      - "data_root/snapotter/workspace:/tmp/workspace"
    environment:
      AUTH_ENABLED: "true"
      DEFAULT_USERNAME: "admin"
      DEFAULT_PASSWORD: "ChangeMe_SnapOtter_Admin_2026"
      BASE_PATH: ""
      TRUST_PROXY: "loopback,linklocal,uniquelocal"
      CONCURRENT_JOBS: "2"
      MAX_WORKER_THREADS: "2"
      AI_SIDECAR_IDLE_TIMEOUT: "600"
      TZ: "Etc/UTC"

    healthcheck:
      test: ["CMD", "curl", "-sf", "--max-time", "5", "http://localhost:1349/api/v1/health"]
      interval: 30s
      timeout: 5s
      start_period: 60s
      retries: 3
    networks:
      - njorddeploy_net

networks:
  njorddeploy_net:
```

Start the service:
```bash
docker compose up -d
```

---

## ⚙️ Configuration & Environment Variables

| Variable | Default Value | Description |
|---|---|---|
| `SNAPOTTER_DEPLOYMENT_MODE` | `embedded` | Select the architecture best suited for your environment. 'embedded' (recommended for homelabs, Raspberry Pi, and personal use) runs a single container with built-in loopback PostgreSQL 17 and Redis 8 for zero-hassle setup. 'production' (recommended for VPS/cloud hosting, teams, heavy workloads, and automated database backups) deploys a decoupled 3-container stack with dedicated PostgreSQL 17 and Redis 8 containers using least-privilege database roles. |
| `SNAPOTTER_WEB_PORT` | `1349` | The host port for accessing the SnapOtter web UI and REST API. |
| `SNAPOTTER_ADMIN_USERNAME` | `admin` | Initial administrator username seeded on first boot. |
| `SNAPOTTER_ADMIN_PASSWORD` | `ChangeMe_SnapOtter_Admin_2026` | Initial administrator password seeded on first boot. Replace the default with a strong password before deploying to any network-accessible or cloud host. |
| `SNAPOTTER_CONCURRENT_JOBS` | `2` | Maximum number of parallel processing jobs (0 = auto/unlimited). Set to 1 on low-RAM devices such as Raspberry Pi (2-4 GB RAM), or 2-4 on a VPS or server. |
| `SNAPOTTER_MAX_WORKER_THREADS` | `2` | Maximum worker threads per job (0 = auto). Keep at 2 on Raspberry Pi or small VPS instances to prevent out-of-memory errors. |
| `SNAPOTTER_AI_IDLE_TIMEOUT` | `600` | Idle timeout in seconds before the local AI sidecar unloads to free ~2 GB RAM (0 = keep loaded permanently). |
| `SNAPOTTER_BASE_PATH` | *None* | Optional URL subpath when hosting SnapOtter under a subfolder behind a reverse proxy (e.g., /snapotter). Leave empty for root or subdomain hosting. |
| `SNAPOTTER_DB_PASSWORD` | `ChangeMe_SnapOtter_PgOwner_2026` | Only used when Deployment Mode is 'production'. Owner password for the dedicated PostgreSQL 17 database (used for schema migrations). Use URL-safe alphanumeric characters, underscores, or hyphens. |
| `SNAPOTTER_DB_APP_PASSWORD` | `ChangeMe_SnapOtter_PgApp_2026` | Only used when Deployment Mode is 'production'. Password for the least-privilege snapotter_app runtime database role. Use URL-safe alphanumeric characters, underscores, or hyphens. |
| `SNAPOTTER_REDIS_PASSWORD` | `ChangeMe_SnapOtter_Redis_2026` | Only used when Deployment Mode is 'production'. Authentication password for the dedicated Redis 8 container. Use URL-safe alphanumeric characters, underscores, or hyphens. |
| `TZ` | `Etc/UTC` | Timezone for the SnapOtter container (e.g., Europe/Amsterdam, Europe/Berlin, America/New_York). |

---

## 🔑 First-Run Onboarding Guide

Open the SnapOtter web UI and sign in with the configured SNAPOTTER_ADMIN_USERNAME (default: admin) and SNAPOTTER_ADMIN_PASSWORD. If you kept the default password, SnapOtter will require a password change on first login. Choose Embedded Mode for a quick single-container homelab install or Production Mode for a 3-container PostgreSQL + Redis stack.

- **Default Username / Role:** `admin`
- **Upstream Setup Guide:** [https://docs.snapotter.com](https://docs.snapotter.com)

---
## 🔌 Ecosystem Integration with NjordDeploy

While this service can be run standalone, it integrates seamlessly into
the **NjordDeploy** self-hosting ecosystem:
- **Zero-Trust Network Isolation:** Isolated container bridge networks
  prevent direct external exposure of private database or caching layers.
- **Automated SSL & Ingress:** Plug-and-play reverse proxy integration with
  **Nginx Proxy Manager**, **Caddy**, or **Traefik** with automated Let's Encrypt certificates.
- **Disaster Recovery:** Integrated into NjordDeploy's backup engine with
  scheduled volume snapshots and atomic state restoration.
- **Observability:** Compatible with Prometheus, Grafana, and Uptime Kuma
  health probes.

---

## 🧪 Curated Quality & Verification Matrix

This curated component is part of the NjordDeploy automated Proxmox VE matrix:
- **Proxmox LXC (Docker Engine):** Curated & Verified
- **Proxmox LXC (Rootless Podman):** Curated & Verified
- **Proxmox QEMU VM (Docker Engine):** Curated & Verified
- **Proxmox QEMU VM (Rootless Podman):** Curated & Verified

View the latest multi-environment test results in the [Fleet Health Dashboard](/docs/test-reports/LATEST_RUN.md).

---

## 📦 Deploy with NjordDeploy (Recommended)

Don't want to manage passwords, volume permissions, SSL certificates, and network bindings manually?

Deploy **SnapOtter** with 1-click using the **[NjordDeploy Configurator](https://github.com/HenkVanHoek/njord-deploy)**.
