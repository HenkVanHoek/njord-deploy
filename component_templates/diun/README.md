# 🏗️ NjordDeploy: Diun (Update Notifier)

[![Curated & Verified](https://img.shields.io/badge/Curated-Verified%20on%20Proxmox%20VE-10b981.svg)](/docs/test-reports/LATEST_RUN.md)
[![Architecture](https://img.shields.io/badge/Arch-ARM64%20%7C%20AMD64-blue.svg)]()
[![Container Engine](https://img.shields.io/badge/Engine-Docker%20%7C%20Rootless%20Podman-orange.svg)]()
[![Data Sovereignty](https://img.shields.io/badge/Data%20Sovereignty-100%25%20Self--Hosted-green.svg)]()
[![Category](https://img.shields.io/badge/Category-System%20%26%20Tools-purple.svg)]()

> CLI application to analyze Docker images and send notifications when image updates are published.

- **Upstream Project:** [Diun (Update Notifier)](https://crazymax.dev/diun/)
- **Source Repository:** [github.com/crazy-max/diun](https://github.com/crazy-max/diun)
- **Container Image:** `crazymax/diun`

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
> Tested on Proxmox LXC: docker (4.34.0, 2026-11-20), podman (4.33.0, 2026-09-14); Proxmox VM: docker (4.33.0, 2026-09-14), podman (4.33.0, 2026-09-14).
---

## 🚀 Quick Start (Standalone Docker Compose)

```yaml
services:
  diun:
    image: "crazymax/diun:latest"
    container_name: njorddeploy-diun
    restart: unless-stopped
    environment:
      - TZ=UTC
      - LOG_LEVEL=info
      - DIUN_WATCH_WORKERS=2
      - DIUN_WATCH_SCHEDULE=0 0 * * *
      - DIUN_PROVIDERS_DOCKER=true
    volumes:
      - "./data/diun/data:/data"
      - /var/run/docker.sock:/var/run/docker.sock:ro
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
| `DIUN_PROMETHEUS_PORT` | `8112` | Diun (Update Notifier) web interface port. |

---

## 🔑 First-Run Onboarding Guide

Diun operates autonomously in background to check container updates daily.

- **Upstream Setup Guide:** [https://crazymax.dev/diun/](https://crazymax.dev/diun/)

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

Deploy **Diun (Update Notifier)** with 1-click using the **[NjordDeploy Configurator](https://github.com/HenkVanHoek/njord-deploy)**.
