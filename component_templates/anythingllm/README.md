# 🏗️ NjordDeploy: AnythingLLM

[![Curated & Verified](https://img.shields.io/badge/Curated-Verified%20on%20Proxmox%20VE-10b981.svg)](/docs/test-reports/LATEST_RUN.md)
[![Architecture](https://img.shields.io/badge/Arch-ARM64%20%7C%20AMD64-blue.svg)]()
[![Container Engine](https://img.shields.io/badge/Engine-Docker%20%7C%20Rootless%20Podman-orange.svg)]()
[![Data Sovereignty](https://img.shields.io/badge/Data%20Sovereignty-100%25%20Self--Hosted-green.svg)]()
[![Category](https://img.shields.io/badge/Category-AI%20%26%20LLM%20Services-purple.svg)]()

> AnythingLLM is a full-stack private document, PDF, and codebase RAG workspace featuring a built-in local vector database and native CPU embeddings, auto-wired to LiteLLM and Loes.ai sovereign European models.

- **Upstream Project:** [AnythingLLM](https://anythingllm.com/)
- **Source Repository:** [github.com/Mintplex-Labs/anything-llm](https://github.com/Mintplex-Labs/anything-llm)
- **Container Image:** `mintplexlabs/anythingllm`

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
> Tested on Proxmox LXC: docker (master, 2026-12-24), podman (master, 2026-12-24); Proxmox VM: docker (master, 2026-12-24), podman (master, 2026-12-24).
---

## 🚀 Quick Start (Standalone Docker Compose)

```yaml
services:
  anythingllm:
    container_name: njorddeploy-anythingllm
    image: "mintplexlabs/anythingllm:latest"
    user: "0:0"
    ports:
      - "3001:3001"
    volumes:
      - "./data/anythingllm/storage:/app/server/storage"
    environment:
      - "STORAGE_DIR=/app/server/storage"
      - "JWT_SECRET=njorddeploy-anythingllm-jwt-secret-change-me-2026"
      - "EMBEDDING_ENGINE=native"
      - "EMBEDDING_MODEL_PREF=Xenova/all-MiniLM-L6-v2"

    healthcheck:
      test: ["CMD-SHELL", "curl -fsS http://localhost:3001/api/ping || exit 1"]
      interval: 30s
      timeout: 10s
      retries: 5
      start_period: 45s
    networks:
      - njorddeploy_net
    restart: unless-stopped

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
| `ANYTHINGLLM_WEB_PORT` | `3001` | Port for the AnythingLLM web interface. |
| `ANYTHINGLLM_JWT_SECRET` | `njorddeploy-anythingllm-jwt-secret-change-me-2026` | Secret key (minimum 12 characters) for signing AnythingLLM session JWT tokens. |
| `ANYTHINGLLM_DEFAULT_MODEL` | `loes` | Default LLM model alias sent to LiteLLM (e.g. loes or loes-large-eu-eurollm-22b-2512). |
| `ANYTHINGLLM_TOKEN_LIMIT` | `32768` | Context window token limit advertised to AnythingLLM for the configured LLM. |

---

## 🔑 First-Run Onboarding Guide

Open AnythingLLM on port 3001 and complete the initial onboarding wizard. When deployed in the Loes.ai Document & Knowledge RAG stack, the Generic OpenAI LLM provider is pre-wired to http://litellm:4000/v1 (model: loes) with local native CPU embeddings (Xenova/all-MiniLM-L6-v2) ready for PDF, DOCX, Markdown, and codebase uploads.

- **Upstream Setup Guide:** [https://docs.anythingllm.com/](https://docs.anythingllm.com/)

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

Deploy **AnythingLLM** with 1-click using the **[NjordDeploy Configurator](https://github.com/HenkVanHoek/njord-deploy)**.
