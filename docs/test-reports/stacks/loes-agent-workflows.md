# 📦 Stack Verification Report: Loes.ai AI Agents & Workflows

> **Stack ID:** `loes-agent-workflows` | **Status:** ✅ PASSED | **Last Verified:** 2026-12-24 20:42:57

## Overview & Purpose

Autonomous sovereign AI agent and workflow automation platform pairing n8n webhooks, MCP triggers, and 1500+ integrations with the Loes.ai (HostYourAI) European LLM cluster via the LiteLLM gateway.

### Test Environment & Parameters
- **Hypervisor / Platform:** Proxmox VE 8.x
- **Execution Target:** `LXC` (PODMAN)
- **Host Bridge / Network:** Isolated Subnet (`10.99.0.x`)
- **Services in Stack:** 2 modular containers

## Stack Services Matrix

| Service / Component | Status | Container | HTTP / Web UI | Log Validation | Details |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **n8n** (`n8n`) | ✅ Ready | Running | OK | Clean (No errors) | [Inspect](#details-n8n) |
| **LiteLLM AI Gateway** (`litellm`) | ✅ Ready | Running | OK | Clean (No errors) | [Inspect](#details-litellm) |

---

## Detailed Service Inspection & Upstream Guides

Expand each section below to inspect ports, auth protocol, and upstream project links for post-installation configuration.

<details id="details-n8n">
<summary>🔍 <b>Component Inspection: n8n (<code>n8n</code>)</b></summary>

**Description:** Fair-code platform to build and deploy AI agents and workflows. Combine a visual canvas with custom code, run it self-hosted, and connect to 1500+ integrations.

#### Upstream Project & Configuration Docs:
- 🌐 **Official Website / Repo:** [https://n8n.io/](https://n8n.io/)
- 📖 **Configuration Manual:** [https://docs.n8n.io/](https://docs.n8n.io/)
- 💡 **Post-Install Guide:** *Open n8n on port 5678 and complete the initial owner setup. To connect AI Agent and LLM nodes to Loes.ai via LiteLLM, create one 'OpenAI API' credential with Base URL http://litellm:4000/v1 and API Key = your LITELLM_MASTER_KEY (default model: loes).*

#### Deployment Runtime Parameters:
- **Port Bindings:** `Host/Standard`
- **Web UI Endpoint:** `http://10.99.0.138:5678`
- **Onboarding / Auth Protocol:** `wizard`
- **Volume Mapping:** Isolated Persistent Storage (`/opt/njorddeploy/n8n`)

```yaml
# NjordDeploy verified configuration preview for n8n
service: n8n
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
