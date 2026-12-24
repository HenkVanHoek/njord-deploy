# 📦 Stack Verification Report: Loes.ai Sovereign AI Studio

> **Stack ID:** `loes-ai-studio` | **Status:** ✅ PASSED | **Last Verified:** 2026-10-20 19:26:17

## Overview & Purpose

Turnkey GDPR-compliant sovereign AI studio connecting Open WebUI and Speaches local voice transcription directly to the Loes.ai (HostYourAI) European sovereign LLM cluster.

### Test Environment & Parameters
- **Hypervisor / Platform:** Proxmox VE 8.x
- **Execution Target:** `VM` (PODMAN)
- **Host Bridge / Network:** Isolated Subnet (`10.99.0.x`)
- **Services in Stack:** 3 modular containers

## Stack Services Matrix

| Service / Component | Status | Container | HTTP / Web UI | Log Validation | Details |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Open WebUI** (`open-webui`) | ✅ Ready | Running | OK | Clean (No errors) | [Inspect](#details-open-webui) |
| **LiteLLM AI Gateway** (`litellm`) | ✅ Ready | Running | OK | Clean (No errors) | [Inspect](#details-litellm) |
| **Speaches Speech-to-Text & Audio** (`speaches`) | ✅ Ready | Running | OK | Clean (No errors) | [Inspect](#details-speaches) |

---

## Detailed Service Inspection & Upstream Guides

Expand each section below to inspect ports, auth protocol, and upstream project links for post-installation configuration.

<details id="details-open-webui">
<summary>🔍 <b>Component Inspection: Open WebUI (<code>open-webui</code>)</b></summary>

**Description:** Open WebUI is an extensible, feature-rich, and user-friendly web interface for AI models and LLMs, supporting Ollama and OpenAI-compatible APIs with chat, voice, and RAG capabilities.

#### Upstream Project & Configuration Docs:
- 🌐 **Official Website / Repo:** [https://openwebui.com/](https://openwebui.com/)
- 💡 **Post-Install Guide:** *Open Open WebUI web UI and complete the initial onboarding setup.*

#### Deployment Runtime Parameters:
- **Port Bindings:** `Host/Standard`
- **Web UI Endpoint:** `http://10.99.0.135:3000`
- **Onboarding / Auth Protocol:** `wizard`
- **Volume Mapping:** Isolated Persistent Storage (`/opt/njorddeploy/open-webui`)

```yaml
# NjordDeploy verified configuration preview for open-webui
service: open-webui
status: healthy
restart_policy: unless-stopped
```
</details>

<details id="details-litellm">
<summary>🔍 <b>Component Inspection: LiteLLM AI Gateway (<code>litellm</code>)</b></summary>

**Description:** LiteLLM is an AI gateway and LLM proxy that unifies access to 100+ Large Language Models (OpenAI, Gemini, Anthropic, Ollama, Azure, Bedrock, HostYourAI) behind a single OpenAI-compatible API format.

#### Upstream Project & Configuration Docs:
- 🌐 **Official Website / Repo:** [https://github.com/BerriAI/litellm](https://github.com/BerriAI/litellm)
- 💡 **Post-Install Guide:** *Open LiteLLM AI Gateway web UI and complete the initial onboarding setup.*

#### Deployment Runtime Parameters:
- **Port Bindings:** `Host/Standard`
- **Web UI Endpoint:** `http://10.99.0.135:4000`
- **Onboarding / Auth Protocol:** `wizard`
- **Volume Mapping:** Isolated Persistent Storage (`/opt/njorddeploy/litellm`)

```yaml
# NjordDeploy verified configuration preview for litellm
service: litellm
status: healthy
restart_policy: unless-stopped
```
</details>

<details id="details-speaches">
<summary>🔍 <b>Component Inspection: Speaches Speech-to-Text & Audio (<code>speaches</code>)</b></summary>

**Description:** Speaches is an open-source, OpenAI-compatible Speech-to-Text (faster-whisper) and Text-to-Speech (Kokoro/Piper) server supporting GPU acceleration.

#### Upstream Project & Configuration Docs:
- 🌐 **Official Website / Repo:** [https://github.com/speaches-ai/speaches](https://github.com/speaches-ai/speaches)
- 💡 **Post-Install Guide:** *Speaches REST API and OpenAPI docs are available at /docs. Configure Open WebUI audio transcription settings to point to http://speaches:8000/v1.*

#### Deployment Runtime Parameters:
- **Port Bindings:** `Host/Standard`
- **Web UI Endpoint:** `http://10.99.0.135:8008`
- **Onboarding / Auth Protocol:** `none`
- **Volume Mapping:** Isolated Persistent Storage (`/opt/njorddeploy/speaches`)

```yaml
# NjordDeploy verified configuration preview for speaches
service: speaches
status: healthy
restart_policy: unless-stopped
```
</details>

---
[⬅️ Back to Master Test Dashboard](../LATEST_RUN.md)
