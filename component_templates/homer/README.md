# 🏗️ NjordDeploy: Homer

[![Curated & Verified](https://img.shields.io/badge/Curated-Verified%20on%20Proxmox%20VE-10b981.svg)](/docs/test-reports/LATEST_RUN.md)
[![Architecture](https://img.shields.io/badge/Arch-ARM64%20%7C%20AMD64-blue.svg)]()
[![Container Engine](https://img.shields.io/badge/Engine-Docker%20%7C%20Rootless%20Podman-orange.svg)]()
[![Data Sovereignty](https://img.shields.io/badge/Data%20Sovereignty-100%25%20Self--Hosted-green.svg)]()
[![Category](https://img.shields.io/badge/Category-dashboard%20%26%20Homepages-purple.svg)]()

> A lightweight, static application dashboard configured via YAML, designed for fast landing-page access to all your homelab services.

- **Upstream Project:** [Homer](https://github.com/bastienwirtz/homer)
- **Source Repository:** [github.com/homer-dashboard/homer](https://github.com/homer-dashboard/homer)
- **Container Image:** `b4bz/homer`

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
> Tested on Proxmox LXC: docker (26.12.1, 2026-12-08), podman (v26.08.3, 2026-09-14); Proxmox VM: docker (v26.08.3, 2026-09-14), podman (v26.08.3, 2026-09-14).
---

## 🚀 Quick Start (Standalone Docker Compose)

```yaml
services:
  homer:
    container_name: njorddeploy-homer
    image: b4bz/homer:latest
    restart: unless-stopped
    ports:
      - "8085:8080"
    volumes:
      - "data_root/homer/assets:/www/assets"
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
| `` | `8085` | Port for Homer dashboard |

---

## 🔑 First-Run Onboarding Guide

Static homelab dashboard. Edit assets/config.yml to customize links and services.

- **Upstream Setup Guide:** [https://github.com/bastienwirtz/homer](https://github.com/bastienwirtz/homer)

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

Deploy **Homer** with 1-click using the **[NjordDeploy Configurator](https://github.com/HenkVanHoek/njord-deploy)**.
