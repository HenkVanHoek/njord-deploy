# NjordDeploy: Core Architectural Doctrine

**Version:** 2.3
**Status:** Active

This document records the foundational patterns and "lessons learned" that ensure the project's backend and frontend are robust, testable, and maintainable. All development must adhere to this doctrine.

## 1. Core Architectural Principles

### 1.1 The Application Factory Pattern

- **Principle**: The Flask application instance shall only be created inside a **create_app()** factory function. No global application object shall be instantiated at the module level.
- **Rationale**: This prevents critical circular import dependencies and is the definitive solution to test suite initialization failures, allowing for the creation of test-specific app instances with mocked dependencies.

### 1.2 The "Single Source of Truth" (SST) Principle

- **Principle**: For any given piece of configuration, there must be exactly one, unambiguous source. Data duplication is strictly forbidden.
- **Rationale**: This is the most critical principle for system stability. The definitive architecture is:
    - **config/components_metadata.json**: The SST for the *identity* and *structure* of a component.
    - **component_templates/.../variables.json**: The SST for the configurable *parameters* for a component, including their default values.

For a detailed schema of these and other core data files, please refer to the **[DATA_CONTRACTS.md](DATA_CONTRACTS.md)** file.

### 1.3 The "Tarball" Deployment Pattern

- **Principle**: The preferred method for deploying multiple configuration files is to create a single, compressed archive, upload it, and then execute a remote command to extract it.
- **Rationale**: This pattern is an atomic, efficient, and robust operation that bypasses potential SFTP server quirks and permission issues.

### 1.4 The "Read-Merge-Write" Pattern for Data Integrity

- **Principle**: Any UI-driven operation that modifies a configuration file (like `variables.json`) must perform a non-destructive update.
- **Rationale**: UIs may not be aware of all keys present in a data file. To prevent data loss, the backend must follow a "Read-Merge-Write" pattern:
    1.  **Read:** Load the entire original file content into memory.
    2.  **Merge:** Update only the specific keys provided by the UI payload.
    3.  **Write:** Save the entire, merged data structure back to the file.
-   This ensures that complex, backend-only fields (e.g., `other_files`, `depends_on`, `options`) are preserved even when the UI does not manage them.

## 2. Manager and Application Architecture

### 2.1 The Monorepo for Atomic Commits

- **Principle**: The **configurator_app** and **editor_app** shall coexist in the same repository.
- **Rationale**: This ensures that a change to a core data contract and the corresponding changes in both UIs can be made in a single, atomic commit, preventing architectural drift.

### 2.2 The "Smart Renderer" and Orchestrator Pattern

- **Principle**: Business logic for a specific domain should be encapsulated in its expert manager, while the overall process is handled by an orchestrator.
- **Rationale**: This creates a clean separation of concerns.
    - **The Expert (`ComponentManager`):** Acts as the "smart renderer." It is responsible for the complex logic of rendering a *single* component, including injecting component-specific context like Traefik labels, hostnames (`VIRTUAL_HOST`), and `component_id`.
    - **The Orchestrator (`SetupManager`):** Manages the overall file generation process. It orchestrates calls to the expert managers but does not contain component-specific rendering logic itself. It is also responsible for system-wide logic, such as automatically injecting `depends_on` directives.

### 2.3 The API as an Adapter

- **Principle**: If a refactored backend produces data in a new, cleaner format that a legacy frontend does not understand, the API endpoint itself must act as an "adapter."
- **Rationale**: The API must reshape the new data into the old format that the frontend expects. This places the responsibility for the API contract on the backend.

### 2.4 The Template Validator as a Gatekeeper

- **Principle**: The **ComponentManager** must provide a validation method that is used as both an interactive tool for the user and as an automatic "gatekeeper" during the save process.
- **Rationale**: This "shift left" strategy catches configuration errors at the earliest possible moment, preventing inconsistent data from being saved.

## 2.5 Docker Runtime Management on Target

- Principle: The deployment orchestrator must ensure that a modern Docker Engine
  and the Docker Compose plugin exist on the target device before any compose
  operations are executed.
- Rationale: Compose Spec does not use a version key in compose files and
  requires a modern engine and plugin for reliable behavior. Automating this
  step eliminates a class of deployment failures and reduces friction for users.

Behavior
- Compose Spec is used. Compose files do not include a version key.
- Minimum accepted Docker Engine version is 20.10.0. Latest stable is preferred.
- On deployment, the system detects Docker Engine and the Compose plugin.
  - If missing, it installs Docker via the official installer, enables and
    starts the docker service, and ensures the docker-compose-plugin package.
  - If an older engine is detected and upgrade is not allowed, the deployment is
    gated with a structured error and no compose actions are attempted.
  - Upgrade gating: set ALLOW_DOCKER_UPGRADE=true or GLOBAL_ALLOW_DOCKER_UPGRADE=true
    in deployment globals to permit removal of older packages and installation of
    the latest Engine and Compose plugin. This operation is destructive to local
    Docker state on the target.
- Permissions: the remote user is added to the docker group for future sessions.
  During the current session, docker commands run with sudo if required.

Contracts and logging
- Structured error type: Docker:Outdated when an older engine is detected and
  upgrade permission is not granted.
- Variables that affect behavior: ALLOW_DOCKER_UPGRADE, GLOBAL_ALLOW_DOCKER_UPGRADE.
- Live logs show detection, optional removal, installation, service enablement,
  compose plugin enforcement, and permission handling.

Interaction with conflict checks
- After the ensure step, the live conflict checks use docker ps and apply sudo
  when needed. This guarantees consistent behavior in the same session.

## 2.6 Host OS Runtime Policy: No Python on Target

- Principle: The NjordDeploy deployment must not install or depend on a
  system Python interpreter or compiler on the target device for new
  functionality. All Python-based utilities must run inside containers.
- Rationale: This ensures repeatable deployments, security hardening, and
  prevents dependency drift. It keeps the target lightweight and aligns with
  the Docker-first architecture.

Rules
- Do not invoke `apt-get install python3` or `pip` on the target during
  deployment or maintenance operations.
- New automation or jobs implemented in Python must be delivered as Docker
  images. If a one-off task requires Python, run it via `docker run` or an
  init container step.
- SSH scripts executed by the deployment orchestrator are limited to shell,
  Docker, and core OS tooling. Python on the target host is out of scope.

Enforcement
- Component templates for Python utilities must specify a container image and
  required volumes or environment.
- Setup tooling must not generate steps that place Python code on the host
  filesystem outside of bind-mounted volumes owned by a container.
- Code review and CI may scan deployment paths for `apt-get install python*` or
  `pip` usage to guard against regressions.

## 2.7 Component Repository Synchronisation (SyncManager)

- **Principle**: The `SyncManager` class (`src/managers/sync_manager.py`) is the
  authoritative bridge between the local component files and the remote
  `njord-deploy-components` GitHub repository. All repository I/O must go
  through this manager.
- **Rationale**: Centralising synchronisation in a single class prevents ad-hoc
  HTTP or Git calls from being scattered across the application, and makes the
  behaviour fully testable via mocking.

Behavior

- **Fetch**: Downloads the latest components archive from GitHub
  (`/archive/refs/heads/<branch>.zip`) or uses `git pull` if the local Git clone
  exists, extracting it into the local cache directory (`~/.local/share/NjordDeploy/remote_components_cache`).
  The default repository is `HenkVanHoek/njord-deploy-components`; it can be overridden
  via `PI_SELFHOSTING_COMPONENTS_REPO` and `PI_SELFHOSTING_COMPONENTS_BRANCH` (or `COMPONENTS_REPO_URL`).
- **Diff**: Compares local `components_metadata.json` and
  `component_templates/` against the cached remote version. Reports each
  component as `synced`, `modified`, `remote_only`, or `local_only`.
- **Pull (Sync to Local)**: Overwrites local files with the remote version for a
  specific component, or for all components in bulk.
- **Push (Upload to Remote)**: Clones or updates a local Git working copy of the
  remote repository, commits changes, and pushes via SSH (preferred) or HTTPS
  fallback. Write access is verified first via a dry-run push. Immediately after
  a successful push, the local cache is updated directly from the pushed state,
  preventing false-positive update badges caused by GitHub CDN archive latency.
- **Validation gate**: Before a component template is accepted for upload, the
  `docker-compose.template.yml` file must contain the required header comments
  (`status`, `last_tested_version`, `platform_notes`, `breaking_changes`).

## 2.8 Proxmox Integration (ProxmoxClient)

- **Principle**: The `ProxmoxClient` class (`src/utils/proxmox_client.py`) is a
  thin, stateless adapter over the Proxmox VE REST API (token-based
  authentication). It is the only permitted way to interact with a Proxmox host
  from within the application.
- **Rationale**: Keeping all Proxmox API calls in one class prevents credential
  handling and raw HTTP calls from leaking into application logic, and allows
  the integration to be fully unit-tested with mocks.

Behavior

- Authenticates via a Proxmox API token (`user@pam!token-id` + secret),
  configured through the `PROXMOX_HOST`, `PROXMOX_USER`, `PROXMOX_TOKEN_ID`,
  and `PROXMOX_TOKEN_SECRET` environment variables.
- Provides VM and LXC lifecycle operations: clone/create, start, stop, destroy, and status
  inspection.
- Facilitates Cloud-Init VM provisioning by injecting SSH public keys and setting username, password, network configuration, and guest agent status.
- Used by the automated Proxmox test runner (`scripts/proxmox_test_runner.py`)
  and by the `configurator_app` for live VM/LXC provisioning and status queries.
- **Golden Templates & Fast Execution**: Dedicated Proxmox templates (`911` Docker VM, `912` Docker LXC, `913` Podman VM, `914` Podman LXC) are maintained as pre-updated Golden Images with cached base container images and sanitized apt lock states. Test runners pass `skip_engine_provisioning: true` to bypass redundant runtime package installations. Automated weekly updates are handled via `scripts/maintain_proxmox_templates.py` and systemd units (`njorddeploy-template-maintenance.timer`).
- TLS verification is disabled by default for self-signed Proxmox certificates;
  this behaviour is intentional for homelab deployments and must not be changed
  without a migration plan.

## 3. Networking and Service Architecture

### 3.1 Docker's Built-in DNS for Service Discovery

- **Principle**: All container-to-container communication **must** rely on Docker's built-in DNS service. The `extra_hosts` directive is forbidden for this purpose.
- **Rationale**: When containers are on the same user-defined network (e.g., `njorddeploy_net`), Docker provides a DNS server that automatically resolves a service's name (e.g., `pi-hole`) to its internal container IP. This is the simplest, most robust, and architecturally correct pattern for service discovery. It requires zero configuration and is dynamic. Full hostnames (e.g., `pi-hole.njorddeploy.com`) are for external access only and are managed exclusively by Traefik.

### 3.2 Automatic Dependency Injection for Traefik

- **Principle**: The dependency of a service on Traefik must be derived automatically from its metadata, not hardcoded in its template.
- **Rationale**: To prevent race conditions where a service starts before Traefik is ready to route its traffic, a dependency is required. The **SetupManager** (the orchestrator) is responsible for automatically injecting a `depends_on: [traefik]` directive into any service whose component metadata includes the `"has_traefik_support": true` flag. This centralizes the logic and keeps the component templates clean and generic.

### 3.3 The Init Container Pattern for Environment Preparation

- **Principle**: When a service requires specific file permissions or pre-start configuration, an "init container" shall be used.
- **Rationale**: This is the standard, robust pattern for preparing a complex environment. A small, temporary container (e.g., `busybox`) runs a command and then exits. The main service is configured with a `depends_on` condition to only start after the init container has completed successfully.
- **Example**: This is used by the **Traefik** component to create and permission `acme.json`.

## 4. ATC-Grade Testing Doctrine

- **Principle**: Unit tests must be hermetically sealed. They shall never perform real network I/O or touch the real file system (outside of a controlled, temporary directory).
- **Rationale**: Full isolation is the only way to guarantee fast, reliable, and platform-independent test execution. All external interactions (SSH, file system) must be mocked.

## 5. Git Workflow and Commit Hygiene

- **Principle**: A single commit must represent a single, complete, logical unit of work that leaves the application in a fully-tested, stable state.
- **Principle**: The **git commit --amend** command is the standard procedure for adding corrections to a logical change that has not yet been pushed.
- **Rationale**: This ensures the final commit is atomic and avoids cluttering the history with "fix-up" commits. This is only safe for local commits.

## 6. AI-Assisted Component Generation & Multi-Provider Architecture

- **Principle**: The system integrates an AI-assisted component generation and bootstrap engine that translates public or self-hosted Git repository structures into validated NjordDeploy components (metadata, `docker-compose.template.yml`, and `variables.json`).
- **Multi-Provider Architecture (`AIProviderManager` & `AIGenerator`)**: The backend abstracts LLM integrations through `AIProviderManager` (`src/utils/ai_provider_manager.py`), supporting local offline models (such as Ollama via OpenAI-compatible endpoints) and cloud APIs (Google Gemini, OpenAI, HostYourAI EU). The `AIGenerator` (`src/utils/ai_generator.py`) communicates with the active provider using standard OpenAI-compatible REST endpoints with structured JSON schemas and automated self-correction loops.
- **Universal Git Context Enrichment**: Before invoking the active LLM, the backend crawls the target Git repository across popular forges (GitHub, GitLab including nested groups/subgroups, Gitea, Forgejo, Codeberg, Bitbucket, and self-hosted instances) and multiple branches (`main`, `master`) to extract documentation (`README.md`, `readme.md`, `README`) and compose definitions (`docker-compose.yml`, `docker-compose.yaml`, `compose.yml`, `compose.yaml`), injecting them as contextual prompt data.
- **Registry & Image Verification**: The backend validates generated Docker image names against public registries (Docker Hub Registry API, GitHub Container Registry / GHCR, Quay) and inspects repository existence. Any resolution failures (e.g., HTTP 404) or missing tags are flagged as validation warnings in the UI to prevent runtime deployment failures.
- **Security & Credential Management**: API keys and custom endpoint URLs are managed securely per provider via the Editor UI, OS keyring, or environment variables (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `HOSTYOURAI_API_KEY`, etc.) loaded via `python-dotenv`. Local offline providers (like Ollama) operate without API key requirements.
- **Developer Guide**: For detailed instructions on configuring multi-provider AI engines (Ollama, Gemini, OpenAI, HostYourAI), universal Git repository imports, and template synchronisation, see the [Developer AI and Sync Guide](DEVELOPER_AI_AND_SYNC_GUIDE.md).

## 7. Container Engine Abstraction & Dynamic Repository Source

- **Principle**: NjordDeploy functions as an engine-agnostic orchestration kernel. Target host configurations, provisioning scripts, and compose executions must support both standard **Docker** and **Podman (Rootless)** rountines without altering component metadata or OCI-standard templates.
- **Container Engine Abstraction (`ContainerEngine`)**: Located in `src/utils/container_engine.py`, this class dynamically generates appropriate CLI syntax (`docker compose` vs `podman-compose`, pull, logs, exec) and manages automated host OS rootless provisioning (kernel parameter `net.ipv4.ip_unprivileged_port_start=53` via `/etc/sysctl.d/99-podman-ports.conf`, systemd user session lingering via `loginctl enable-linger`, and subuid/subgid mapping).
- **Dynamic Components Repository (`SyncManager`)**: Supports fetching component templates dynamically from official GitHub, custom GitLab/Forgejo instances, or air-gapped offline storage (`COMPONENTS_REPO_URL="none"` or `"local"`), backed by live pre-save endpoint validation (`/api/validate-repo`).
- **Detailed Specification**: See [CONTAINER_ENGINE_AND_REPO_ARCHITECTURE.md](CONTAINER_ENGINE_AND_REPO_ARCHITECTURE.md).

## 8. Multi-Environment Compose Templating (Jinja2)

- **Principle**: When services require differing configuration across deployment modes (LXC container vs QEMU VM) or container engines (Docker Engine vs Rootless Podman), templates SHALL utilize native Jinja2 conditionals rather than creating duplicate component definitions.
- **Jinja2 Environment Context**: The `ComponentManager` guarantees the following environment variables during template rendering:
  - `CONTAINER_ENGINE`: Target engine in lowercase (`'docker'` or `'podman'`).
  - `TARGET_MODE`: Target deployment mode in lowercase (`'lxc'` or `'vm'`).
  - `DATA_ROOT`: Base persistent directory (`/opt/njorddeploy/data`).
  - `CONFIG_BASE_PATH`: Relative data base path (`../njorddeploy_data`).
  - `component_version` and `image_name`.
- **Pattern**:
  ```jinja2
  {%- if CONTAINER_ENGINE == 'podman' %}
      ports:
        - "{{ HA_WEB_PORT | default('8123') }}:8123"
      networks:
        - njorddeploy_net
  {%- else %}
      network_mode: host
  {%- endif %}
  ```
- **Matrix Constraints vs Conditionals**: If a component fundamentally cannot execute on a given engine or mode (e.g. requires kernel `/dev/net/tun` not passed to unprivileged LXC, or raw Docker daemon socket `/var/run/docker.sock`), the constraint must be recorded in `config/components_metadata.json` under `supported_matrix` rather than silently failing during deployment.

## 9. AI-Powered Failure Diagnosis and Cross-Matrix Analysis

- **Principle**: Test runs in heterogeneous environments (LXC/VM × Docker/Podman) integrate an automated AI failure diagnoser (`src/utils/ai_failure_diagnoser.py`).
- **Domain Specialization**: The diagnoser recognizes engine-specific signatures:
  - Podman Compose network conflicts (`network_mode: host` colliding with project bridge networks).
  - SubUID/SubGID user namespace restrictions under rootless mode.
  - Missing Docker daemon socket bindings.
  - Proxmox hypervisor / SSH drops (classified as `ENVIRONMENT_INFRA`).
- **Output Categorization**: Automatically classifies failures into `TEMPLATE_CONFIG`, `CORE_PLATFORM_CODE`, `ENVIRONMENT_INFRA`, or `MATRIX_CONSTRAINT` and proposes actionable Jinja2 patches or matrix metadata updates.

## 10. Unified Application Entrypoints & WSGI Execution Doctrine

- **Principle**: All applications within the NjordDeploy ecosystem shall provide standardized, production-grade Python entrypoints powered by the Waitress WSGI server, standard port assignments, and uniform IDE run configurations.
- **Standard Port Assignments**:
  - **`editor_app`**: Port `5000` via [`run_editor.py`](../run_editor.py) (overridable via `EDITOR_PORT`).
  - **`configurator_app`**: Port `5001` via [`run_configurator.py`](../run_configurator.py) (overridable via `CONFIGURATOR_PORT`).
  - **`proxmox_gui`**: Port `5050` via [`run_proxmox_gui.py`](../run_proxmox_gui.py) (overridable via `PROXMOX_GUI_PORT`).
  - **`run_service`**: Port `5001` via [`run_service.py`](../run_service.py) (24/7 persistent background daemon).
- **Standard Execution Features**:
  - Multi-threaded Waitress WSGI server (`threads=6` / `threads=8`).
  - Automatic TCP port availability checking before binding with graceful fallback if already running.
  - Automatic browser launching upon startup (suppressible via `NO_BROWSER=1`).
- **IDE Run Configurations (`.run/*.run.xml`)**:
  - Standardized as direct `PythonConfigurationType` across PyCharm CE and Professional editions, eliminating legacy Flask plugin configuration conflicts.

## 11. Multi-Tenancy, Organization & Role-Based Access Architecture

- **Principle**: NjordDeploy supports multi-tenant isolation, allowing managed service providers, teams, and multi-user environments to manage separate infrastructure stacks without data bleed.
- **Tenant Isolation (`DatabaseManager` & `TenantManager`)**: Managed through SQLite (`njord_saas.db`) with Write-Ahead Logging (WAL) and foreign keys enabled. Users are grouped into organizations with granular roles (`owner`, `admin`, `member`).
- **Context Switching**: The active tenant context is maintained in signed Flask session cookies and verified against request tokens.

## 12. Licensing Architecture & Commercial Console Integration

- **Sovereign Standalone Model**: `njorddeploy` is 100% free, open, and sovereign for single-tenant servers, personal homelabs, and on-premise deployments without artificial server caps or mandatory SaaS connections.
- **Centralized Fleet Orchestration (`njord-console`)**: Multi-node management, commercial MSP operations, client tenant billing, and centralized fleet health metrics are decoupled into the separate `njord-console` project.
- **Commercial Billing Integration**: For managed deployments utilizing dynamic subscriptions, `BillingManager` interfaces with the Stripe SDK (`stripe>=15.6.0`) for checkout sessions and self-service customer portal redirects.

## 13. 24/7 Persistent Self-Hosted Service Daemon (`run_service.py`)

- **Principle**: Homelab and server administrators can operate NjordDeploy continuously in daemon mode with persistent SSH key management, systemd supervision, and containerized Docker Compose deployment.
- **Daemon Features**:
  - Auto-generation and persistence of dedicated Ed25519 SSH keys (`id_ed25519_njorddeploy`).
  - Native Linux systemd service unit (`services/systemd/njorddeploy.service`).
  - Official Docker Compose daemon stack (`docker-compose.service.yml`) mounting `/var/lib/njorddeploy`.
  - Comprehensive health monitoring endpoint at `/api/health` reporting live uptime, catalog stats, and mode (`service` vs `standalone`).

## 14. Automated Disaster Recovery & Volume Backup Engine (`BackupManager`)

- **Principle**: Point-in-time state backups of managed Docker services, `.env` credentials, and persistent data volumes are orchestrated atomically via `BackupManager`.
- **Integrity & Verification**: Supports transactional container pausing, SHA-256 manifest generation, and permission reconciliation (`chmod 777`) upon restoration, verified end-to-end via the Proxmox disaster recovery test suite (`scripts/proxmox_backup_test_runner.py`).

## 15. Operational Production Deployment & SaaS Synchronization

- **Principle**: The live production service (`deploy.njorddeploy.com`, hosted on Proxmox VM 140 @ `<production-ip>`) shall remain synchronized with stable release branches and critical backend contract updates via automated deployment tooling.
- **Universal Binary Compilation**: To ensure backwards compatibility (GLIBC 2.36 baseline) and complete isolation, production binaries are compiled on-demand in a clean Debian 12 Proxmox LXC container via [`scripts/build_linux_binary_proxmox.py`](../scripts/build_linux_binary_proxmox.py).
- **Automated Live Deployment (`scripts/update_operational_vm.py`)**:
  - Automatically takes a point-in-time snapshot backup of `/opt/njorddeploy` on VM 140 before modification.
  - Deploys updated standalone binaries (`NjordDeployConfigurator`, `NjordDeployEditor`, `NjordDeployProxmoxTest`).
  - Gracefully restarts systemd services (`njorddeploy-configurator.service`, `njorddeploy-editor.service`, `njorddeploy-proxmox-test.service`).
  - Verifies local and public HTTP endpoints (`https://deploy.njorddeploy.com/api/v1/health` and inbound Stripe webhook reachability).
  - Logs execution details directly to Henks Geheugen (Obsidian) and optionally dispatches alert notifications via Signal.

## 16. Proxmox Test Gateway & Docker Registry Pull-Through Cache Mirror

- **Principle**: Automated 4-way matrix testing (LXC vs VM × Docker vs Podman) pulls numerous container images repeatedly. To eliminate external WAN bandwidth saturation and Docker Hub rate limiting, all test traffic routes through a dedicated local pull-through registry mirror on the isolated test subnet (`10.99.0.0/24` on `vmbr1`).
- **Architecture & Infrastructure**:
  - **Gateway Container**: Deployed via [`scripts/setup_test_gateway.py`](../scripts/setup_test_gateway.py) as LXC container `920` running on Proxmox node `pve` at `10.99.0.2:5000`.
  - **Storage**: Allocates 30GB of dedicated local-lvm storage to cache Docker Hub (`registry-1.docker.io`) layers across multiple runs.
  - **Target Client Configuration**: Test runners automatically inject registry mirror configuration into test instances:
    - Docker: Configured via `/etc/docker/daemon.json` with `"registry-mirrors": ["http://10.99.0.2:5000"]` and insecure registry declarations.
    - Podman: Configured via `/etc/containers/registries.conf` with unqualified search mirrors pointing to `10.99.0.2:5000`.
- **KISS Network & DNS Routing**:
  - Following Keep It Simple, Stupid (KISS), container 920 operates purely as a registry mirror without running internal DNS servers (`dnsmasq`).
  - All test containers and VMs use the PVE host NAT gateway (`10.99.0.1`) for standard upstream DNS resolution, eliminating DNS hijacking and preserving external connectivity.

## 17. Automated Playwright Vector PDF Reporting Architecture

- **Principle**: Test reports, visual verification proofs, and stack compliance documents must be exportable as self-contained, publication-ready A4 vector PDF documents that can be shared offline with clients, architects, and compliance officers.
- **Implementation & Endpoint**:
  - Endpoint `GET /api/report/pdf` in [`scripts/proxmox_gui.py`](../scripts/proxmox_gui.py) synthesizes the report dynamically using headless Playwright Chromium.
  - Generates true vector PDF (`format="A4"`, `print_background=True`) with custom margin definitions (`15mm top/bottom`, `12mm left/right`).
- **Self-Contained Image Packaging**:
  - Visual verification screenshots referenced in Markdown are parsed and loaded from disk, converted to Base64 data URIs (`data:image/png;base64,...`), and embedded directly into the HTML document prior to Playwright PDF rendering.
  - This ensures 100% portable PDFs with zero external asset dependencies or broken image placeholders.
- **Print Optimization**:
  - Uses CSS media queries (`@media print`) and vendor-neutral pagination controls (`page-break-inside: avoid`, `break-inside: avoid`) to prevent orphaned headers, split tables, or fractured screenshot cards.
  - Automatically injects running page headers and footers with page numbering (`Page {pageNumber} of {totalPages}`) and timestamp metadata.

## 18. Autonomous Proxmox Test Autopilot & Signal Alerting Architecture

- **Principle**: High-throughput, multi-hour hypervisor matrix testing across 44 permutations must run completely autonomously without manual developer babysitting or continuous LLM token consumption. Failures must trigger instantaneous fail-fast abortion, automated root-cause diagnosis, and out-of-band alerts.
- **Watchdog Implementation (`scripts/proxmox_autopilot.py`)**:
  - Runs as an independent, zero-token daemon (`--watch`) polling the Proxmox runner event stream and result manifests.
  - **Fail-Fast Early Abort**: Intercepts package health check probe failures and terminates the active test runner process immediately via `/api/stop` to conserve hypervisor I/O and CPU resources.
  - **Automated Root-Cause SSH Diagnosis**: Before tearing down the failing container or VM, the autopilot connects directly over SSH, inspects container lifecycle states, tails the last 50 lines of logs from crashed services, inspects network bridge configurations, and compiles structured diagnosis reports (`docs/AUTOPILOT_DIAG_*.md` and JSON).
  - **Out-of-Band Mobile Alerting**: Integrates with the Signal REST API bridge (`/v2/send`) to dispatch actionable error alerts with failing container logs, and sends a celebration notification upon complete matrix passing.

## 19. Unprivileged LXC Podman Namespace Isolation & DNS Architecture

- **Principle**: Running multi-container Compose stacks inside unprivileged Proxmox LXC containers with Podman requires robust container-to-container DNS resolution (`aardvark-dns`) without requiring elevated host privileges or security-compromising nesting permissions.
- **The User Namespace / Netavark Challenge**:
  - In unprivileged LXC containers, UID 0 is mapped to host subuid `100000` (`/proc/self/uid_map`).
  - In Debian 12 (Podman 4.3.1), Netavark inspects `uid_map` and mistakenly assumes root inside the container is running in rootless mode, executing:
    `systemd-run -q --scope --user /usr/lib/podman/aardvark-dns ...`
  - Because no `systemd --user` session bus exists for root inside unprivileged containers, this command failed with `Failed to connect to bus: No such file or directory`, preventing `aardvark-dns` from launching and breaking internal DNS name resolution.
- **Systemd-Run Intercept Wrapper**:
  - Implemented a wrapper on `/usr/bin/systemd-run` that intercepts calls from UID 0 (`id -u == 0`) and automatically strips the `--user` flag.
  - Passes the modified argument list to `/usr/bin/systemd-run.real`, causing `aardvark-dns` to attach directly to the container system scope via system bus.
  - Re-creating user-defined networks (`njorddeploy_net`) with this wrapper active reliably provisions `"dns_enabled": true`.
- **Infrastructure Standardization**:
  - The wrapper and pre-configured bridge network are baked directly into Proxmox Golden Template `914` (`njorddeploy-podman-lxc-template`), automated in `ansible/playbook.yml`, and checked before every package deployment in `proxmox_package_test_runner.py`.

## 20. Remote Fleet Agent Integration & Data Sovereignty (`njord-agent`)

- **Principle**: To preserve strict data sovereignty and comply with zero-trust networking, remote fleet coordination via `njord-console` operates entirely decoupled from the core deployment logic.
- **Outbound Polling Architecture**: Remote telemetry, inventory synchronization, and dispatch jobs are handled exclusively via an optional local runner / sidecar agent (`njord-agent`) performing periodic outbound polling over secure HTTPS/WSS to `njord-console`. No inbound management ports or external control backdoors are ever opened on the target server.
- **Data Sovereignty & Local Storage**: Stack compose files, deployment templates, persistent volume definitions, and container runtime states are uniformly organized in standardized local directory structures (`/opt/njorddeploy` or user-defined deployment paths). The target node retains full local autonomy and runs uninterrupted even if network connectivity to `njord-console` is severed.

## 21. Sovereignty Gate & Anti-Open-Washing Policy

- **Principle**: NjordDeploy is founded on the non-negotiable principle of true digital sovereignty, local execution autonomy, and zero unconsented external cloud tethering. Components must be genuinely self-hostable in private network environments (homelabs, sovereign on-prem hypervisors, and air-gapped SBCs).
- **Core Admission & Quality Criteria**:
  1. **Full Local Autonomy**: The service must execute completely within local container boundaries (Docker / Podman) without mandating external cloud telemetry, proprietary third-party SaaS accounts, or cloud API tokens for basic operation.
  2. **Prohibition of Open-Washing**: Projects that display OSI/FSF open-source license badges (e.g., AGPLv3, Apache-2.0) but whose upstream codebase contains deliberate architectural locks—such as hardcoded hostname checks forcing requests into proprietary edge runtimes (e.g., Vercel Edge), or mandatory serverless cloud database calls (e.g., Upstash Redis) without standard local fallbacks—are classified as **Open-Washing** and permanently disqualified.
  3. **Public Verifiability & Container Supply Chain**: Upstream projects must provide reproducible, public container artifacts (Docker Hub, GHCR, Quay) with transparent versioning. Projects that withhold public container images to channel self-hosters into proprietary cloud tiers or commercial enterprise-only installation agreements fail admission.
  4. **Documented Rejection Traceability**: Disqualified or rejected components are recorded in [`docs/FAILED_COMPONENTS.md`](FAILED_COMPONENTS.md) alongside the specific architectural breakdown to ensure complete auditability and prevent future regressions.

## 22. Local AI-Agent & Fail-Closed MCP Architecture (`run_mcp.py`)

- **Principle**: NjordDeploy exposes first-class AI-agent ergonomics exclusively on the operator's local or self-hosted installation via a zero-dependency JSON-RPC 2.0 `stdio` MCP server (`run_mcp.py` / `src/mcp_server/`), keeping operational multi-tenant SaaS servers completely isolated from stateful agent traffic.
- **Direct Manager Wiring & SST Validator**: MCP tools invoke the shared `src/managers/` layer (`ComponentManager`, `SetupManager`, `DeploymentManager`, `BackupManager`) and the centralized `src/utils/component_validator.py` + `config/schemas/component.schema.json` contract directly, without requiring running Flask web servers.
- **Fail-Closed Safety Boundaries**:
  - Read, discovery, dry-run planning (`njord_plan_deployment`), target inspection (`njord_inspect_target`), and component validation (`njord_validate_component`) are enabled by default.
  - Mutating tools (`njord_execute_deployment`, `njord_create_component_draft`) are disabled unless explicitly opted in via CLI flags (`--allow-deploy`, `--allow-component-write`) or environment variables. Deployments enforce a two-phase `plan_id` + `plan_sha256` + `confirm_target_host` handoff with TTL.
  - Plaintext passwords/secrets are rejected in MCP tool arguments (`E_CREDENTIAL_IN_INPUT`); SSH uses key-based authentication and application secrets are loaded strictly from local `.env` files outside LLM context, while all outputs pass through `redact_credentials()`.
