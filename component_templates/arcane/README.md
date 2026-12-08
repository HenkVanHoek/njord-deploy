# 🏗️ NjordDeploy: Arcane

[![Curated & Verified](https://img.shields.io/badge/Curated-Verified%20on%20Proxmox%20VE-10b981.svg)](/docs/test-reports/LATEST_RUN.md)
[![Architecture](https://img.shields.io/badge/Arch-ARM64%20%7C%20AMD64-blue.svg)]()
[![Container Engine](https://img.shields.io/badge/Engine-Docker%20%7C%20Rootless%20Podman-orange.svg)]()
[![Data Sovereignty](https://img.shields.io/badge/Data%20Sovereignty-100%25%20Self--Hosted-green.svg)]()
[![Category](https://img.shields.io/badge/Category-System%20Tools-purple.svg)]()

> Modern, open-source (BSD-3-Clause) self-hosted Docker management UI built with Go and SvelteKit. Manage containers, images, volumes, networks, Compose projects, scheduled updates, and remote agent environments.

- **Upstream Project:** [Arcane](https://getarcane.app/)
- **Source Repository:** [github.com/getarcaneapp/arcane](https://github.com/getarcaneapp/arcane)
- **Container Image:** `getarcaneapp/manager`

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
> Tested on Proxmox LXC: docker (v3.2.1, 2026-12-08).
---

## 🚀 Quick Start (Standalone Docker Compose)

```yaml
services:
  arcane:
    image: "getarcaneapp/manager:latest"
    container_name: njorddeploy-arcane
    restart: unless-stopped
    stop_grace_period: 15s
    ports:
      - "3552:3552"
    volumes:

      - "/var/run/docker.sock:/var/run/docker.sock"

      - "./data/arcane/data:/app/data"
      - "./data/arcane/projects:/opt/arcane/projects"
    environment:
      - "ARCANE_ENVIRONMENT=production"
      - "ARCANE_PORT=3552"
      - "ARCANE_ENCRYPTION_KEY=ChangeMe_Arcane_Encryption_Key_2026!"
      - "ARCANE_DEFAULT_ADMIN_USERNAME=arcane"
      - "ARCANE_DEFAULT_ADMIN_PASSWORD=ChangeMe_Arcane_Admin_2026"
      - "ARCANE_PROJECTS_DIRECTORY=/opt/arcane/projects"

      - "TZ=Etc/UTC"

    healthcheck:
      test: ["CMD", "./arcane", "health", "--timeout", "2s"]
      interval: 15s
      timeout: 5s
      retries: 5
      start_period: 15s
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
| `ARCANE_WEB_PORT` | `3552` | Port for the Arcane web interface. |
| `ARCANE_ENCRYPTION_KEY` | `ChangeMe_Arcane_Encryption_Key_2026!` | Passphrase (minimum 32 characters) used by Arcane to encrypt sensitive configuration and credentials. |
| `ARCANE_ADMIN_PASSWORD` | `ChangeMe_Arcane_Admin_2026` | Initial administrator password seeded for the default arcane user on first boot. |
| `TZ` | `Etc/UTC` | Timezone for the Arcane container and scheduled tasks (e.g., Europe/Amsterdam, Europe/Berlin, America/New_York). |

---

## 🔑 First-Run Onboarding Guide

Open the Arcane web UI and sign in with username 'arcane' and your configured ARCANE_ADMIN_PASSWORD. Change the default admin password and ARCANE_ENCRYPTION_KEY before exposing the service on a network.

- **Default Username / Role:** `arcane`
- **Upstream Setup Guide:** [https://getarcane.app](https://getarcane.app)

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

Deploy **Arcane** with 1-click using the **[NjordDeploy Configurator](https://github.com/HenkVanHoek/njord-deploy)**.
