# 📦 Stack Verification Report: Immich Photo & Kiosk Suite

> **Stack ID:** `immich-stack` | **Status:** ✅ PASSED | **Last Verified:** 2026-09-27 15:04:28

## Overview & Purpose

Sovereign AI-powered photo and video management with Immich, paired with Immich Kiosk for ambient digital photo frame slideshows on smart TVs and tablets.

### Test Environment & Parameters
- **Hypervisor / Platform:** Proxmox VE 8.x
- **Execution Target:** `VM` (DOCKER)
- **Host Bridge / Network:** Isolated Subnet (`10.99.0.x`)
- **Services in Stack:** 2 modular containers

## Stack Services Matrix

| Service / Component | Status | Container | HTTP / Web UI | Log Validation | Details |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Immich** (`immich`) | ✅ Ready | Running | OK | Clean (No errors) | [Inspect](#details-immich) |
| **Immich Kiosk** (`immich-kiosk`) | ✅ Ready | Running | OK | Clean (No errors) | [Inspect](#details-immich-kiosk) |

---

## Detailed Service Inspection & Upstream Guides

Expand each section below to inspect ports, auth protocol, and upstream project links for post-installation configuration.

<details id="details-immich">
<summary>🔍 <b>Component Inspection: Immich (<code>immich</code>)</b></summary>

**Description:** Immich is a high-performance self-hosted photo and video management solution. It consists of multiple services (server, microservices, machine learning, proxy) and requires a PostgreSQL database and Redis for operation. It is recommended to follow a 3-2-1 backup plan for your precious photos and videos. The Immich services are configured to run as root (`user: '0:0'`) to prevent common permission issues with mounted volumes.

#### Upstream Project & Configuration Docs:
- 📖 **Configuration Manual:** [https://immich.app/docs/overview/quick-start](https://immich.app/docs/overview/quick-start)
- 💡 **Post-Install Guide:** *Navigate to the web interface and click 'Getting Started' to create the root administrator account.*

#### Deployment Runtime Parameters:
- **Port Bindings:** `Host/Standard`
- **Web UI Endpoint:** `http://10.99.0.199:2283`
- **Onboarding / Auth Protocol:** `wizard`
- **Volume Mapping:** Isolated Persistent Storage (`/opt/njorddeploy/immich`)

#### Web UI Screenshot:
![Immich Web UI](../../images/test_screenshots/pkg_immich_vm_docker_20260927_150607.png)


```yaml
# NjordDeploy verified configuration preview for immich
service: immich
status: healthy
restart_policy: unless-stopped
```
</details>

<details id="details-immich-kiosk">
<summary>🔍 <b>Component Inspection: Immich Kiosk (<code>immich-kiosk</code>)</b></summary>

**Description:** Immich Kiosk is an ambient digital photo frame and slideshow client designed for smart TVs, tablets, and wall displays powered by your Immich server.

#### Upstream Project & Configuration Docs:
- 🌐 **Official Website / Repo:** [https://github.com/damongolding/immich-kiosk](https://github.com/damongolding/immich-kiosk)
- 📖 **Configuration Manual:** [https://docs.immichkiosk.app/](https://docs.immichkiosk.app/)
- 💡 **Post-Install Guide:** *Generate an API key in Immich (Account Settings -> API Keys) and provide it via KIOSK_IMMICH_API_KEY or in config/config.yaml to start displaying your albums.*

#### Deployment Runtime Parameters:
- **Port Bindings:** `Host/Standard`
- **Web UI Endpoint:** `http://10.99.0.199:2284`
- **Onboarding / Auth Protocol:** `none`
- **Volume Mapping:** Isolated Persistent Storage (`/opt/njorddeploy/immich-kiosk`)

#### Web UI Screenshot:
![Immich Kiosk Web UI](../../images/test_screenshots/pkg_immich-kiosk_vm_docker_20260927_150610.png)


```yaml
# NjordDeploy verified configuration preview for immich-kiosk
service: immich-kiosk
status: healthy
restart_policy: unless-stopped
```
</details>

---

## 🖼️ Verified Web UI Screenshots Gallery

The following live screenshots were automatically captured during the test run:

### Immich (`immich`)
- **Endpoint:** [http://10.99.0.199:2283](http://10.99.0.199:2283)

![Immich Web UI](../../images/test_screenshots/pkg_immich_vm_docker_20260927_150607.png)

### Immich Kiosk (`immich-kiosk`)
- **Endpoint:** [http://10.99.0.199:2284](http://10.99.0.199:2284)

![Immich Kiosk Web UI](../../images/test_screenshots/pkg_immich-kiosk_vm_docker_20260927_150610.png)

---
[⬅️ Back to Master Test Dashboard](../LATEST_RUN.md)
