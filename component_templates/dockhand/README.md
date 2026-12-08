# 🏗️ NjordDeploy: Dockhand

[![Curated & Verified](https://img.shields.io/badge/Curated-Verified%20on%20Proxmox%20VE-10b981.svg)](/docs/test-reports/LATEST_RUN.md)
[![Architecture](https://img.shields.io/badge/Arch-ARM64%20%7C%20AMD64-blue.svg)]()
[![Container Engine](https://img.shields.io/badge/Engine-Docker%20%7C%20Rootless%20Podman-orange.svg)]()
[![Data Sovereignty](https://img.shields.io/badge/Data%20Sovereignty-100%25%20Self--Hosted-green.svg)]()
[![Category](https://img.shields.io/badge/Category-System%20Tools-purple.svg)]()

> Modern, lightweight self-hosted Docker management UI and Compose stack orchestrator (open-source BSL 1.1 alternative to Portainer) with real-time container monitoring, visual Compose editor, Git deployments, interactive shell/logs, vulnerability scanning, and built-in OIDC/SSO.

- **Upstream Project:** [Dockhand](https://dockhand.pro/)
- **Source Repository:** [github.com/Finsys/dockhand](https://github.com/Finsys/dockhand)
- **Container Image:** `fnsys/dockhand`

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
  - **RAM Profile:** Low
  - **CPU Profile:** Low
  - **Storage:** Persistent
> **Platform Verification Notes:**
> Tested on Proxmox LXC: docker (latest, 2026-12-08).
---

## 🚀 Quick Start (Standalone Docker Compose)

```yaml
services:
  dockhand:
    image: "fnsys/dockhand:latest"
    container_name: njorddeploy-dockhand
    restart: unless-stopped
    ports:
      - "8124:3000"
    volumes:
      - "/var/run/docker.sock:/var/run/docker.sock"
      - "./data/dockhand/data:/app/data"
    environment:
      - "DATA_DIR=/app/data"
      - "PORT=3000"
      - "TZ=Etc/UTC"
    healthcheck:
      test: ["CMD", "curl", "-fs", "--max-time", "5", "http://localhost:3000/"]
      interval: 30s
      timeout: 10s
      start_period: 15s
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
| `DOCKHAND_WEB_PORT` | `8124` | Port for the Dockhand web interface. |
| `TZ` | `Etc/UTC` | Timezone for the Dockhand container (e.g., Europe/Amsterdam, Europe/Berlin, America/New_York). |

---

## 🔑 First-Run Onboarding Guide

Open the Dockhand web UI. Authentication is disabled on first launch - navigate to Settings > Authentication to create an admin account and enable local or OIDC/SSO login protection.

- **Upstream Setup Guide:** [https://dockhand.pro/manual](https://dockhand.pro/manual)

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

Deploy **Dockhand** with 1-click using the **[NjordDeploy Configurator](https://github.com/HenkVanHoek/njord-deploy)**.
