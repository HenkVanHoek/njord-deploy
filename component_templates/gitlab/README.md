# 🏗️ NjordDeploy: GitLab

[![Curated & Verified](https://img.shields.io/badge/Curated-Verified%20on%20Proxmox%20VE-10b981.svg)](/docs/test-reports/LATEST_RUN.md)
[![Architecture](https://img.shields.io/badge/Arch-ARM64%20%7C%20AMD64-blue.svg)]()
[![Container Engine](https://img.shields.io/badge/Engine-Docker%20%7C%20Rootless%20Podman-orange.svg)]()
[![Data Sovereignty](https://img.shields.io/badge/Data%20Sovereignty-100%25%20Self--Hosted-green.svg)]()
[![Category](https://img.shields.io/badge/Category-Developer-purple.svg)]()

> A complete DevOps platform for project planning, source code management, CI/CD, and monitoring.

- **Upstream Project:** [GitLab](https://about.gitlab.com/)
- **Source Repository:** [github.com/gitlab/gitlab-ce](https://github.com/gitlab/gitlab-ce)
- **Container Image:** `gitlab/gitlab-ce`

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
> Tested on Proxmox LXC: docker (24.04, 2026-09-18), podman (24.04, 2026-09-14); Proxmox VM: docker (24.04, 2026-09-14), podman (24.04, 2026-09-14).
---

## 🚀 Quick Start (Standalone Docker Compose)

```yaml
services:
  gitlab:
    image: 'gitlab/gitlab-ce:latest' # 'ce' stands for Community Edition, the free version.
    container_name: njorddeploy-gitlab
    restart: unless-stopped
    hostname: 'gitlab.local' # GitLab needs a hostname to configure itself correctly.
    environment:
      GITLAB_OMNIBUS_CONFIG: "from_file('/etc/gitlab/gitlab.rb')"
    ports:
      - "10080:80"   # Web UI (HTTP)
      - "10443:443" # Web UI (HTTPS)
      - "10022:22"   # Git over SSH
    volumes:
      - 'data_root/gitlab/config/gitlab.rb:/etc/gitlab/gitlab.rb'
      - 'data_root/gitlab/config:/etc/gitlab'
      - 'data_root/gitlab/logs:/var/log/gitlab'
      - 'data_root/gitlab/data:/var/opt/gitlab'
    shm_size: '256m' # Recommended to prevent issues with the built-in PostgreSQL.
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
| `` | `10080` | HTTP port to access the GitLab web interface. |
| `` | `10443` | HTTPS port to access the GitLab web interface. |
| `` | `10022` | SSH port for Git over SSH. |

---

## 🔑 First-Run Onboarding Guide

Open GitLab web UI and complete the initial onboarding setup.

- **Upstream Setup Guide:** [https://about.gitlab.com/](https://about.gitlab.com/)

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

Deploy **GitLab** with 1-click using the **[NjordDeploy Configurator](https://github.com/HenkVanHoek/njord-deploy)**.
