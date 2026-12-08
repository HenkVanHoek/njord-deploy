# 🏗️ NjordDeploy: Paperless-ngx

[![Curated & Verified](https://img.shields.io/badge/Curated-Verified%20on%20Proxmox%20VE-10b981.svg)](/docs/test-reports/LATEST_RUN.md)
[![Architecture](https://img.shields.io/badge/Arch-ARM64%20%7C%20AMD64-blue.svg)]()
[![Container Engine](https://img.shields.io/badge/Engine-Docker%20%7C%20Rootless%20Podman-orange.svg)]()
[![Data Sovereignty](https://img.shields.io/badge/Data%20Sovereignty-100%25%20Self--Hosted-green.svg)]()
[![Category](https://img.shields.io/badge/Category-Productivity-purple.svg)]()

> A document management system that transforms your physical documents into a searchable online archive so you can keep, well, less paper. It automatically imports, tags, and archives your scanned documents.

- **Source Repository:** [github.com/paperless-ngx/paperless-ngx](https://github.com/paperless-ngx/paperless-ngx)
- **Container Image:** `ghcr.io/paperless-ngx/paperless-ngx`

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
  - **RAM Profile:** Medium
  - **CPU Profile:** Medium
  - **Storage:** Persistent
> **Platform Verification Notes:**
> Tested on Proxmox LXC: docker (3.5.1, 2026-11-18), podman (7.4.11, 2026-09-14); Proxmox VM: docker (3.1.3, 2026-09-14), podman (7.4.11, 2026-09-14).
---

## 🚀 Quick Start (Standalone Docker Compose)

```yaml
services:
  paperless-ngx:
    container_name: njorddeploy-paperless-ngx
    image: "ghcr.io/paperless-ngx/paperless-ngx:latest"
    ports:
      - "8000:8000"
    environment:
      - "PAPERLESS_REDIS=redis://njorddeploy-paperless-broker:6379"
      - "PAPERLESS_DBHOST=njorddeploy-paperless-db"
      - "PAPERLESS_DBNAME=paperless"
      - "PAPERLESS_DBUSER=paperless"
      - "PAPERLESS_DBPASS=jp2ioLkJhGfDsAqWe123456_pgpass"
      - "PAPERLESS_SECRET_KEY=PasW0rD1nC0mP1eX_K3yS3cR3t_L0nG_R@nD0m_S7r!nG_F0r_P@p3rL3sS"
      - "PAPERLESS_URL=http://localhost:8000"
      - "PAPERLESS_ALLOWED_HOSTS=*"
      - "USERMAP_UID=0"
      - "USERMAP_GID=0"
      - "TZ=Etc/UTC"
    volumes:
      - "./data/paperless-ngx/data:/usr/src/paperless/data"
      - "./data/paperless-ngx/media:/usr/src/paperless/media"
      - "./data/paperless-ngx/export:/usr/src/paperless/export"
      - "./data/paperless-ngx/consume:/usr/src/paperless/consume"
    depends_on:
      - njorddeploy-paperless-broker
      - njorddeploy-paperless-db
    networks:
      - njorddeploy_net
    user: "0:0"

  njorddeploy-paperless-broker:
    container_name: njorddeploy-paperless-broker
    image: redis:7-alpine
    volumes:
      - "./data/paperless-ngx/redisdata:/data"
    networks:
      - njorddeploy_net
    user: "0:0"

  njorddeploy-paperless-db:
    container_name: njorddeploy-paperless-db
    image: postgres:16-alpine
    environment:
      - "POSTGRES_USER=paperless"
      - "POSTGRES_PASSWORD=jp2ioLkJhGfDsAqWe123456_pgpass"
      - "POSTGRES_DB=paperless"
    volumes:
      - "./data/paperless-ngx/pgdata:/var/lib/postgresql/data"
    networks:
      - njorddeploy_net
    user: "0:0"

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
| `PAPERLESS_WEB_PORT` | `8000` | The host port for accessing the Paperless-ngx web interface. |
| `PAPERLESS_URL` | `http://localhost:8000` | The public URL used to access Paperless-ngx (e.g., https://paperless.example.com). |
| `PAPERLESS_ALLOWED_HOSTS` | `*` | Comma-separated list of allowed hostnames or IP addresses for Django ALLOWED_HOSTS (use '*' to allow all hosts, or specify your domain/IP). |
| `PAPERLESS_DBNAME` | `paperless` | The name of the PostgreSQL database used by Paperless-ngx. |
| `PAPERLESS_DBUSER` | `paperless` | The username for accessing the PostgreSQL database. |
| `PAPERLESS_DBPASS` | `jp2ioLkJhGfDsAqWe123456_pgpass` | The password for the PostgreSQL database user. |
| `PAPERLESS_SECRET_KEY` | `PasW0rD1nC0mP1eX_K3yS3cR3t_L0nG_R@nD0m_S7r!nG_F0r_P@p3rL3sS` | A unique secret key used for cryptographic signing in Paperless-ngx. Keep this secure. |
| `USERMAP_UID` | `0` | The User ID (UID) that the Paperless-ngx container will use. Set to 0 for root, or match your host user for permission consistency. |
| `USERMAP_GID` | `0` | The Group ID (GID) that the Paperless-ngx container will use. Set to 0 for root, or match your host group for permission consistency. |
| `TZ` | `Etc/UTC` | Specify the timezone for the container (e.g., Europe/Berlin, America/New_York). |

---

## 🔑 First-Run Onboarding Guide

Open Paperless-ngx web UI and complete the initial onboarding setup.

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

Deploy **Paperless-ngx** with 1-click using the **[NjordDeploy Configurator](https://github.com/HenkVanHoek/njord-deploy)**.
