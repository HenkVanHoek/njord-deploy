# 🏗️ NjordDeploy: Miniflux

[![Curated & Verified](https://img.shields.io/badge/Curated-Verified%20on%20Proxmox%20VE-10b981.svg)](/docs/test-reports/LATEST_RUN.md)
[![Architecture](https://img.shields.io/badge/Arch-ARM64%20%7C%20AMD64-blue.svg)]()
[![Container Engine](https://img.shields.io/badge/Engine-Docker%20%7C%20Rootless%20Podman-orange.svg)]()
[![Data Sovereignty](https://img.shields.io/badge/Data%20Sovereignty-100%25%20Self--Hosted-green.svg)]()
[![Category](https://img.shields.io/badge/Category-News%20%26%20Bookmarks-purple.svg)]()

> Minimalist, fast, and opinionated RSS feed reader written in Go.

- **Upstream Project:** [Miniflux](https://miniflux.app/)
- **Source Repository:** [github.com/miniflux/v2](https://github.com/miniflux/v2)
- **Container Image:** `miniflux/miniflux`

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
> Tested on Proxmox LXC: docker (2.3.6, 2026-12-01), podman (16.15, 2026-09-14); Proxmox VM: docker (16.15, 2026-09-14), podman (1.19, 2026-09-14).
---

## 🚀 Quick Start (Standalone Docker Compose)

```yaml
services:
  miniflux:
    image: "miniflux/miniflux:latest"
    container_name: njorddeploy-miniflux
    restart: unless-stopped
    environment:
      - RUN_MIGRATIONS=1
      - DATABASE_URL=postgres://miniflux:minifluxpassword@miniflux_db/miniflux?sslmode=disable
      - CREATE_ADMIN=1
      - ADMIN_USERNAME=admin
      - ADMIN_PASSWORD=adminpassword
    ports:
      - "8105:8080"
    depends_on:
      - miniflux_db
    networks:
      - njorddeploy_net

  miniflux_db:
    image: postgres:16-alpine
    container_name: njorddeploy-miniflux-db
    restart: unless-stopped
    environment:
      - POSTGRES_USER=miniflux
      - POSTGRES_PASSWORD=minifluxpassword
      - POSTGRES_DB=miniflux
    volumes:
      - "./data/miniflux/db:/var/lib/postgresql/data"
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
| `MINIFLUX_WEB_PORT` | `8105` | Miniflux web interface port. |

---

## 🔑 First-Run Onboarding Guide

Log in with username admin and the configured initial password.

- **Default Username / Role:** `admin`
- **Upstream Setup Guide:** [https://miniflux.app/docs/](https://miniflux.app/docs/)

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

Deploy **Miniflux** with 1-click using the **[NjordDeploy Configurator](https://github.com/HenkVanHoek/njord-deploy)**.
