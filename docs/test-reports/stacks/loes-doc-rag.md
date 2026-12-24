# 📦 Stack Verification Report: Loes.ai Document & Knowledge RAG

> **Stack ID:** `loes-doc-rag` | **Status:** ✅ PASSED | **Last Verified:** 2026-12-24 20:59:09

## Overview & Purpose

Private document, PDF, and codebase RAG workstation combining AnythingLLM's built-in local vector database and CPU embedder with the Loes.ai (HostYourAI) European sovereign LLM cluster via LiteLLM.

### Test Environment & Parameters
- **Hypervisor / Platform:** Proxmox VE 8.x
- **Execution Target:** `LXC` (PODMAN)
- **Host Bridge / Network:** Isolated Subnet (`10.99.0.x`)
- **Services in Stack:** 2 modular containers

## Stack Services Matrix

| Service / Component | Status | Container | HTTP / Web UI | Log Validation | Details |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **AnythingLLM** (`anythingllm`) | ✅ Ready | Running | OK | Clean (No errors) | [Inspect](#details-anythingllm) |
| **LiteLLM AI Gateway** (`litellm`) | ✅ Ready | Running | OK | Clean (No errors) | [Inspect](#details-litellm) |

---

## Detailed Service Inspection & Upstream Guides

Expand each section below to inspect ports, auth protocol, and upstream project links for post-installation configuration.

<details id="details-anythingllm">
<summary>🔍 <b>Component Inspection: AnythingLLM (<code>anythingllm</code>)</b></summary>

**Description:** AnythingLLM is a full-stack private document, PDF, and codebase RAG workspace featuring a built-in local vector database and native CPU embeddings, auto-wired to LiteLLM and Loes.ai sovereign European models.

#### Upstream Project & Configuration Docs:
- 🌐 **Official Website / Repo:** [https://anythingllm.com/](https://anythingllm.com/)
- 📖 **Configuration Manual:** [https://docs.anythingllm.com/](https://docs.anythingllm.com/)
- 💡 **Post-Install Guide:** *Open AnythingLLM on port 3001 and complete the initial onboarding wizard. When deployed in the Loes.ai Document & Knowledge RAG stack, the Generic OpenAI LLM provider is pre-wired to http://litellm:4000/v1 (model: loes) with local native CPU embeddings (Xenova/all-MiniLM-L6-v2) ready for PDF, DOCX, Markdown, and codebase uploads.*

#### Deployment Runtime Parameters:
- **Port Bindings:** `Host/Standard`
- **Web UI Endpoint:** `http://10.99.0.138:3001`
- **Onboarding / Auth Protocol:** `wizard`
- **Volume Mapping:** Isolated Persistent Storage (`/opt/njorddeploy/anythingllm`)

```yaml
# NjordDeploy verified configuration preview for anythingllm
service: anythingllm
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
