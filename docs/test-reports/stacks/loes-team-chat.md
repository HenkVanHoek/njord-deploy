# 📦 Stack Verification Report: Loes.ai Team & MCP Workspace

> **Stack ID:** `loes-team-chat` | **Status:** ✅ PASSED | **Last Verified:** 2026-12-24 21:05:37

## Overview & Purpose

Multi-user sovereign AI team chat workspace with roles, presets, and MCP support, pre-wired from LibreChat directly to the Loes.ai (HostYourAI) European LLM cluster via the LiteLLM gateway.

### Test Environment & Parameters
- **Hypervisor / Platform:** Proxmox VE 8.x
- **Execution Target:** `LXC` (PODMAN)
- **Host Bridge / Network:** Isolated Subnet (`10.99.0.x`)
- **Services in Stack:** 2 modular containers

## Stack Services Matrix

| Service / Component | Status | Container | HTTP / Web UI | Log Validation | Details |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **LibreChat** (`librechat`) | ✅ Ready | Running | OK | Clean (No errors) | [Inspect](#details-librechat) |
| **LiteLLM AI Gateway** (`litellm`) | ✅ Ready | Running | OK | Clean (No errors) | [Inspect](#details-litellm) |

---

## Detailed Service Inspection & Upstream Guides

Expand each section below to inspect ports, auth protocol, and upstream project links for post-installation configuration.

<details id="details-librechat">
<summary>🔍 <b>Component Inspection: LibreChat (<code>librechat</code>)</b></summary>

**Description:** LibreChat is a self-hosted AI chat platform that unifies all major AI providers in a single, privacy-focused interface. It features AI Agents, Code Interpreter, custom actions, conversation search, and enterprise-ready multi-user authentication. The service runs as root (user: 0:0) to manage volume permissions.

#### Upstream Project & Configuration Docs:
- 📖 **Configuration Manual:** [https://www.librechat.ai/docs](https://www.librechat.ai/docs)
- 💡 **Post-Install Guide:** *Open LibreChat on port 3080 and register the first administrator account. When deployed with LiteLLM (e.g. Loes.ai Team & MCP Workspace), select the pre-configured 'Loes.ai (LiteLLM)' endpoint in the model picker (models: loes, loes-large-eu-eurollm-22b-2512).*

#### Deployment Runtime Parameters:
- **Port Bindings:** `Host/Standard`
- **Web UI Endpoint:** `http://10.99.0.138:3080`
- **Onboarding / Auth Protocol:** `wizard`
- **Volume Mapping:** Isolated Persistent Storage (`/opt/njorddeploy/librechat`)

```yaml
# NjordDeploy verified configuration preview for librechat
service: librechat
status: healthy
restart_policy: unless-stopped
```
</details>

<details id="details-litellm">
<summary>🔍 <b>Component Inspection: LiteLLM AI Gateway (<code>litellm</code>)</b></summary>

**Description:** LiteLLM is an AI gateway and LLM proxy that unifies access to 100+ Large Language Models (OpenAI, Gemini, Anthropic, Ollama, Azure, Bedrock, HostYourAI) behind a single OpenAI-compatible API format.

#### Upstream Project & Configuration Docs:
- 🌐 **Official Website / Repo:** [https://github.com/BerriAI/litellm](https://github.com/BerriAI/litellm)
- 📖 **Configuration Manual:** [https://docs.litellm.ai/](https://docs.litellm.ai/)
- 💡 **Post-Install Guide:** *Open LiteLLM AI Gateway on port 4000 (API Key = LITELLM_MASTER_KEY) to manage keys, budgets, and EU Sovereign models (loes -> loes-large-eu-eurollm-22b-2512). Connect local IDE/coding clients (hyai, OpenCode, Cline, Roo Code, Continue, Aider) with: OPENAI_API_BASE=http://<target-ip>:4000/v1, OPENAI_API_KEY=<LITELLM_MASTER_KEY>, model=loes.*

#### Deployment Runtime Parameters:
- **Port Bindings:** `Host/Standard`
- **Web UI Endpoint:** `http://10.99.0.138:4000`
- **Onboarding / Auth Protocol:** `wizard`
- **Volume Mapping:** Isolated Persistent Storage (`/opt/njorddeploy/litellm`)

```yaml
# NjordDeploy verified configuration preview for litellm
service: litellm
status: healthy
restart_policy: unless-stopped
```
</details>

---
[⬅️ Back to Master Test Dashboard](../LATEST_RUN.md)
