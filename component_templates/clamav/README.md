# 🏗️ NjordDeploy: ClamAV Antivirus Daemon

[![Curated & Verified](https://img.shields.io/badge/Curated-Verified%20on%20Proxmox%20VE-10b981.svg)](/docs/test-reports/LATEST_RUN.md)
[![Architecture](https://img.shields.io/badge/Arch-ARM64%20%7C%20AMD64-blue.svg)]()
[![Container Engine](https://img.shields.io/badge/Engine-Docker%20%7C%20Rootless%20Podman-orange.svg)]()
[![Data Sovereignty](https://img.shields.io/badge/Data%20Sovereignty-100%25%20Self--Hosted-green.svg)]()
[![Category](https://img.shields.io/badge/Category-Security-purple.svg)]()

> Open-source antivirus engine and daemon for real-time malware and attachment scanning over TCP socket.

- **Upstream Project:** [ClamAV Antivirus Daemon](https://github.com/Cisco-Talos/clamav)
- **Source Repository:** [github.com/Cisco-Talos/clamav](https://github.com/Cisco-Talos/clamav)
- **Container Image:** `clamav/clamav:latest`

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
  - **CPU Profile:** Low
  - **Storage:** Persistent

---

## 🚀 Quick Start (Standalone Docker Compose)

```yaml
services:
  clamav:
    image: clamav/clamav:latest
    container_name: clamav
    restart: unless-stopped
    environment:
      CLAMAV_NO_FRESHCLAMD: "false"
      TZ: "Europe/Amsterdam"
    volumes:
      - "./data/clamav:/var/lib/clamav"
    expose:
      - 3310
    networks:
      - njorddeploy_net
      - nextcloud-internal

networks:
  njorddeploy_net:
  nextcloud-internal:
    name: nextcloud-internal
```

Start the service:
```bash
docker compose up -d
```

---

## ⚙️ Configuration & Environment Variables

| Variable | Default Value | Description |
|---|---|---|
| `CLAMAV_DATA_PATH` | `/opt/njorddeploy/data/clamav` | Host directory for persistent ClamAV virus signatures database |

---

## 🔑 First-Run Onboarding Guide

Background daemon listening on internal TCP port 3310 for Nextcloud Antivirus app (files_antivirus). Minimum recommended RAM: 2GB for ClamAV signature database in memory.

- **Upstream Setup Guide:** [https://github.com/Cisco-Talos/clamav](https://github.com/Cisco-Talos/clamav)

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

Deploy **ClamAV Antivirus Daemon** with 1-click using the **[NjordDeploy Configurator](https://github.com/HenkVanHoek/njord-deploy)**.
