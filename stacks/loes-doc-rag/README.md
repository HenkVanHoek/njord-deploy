# 📦 NjordDeploy Turnkey Stack: Loes.ai Document & Knowledge RAG

[![Bundle](https://img.shields.io/badge/Bundle-European%20Sovereign%20AI-purple.svg)]()
[![Curated & Verified](https://img.shields.io/badge/Curated%20Stack-Verified%20on%20Proxmox-10b981.svg)](../../docs/test-reports/stacks/loes-doc-rag.md)
[![Architecture](https://img.shields.io/badge/Arch-ARM64%20%7C%20AMD64-blue.svg)]()
[![Container Engine](https://img.shields.io/badge/Engine-Docker%20%7C%20Rootless%20Podman-orange.svg)]()
[![Privacy](https://img.shields.io/badge/GDPR-100%25%20Sovereign-green.svg)]()

> Private document, PDF, and codebase RAG workstation combining AnythingLLM's built-in local vector database and CPU embedder with the Loes.ai (HostYourAI) European sovereign LLM cluster via LiteLLM.

---

## 🧩 Included Components

| Component | Category | Description | Upstream |
|---|---|---|---|
| [`anythingllm`](../../component_templates/anythingllm/README.md) | AI & LLM Services | AnythingLLM is a full-stack private document, PDF, and codebase RAG workspace featuring a built-in local vector datab... | [AnythingLLM](https://anythingllm.com/) |
| [`litellm`](../../component_templates/litellm/README.md) | AI & LLM Services | LiteLLM is an AI gateway and LLM proxy that unifies access to 100+ Large Language Models (OpenAI, Gemini, Anthropic, ... | [LiteLLM AI Gateway](https://github.com/BerriAI/litellm) |

---

## 🏗️ Architecture & Topology

```mermaid
flowchart TD
    subgraph Stack ["Loes.ai Document & Knowledge RAG"]
        anythingllm["AnythingLLM"]
        litellm["LiteLLM AI Gateway"]
    end
```

---

## ✨ Why this Stack?

- **Zero-Configuration Orchestration:** Every component in this turnkey
  stack is pre-configured to communicate across an isolated internal network.
- **Enterprise-Grade Data Sovereignty:** 100% on-premises deployment
  eliminating dependence on proprietary SaaS ecosystems.
- **Automated Hypervisor Validation:** Every release of this package is
  automatically deployed, health-checked, and validated across 4 Proxmox VE
  matrix quadrants.

---

## 🧪 Curated Stack & Verification Report

This turnkey package is verified across 4 hypervisor quadrants (LXC Docker, LXC Podman, VM Docker, VM Podman).
View the full automated execution report in [docs/test-reports/stacks/loes-doc-rag.md](../../docs/test-reports/stacks/loes-doc-rag.md).

---

## 📦 Deploy with NjordDeploy (Recommended)

Deploy the entire **Loes.ai Document & Knowledge RAG** bundle with automated secrets generation, reverse proxy configuration, and persistent volume provisioning using the **[NjordDeploy Configurator](https://github.com/HenkVanHoek/njord-deploy)**.
