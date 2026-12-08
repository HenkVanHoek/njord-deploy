# 🏗️ NjordDeploy: Dynacat

[![Curated & Verified](https://img.shields.io/badge/Curated-Verified%20on%20Proxmox%20VE-10b981.svg)](/docs/test-reports/LATEST_RUN.md)
[![Architecture](https://img.shields.io/badge/Arch-ARM64%20%7C%20AMD64-blue.svg)]()
[![Container Engine](https://img.shields.io/badge/Engine-Docker%20%7C%20Rootless%20Podman-orange.svg)]()
[![Data Sovereignty](https://img.shields.io/badge/Data%20Sovereignty-100%25%20Self--Hosted-green.svg)]()
[![Category](https://img.shields.io/badge/Category-Dashboards-purple.svg)]()

> A modern, real-time homelab dashboard and Glance fork featuring WebSockets, dynamic widgets, live feed aggregators, and minimal resource usage.

- **Upstream Project:** [Dynacat](https://github.com/Panonim/dynacat)
- **Source Repository:** [github.com/Panonim/dynacat](https://github.com/Panonim/dynacat)
- **Container Image:** `panonim/dynacat:latest`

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
> Fast Go binary. Real-time WebSocket homelab dashboard.
---

## 🚀 Quick Start (Standalone Docker Compose)

```yaml
services:
  dynacat:
    image: panonim/dynacat:latest
    container_name: njorddeploy-dynacat
    restart: unless-stopped
    ports:
      - "8092:8080"
    volumes:
      - "./data/dynacat/config:/app/config"
      - "./data/dynacat/assets:/app/assets"
      - /etc/localtime:/etc/localtime:ro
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
| `PORT_DYNACAT` | `8092` | Port to access the Dynacat dashboard. |
| `DYNACAT_CONFIG_PATH` | `/opt/njorddeploy/data/dynacat/config` | Host path for Dynacat YAML configuration. |
| `DYNACAT_ASSETS_PATH` | `/opt/njorddeploy/data/dynacat/assets` | Host path for custom dashboard icons and assets. |

---

## 🔑 First-Run Onboarding Guide

Open http://<server-ip>:8092 to view your dashboard. Configure widgets, feeds, and layouts via the web UI or YAML configuration.

- **Upstream Setup Guide:** [https://dynacat.artur.zone](https://dynacat.artur.zone)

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

Deploy **Dynacat** with 1-click using the **[NjordDeploy Configurator](https://github.com/HenkVanHoek/njord-deploy)**.
