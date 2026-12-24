# Proxmox Automated Package Testing Report

**Run Timestamp:** 2026-12-24 21:12:30
**Total Packages Tested:** 15 | **Passed:** 15 | **Failed:** 0

## Packages Summary Table

| Package ID             | Package Name                     | Target | Engine | VM ID | IP Address      | Deployment | Status     |
|:-----------------------|:---------------------------------|:-------|:-------|:------|:----------------|:-----------|:-----------|
| `immich-stack`         | Immich Photo & Kiosk Suite       | VM     | DOCKER | 107   | 10.99.0.199     | success    | **✅ PASS** |
| `open-webui-ollama`    | Open WebUI & Ollama AI Studio    | LXC    | DOCKER | 107   | 192.168.178.199 | success    | **✅ PASS** |
| `open-webui-ollama`    | Open WebUI & Ollama AI Studio    | LXC    | PODMAN | 107   | 192.168.178.199 | success    | **✅ PASS** |
| `open-webui-ollama`    | Open WebUI & Ollama AI Studio    | VM     | DOCKER | 107   | 192.168.178.199 | success    | **✅ PASS** |
| `open-webui-ollama`    | Open WebUI & Ollama AI Studio    | VM     | PODMAN | 107   | 192.168.178.199 | success    | **✅ PASS** |
| `loes-ai-studio`       | Loes.ai Sovereign AI Studio      | LXC    | DOCKER | 109   | 192.168.178.136 | success    | **✅ PASS** |
| `loes-ai-studio`       | Loes.ai Sovereign AI Studio      | LXC    | PODMAN | 109   | 192.168.178.138 | success    | **✅ PASS** |
| `loes-ai-studio`       | Loes.ai Sovereign AI Studio      | VM     | DOCKER | 107   | 192.168.178.151 | success    | **✅ PASS** |
| `loes-ai-studio`       | Loes.ai Sovereign AI Studio      | VM     | PODMAN | 107   | 192.168.178.135 | success    | **✅ PASS** |
| `loes-agent-workflows` | Loes.ai AI Agents & Workflows    | LXC    | DOCKER | 109   | 192.168.178.136 | success    | **✅ PASS** |
| `loes-doc-rag`         | Loes.ai Document & Knowledge RAG | LXC    | DOCKER | 109   | 192.168.178.136 | success    | **✅ PASS** |
| `loes-team-chat`       | Loes.ai Team & MCP Workspace     | LXC    | DOCKER | 109   | 192.168.178.136 | success    | **✅ PASS** |
| `loes-agent-workflows` | Loes.ai AI Agents & Workflows    | LXC    | PODMAN | 109   | 192.168.178.138 | success    | **✅ PASS** |
| `loes-doc-rag`         | Loes.ai Document & Knowledge RAG | LXC    | PODMAN | 109   | 192.168.178.138 | success    | **✅ PASS** |
| `loes-team-chat`       | Loes.ai Team & MCP Workspace     | LXC    | PODMAN | 109   | 192.168.178.138 | success    | **✅ PASS** |

## Detailed Components Verification Status

### Package: `immich-stack` (Immich Photo & Kiosk Suite)
- **Target:** VM | **Engine:** DOCKER
- **VMID:** 107
- **IP:** 10.99.0.199
- **Deployment:** success
- **Overall Status:** ✅ PASS

#### Component Health Status:

| Component ID   | Container Running | HTTP UI Port | Log Error (Traceback/Fatal) | Version | Status |
|:---------------|:------------------|:-------------|:----------------------------|:--------|:-------|
| `immich`       | Running           | OK           | None                        | unknown | ✅ OK   |
| `immich-kiosk` | Running           | OK           | None                        | unknown | ✅ OK   |

#### Web UI Screenshots:

##### Component: `immich`
- **Endpoint:** [http://10.99.0.199:2283](http://10.99.0.199:2283)

![immich Web UI](images/test_screenshots/pkg_immich_vm_docker_20260927_150607.png)

##### Component: `immich-kiosk`
- **Endpoint:** [http://10.99.0.199:2284](http://10.99.0.199:2284)

![immich-kiosk Web UI](images/test_screenshots/pkg_immich-kiosk_vm_docker_20260927_150610.png)


#### 🔑 First-Run Credentials & Onboarding Verification:

| Component ID   | Auth Type | Extracted Setup Key / Token | Status    |
|:---------------|:----------|:----------------------------|:----------|
| `immich`       | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |
| `immich-kiosk` | `none`    | —                           | ℹ️ NONE   |


---

### Package: `open-webui-ollama` (Open WebUI & Ollama AI Studio)
- **Target:** LXC | **Engine:** DOCKER
- **VMID:** 107
- **IP:** 192.168.178.199
- **Deployment:** success
- **Overall Status:** ✅ PASS

#### Component Health Status:

| Component ID | Container Running | HTTP UI Port | Log Error (Traceback/Fatal) | Version | Status |
|:-------------|:------------------|:-------------|:----------------------------|:--------|:-------|
| `ollama`     | Running           | N/A          | None                        | unknown | ✅ OK   |
| `open-webui` | Running           | OK           | None                        | unknown | ✅ OK   |
| `litellm`    | Running           | OK           | None                        | unknown | ✅ OK   |
| `speaches`   | Running           | OK           | None                        | unknown | ✅ OK   |

#### 🔑 First-Run Credentials & Onboarding Verification:

| Component ID | Auth Type | Extracted Setup Key / Token | Status    |
|:-------------|:----------|:----------------------------|:----------|
| `ollama`     | `none`    | —                           | ℹ️ NONE   |
| `open-webui` | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |
| `litellm`    | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |
| `speaches`   | `none`    | —                           | ℹ️ NONE   |


---

### Package: `open-webui-ollama` (Open WebUI & Ollama AI Studio)
- **Target:** LXC | **Engine:** PODMAN
- **VMID:** 107
- **IP:** 192.168.178.199
- **Deployment:** success
- **Overall Status:** ✅ PASS

#### Component Health Status:

| Component ID | Container Running | HTTP UI Port | Log Error (Traceback/Fatal) | Version | Status |
|:-------------|:------------------|:-------------|:----------------------------|:--------|:-------|
| `ollama`     | Running           | N/A          | None                        | unknown | ✅ OK   |
| `open-webui` | Running           | OK           | None                        | unknown | ✅ OK   |
| `litellm`    | Running           | OK           | None                        | unknown | ✅ OK   |
| `speaches`   | Running           | OK           | None                        | unknown | ✅ OK   |

#### 🔑 First-Run Credentials & Onboarding Verification:

| Component ID | Auth Type | Extracted Setup Key / Token | Status    |
|:-------------|:----------|:----------------------------|:----------|
| `ollama`     | `none`    | —                           | ℹ️ NONE   |
| `open-webui` | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |
| `litellm`    | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |
| `speaches`   | `none`    | —                           | ℹ️ NONE   |


---

### Package: `open-webui-ollama` (Open WebUI & Ollama AI Studio)
- **Target:** VM | **Engine:** DOCKER
- **VMID:** 107
- **IP:** 192.168.178.199
- **Deployment:** success
- **Overall Status:** ✅ PASS

#### Component Health Status:

| Component ID | Container Running | HTTP UI Port | Log Error (Traceback/Fatal) | Version | Status |
|:-------------|:------------------|:-------------|:----------------------------|:--------|:-------|
| `ollama`     | Running           | N/A          | None                        | unknown | ✅ OK   |
| `open-webui` | Running           | OK           | None                        | unknown | ✅ OK   |
| `litellm`    | Running           | OK           | None                        | unknown | ✅ OK   |
| `speaches`   | Running           | OK           | None                        | unknown | ✅ OK   |

#### 🔑 First-Run Credentials & Onboarding Verification:

| Component ID | Auth Type | Extracted Setup Key / Token | Status    |
|:-------------|:----------|:----------------------------|:----------|
| `ollama`     | `none`    | —                           | ℹ️ NONE   |
| `open-webui` | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |
| `litellm`    | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |
| `speaches`   | `none`    | —                           | ℹ️ NONE   |


---

### Package: `open-webui-ollama` (Open WebUI & Ollama AI Studio)
- **Target:** VM | **Engine:** PODMAN
- **VMID:** 107
- **IP:** 192.168.178.199
- **Deployment:** success
- **Overall Status:** ✅ PASS

#### Component Health Status:

| Component ID | Container Running | HTTP UI Port | Log Error (Traceback/Fatal) | Version | Status |
|:-------------|:------------------|:-------------|:----------------------------|:--------|:-------|
| `ollama`     | Running           | N/A          | None                        | unknown | ✅ OK   |
| `open-webui` | Running           | OK           | None                        | unknown | ✅ OK   |
| `litellm`    | Running           | OK           | None                        | unknown | ✅ OK   |
| `speaches`   | Running           | OK           | None                        | unknown | ✅ OK   |

#### 🔑 First-Run Credentials & Onboarding Verification:

| Component ID | Auth Type | Extracted Setup Key / Token | Status    |
|:-------------|:----------|:----------------------------|:----------|
| `ollama`     | `none`    | —                           | ℹ️ NONE   |
| `open-webui` | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |
| `litellm`    | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |
| `speaches`   | `none`    | —                           | ℹ️ NONE   |


---

### Package: `loes-ai-studio` (Loes.ai Sovereign AI Studio)
- **Target:** LXC | **Engine:** DOCKER
- **VMID:** 109
- **IP:** 192.168.178.136
- **Deployment:** success
- **Overall Status:** ✅ PASS

#### Component Health Status:

| Component ID | Container Running | HTTP UI Port | Log Error (Traceback/Fatal) | Version | Status |
|:-------------|:------------------|:-------------|:----------------------------|:--------|:-------|
| `open-webui` | Running           | OK           | None                        | unknown | ✅ OK   |
| `litellm`    | Running           | OK           | None                        | unknown | ✅ OK   |
| `speaches`   | Running           | OK           | None                        | unknown | ✅ OK   |
| `searxng`    | Running           | OK           | None                        | unknown | ✅ OK   |

#### 🔑 First-Run Credentials & Onboarding Verification:

| Component ID | Auth Type | Extracted Setup Key / Token | Status    |
|:-------------|:----------|:----------------------------|:----------|
| `open-webui` | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |
| `litellm`    | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |
| `speaches`   | `none`    | —                           | ℹ️ NONE   |
| `searxng`    | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |


---

### Package: `loes-ai-studio` (Loes.ai Sovereign AI Studio)
- **Target:** LXC | **Engine:** PODMAN
- **VMID:** 109
- **IP:** 192.168.178.138
- **Deployment:** success
- **Overall Status:** ✅ PASS

#### Component Health Status:

| Component ID | Container Running | HTTP UI Port | Log Error (Traceback/Fatal) | Version | Status |
|:-------------|:------------------|:-------------|:----------------------------|:--------|:-------|
| `open-webui` | Running           | OK           | None                        | unknown | ✅ OK   |
| `litellm`    | Running           | OK           | None                        | unknown | ✅ OK   |
| `speaches`   | Running           | OK           | None                        | unknown | ✅ OK   |
| `searxng`    | Running           | OK           | None                        | unknown | ✅ OK   |

#### 🔑 First-Run Credentials & Onboarding Verification:

| Component ID | Auth Type | Extracted Setup Key / Token | Status    |
|:-------------|:----------|:----------------------------|:----------|
| `open-webui` | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |
| `litellm`    | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |
| `speaches`   | `none`    | —                           | ℹ️ NONE   |
| `searxng`    | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |


---

### Package: `loes-ai-studio` (Loes.ai Sovereign AI Studio)
- **Target:** VM | **Engine:** DOCKER
- **VMID:** 107
- **IP:** 192.168.178.151
- **Deployment:** success
- **Overall Status:** ✅ PASS

#### Component Health Status:

| Component ID | Container Running | HTTP UI Port | Log Error (Traceback/Fatal) | Version | Status |
|:-------------|:------------------|:-------------|:----------------------------|:--------|:-------|
| `open-webui` | Running           | OK           | None                        | unknown | ✅ OK   |
| `litellm`    | Running           | OK           | None                        | unknown | ✅ OK   |
| `speaches`   | Running           | OK           | None                        | unknown | ✅ OK   |

#### 🔑 First-Run Credentials & Onboarding Verification:

| Component ID | Auth Type | Extracted Setup Key / Token | Status    |
|:-------------|:----------|:----------------------------|:----------|
| `open-webui` | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |
| `litellm`    | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |
| `speaches`   | `none`    | —                           | ℹ️ NONE   |


---

### Package: `loes-ai-studio` (Loes.ai Sovereign AI Studio)
- **Target:** VM | **Engine:** PODMAN
- **VMID:** 107
- **IP:** 192.168.178.135
- **Deployment:** success
- **Overall Status:** ✅ PASS

#### Component Health Status:

| Component ID | Container Running | HTTP UI Port | Log Error (Traceback/Fatal) | Version | Status |
|:-------------|:------------------|:-------------|:----------------------------|:--------|:-------|
| `open-webui` | Running           | OK           | None                        | unknown | ✅ OK   |
| `litellm`    | Running           | OK           | None                        | unknown | ✅ OK   |
| `speaches`   | Running           | OK           | None                        | unknown | ✅ OK   |

#### 🔑 First-Run Credentials & Onboarding Verification:

| Component ID | Auth Type | Extracted Setup Key / Token | Status    |
|:-------------|:----------|:----------------------------|:----------|
| `open-webui` | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |
| `litellm`    | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |
| `speaches`   | `none`    | —                           | ℹ️ NONE   |


---

### Package: `loes-agent-workflows` (Loes.ai AI Agents & Workflows)
- **Target:** LXC | **Engine:** DOCKER
- **VMID:** 109
- **IP:** 192.168.178.136
- **Deployment:** success
- **Overall Status:** ✅ PASS

#### Component Health Status:

| Component ID | Container Running | HTTP UI Port | Log Error (Traceback/Fatal) | Version | Status |
|:-------------|:------------------|:-------------|:----------------------------|:--------|:-------|
| `n8n`        | Running           | OK           | None                        | unknown | ✅ OK   |
| `litellm`    | Running           | OK           | None                        | unknown | ✅ OK   |

#### 🔑 First-Run Credentials & Onboarding Verification:

| Component ID | Auth Type | Extracted Setup Key / Token | Status    |
|:-------------|:----------|:----------------------------|:----------|
| `n8n`        | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |
| `litellm`    | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |


---

### Package: `loes-doc-rag` (Loes.ai Document & Knowledge RAG)
- **Target:** LXC | **Engine:** DOCKER
- **VMID:** 109
- **IP:** 192.168.178.136
- **Deployment:** success
- **Overall Status:** ✅ PASS

#### Component Health Status:

| Component ID  | Container Running | HTTP UI Port | Log Error (Traceback/Fatal) | Version | Status |
|:--------------|:------------------|:-------------|:----------------------------|:--------|:-------|
| `anythingllm` | Running           | OK           | None                        | unknown | ✅ OK   |
| `litellm`     | Running           | OK           | None                        | unknown | ✅ OK   |

#### 🔑 First-Run Credentials & Onboarding Verification:

| Component ID  | Auth Type | Extracted Setup Key / Token | Status    |
|:--------------|:----------|:----------------------------|:----------|
| `anythingllm` | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |
| `litellm`     | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |


---

### Package: `loes-team-chat` (Loes.ai Team & MCP Workspace)
- **Target:** LXC | **Engine:** DOCKER
- **VMID:** 109
- **IP:** 192.168.178.136
- **Deployment:** success
- **Overall Status:** ✅ PASS

#### Component Health Status:

| Component ID | Container Running | HTTP UI Port | Log Error (Traceback/Fatal) | Version | Status |
|:-------------|:------------------|:-------------|:----------------------------|:--------|:-------|
| `librechat`  | Running           | OK           | None                        | unknown | ✅ OK   |
| `litellm`    | Running           | OK           | None                        | unknown | ✅ OK   |

#### 🔑 First-Run Credentials & Onboarding Verification:

| Component ID | Auth Type | Extracted Setup Key / Token | Status    |
|:-------------|:----------|:----------------------------|:----------|
| `librechat`  | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |
| `litellm`    | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |


---

### Package: `loes-agent-workflows` (Loes.ai AI Agents & Workflows)
- **Target:** LXC | **Engine:** PODMAN
- **VMID:** 109
- **IP:** 192.168.178.138
- **Deployment:** success
- **Overall Status:** ✅ PASS

#### Component Health Status:

| Component ID | Container Running | HTTP UI Port | Log Error (Traceback/Fatal) | Version | Status |
|:-------------|:------------------|:-------------|:----------------------------|:--------|:-------|
| `n8n`        | Running           | OK           | None                        | unknown | ✅ OK   |
| `litellm`    | Running           | OK           | None                        | unknown | ✅ OK   |

#### 🔑 First-Run Credentials & Onboarding Verification:

| Component ID | Auth Type | Extracted Setup Key / Token | Status    |
|:-------------|:----------|:----------------------------|:----------|
| `n8n`        | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |
| `litellm`    | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |


---

### Package: `loes-doc-rag` (Loes.ai Document & Knowledge RAG)
- **Target:** LXC | **Engine:** PODMAN
- **VMID:** 109
- **IP:** 192.168.178.138
- **Deployment:** success
- **Overall Status:** ✅ PASS

#### Component Health Status:

| Component ID  | Container Running | HTTP UI Port | Log Error (Traceback/Fatal) | Version | Status |
|:--------------|:------------------|:-------------|:----------------------------|:--------|:-------|
| `anythingllm` | Running           | OK           | None                        | unknown | ✅ OK   |
| `litellm`     | Running           | OK           | None                        | unknown | ✅ OK   |

#### 🔑 First-Run Credentials & Onboarding Verification:

| Component ID  | Auth Type | Extracted Setup Key / Token | Status    |
|:--------------|:----------|:----------------------------|:----------|
| `anythingllm` | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |
| `litellm`     | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |


---

### Package: `loes-team-chat` (Loes.ai Team & MCP Workspace)
- **Target:** LXC | **Engine:** PODMAN
- **VMID:** 109
- **IP:** 192.168.178.138
- **Deployment:** success
- **Overall Status:** ✅ PASS

#### Component Health Status:

| Component ID | Container Running | HTTP UI Port | Log Error (Traceback/Fatal) | Version | Status |
|:-------------|:------------------|:-------------|:----------------------------|:--------|:-------|
| `librechat`  | Running           | OK           | None                        | unknown | ✅ OK   |
| `litellm`    | Running           | OK           | None                        | unknown | ✅ OK   |

#### 🔑 First-Run Credentials & Onboarding Verification:

| Component ID | Auth Type | Extracted Setup Key / Token | Status    |
|:-------------|:----------|:----------------------------|:----------|
| `librechat`  | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |
| `litellm`    | `wizard`  | *Onboarding Wizard*         | ℹ️ WIZARD |


---
