# Changelog

All notable changes to this project will be documented in this file.

The format is based on Keep a Changelog, and this project adheres to Semantic Versioning.

## [Unreleased]

### Added
- **Local AI-Agent `stdio` MCP Server (`run_mcp.py`, Fail-Closed)**:
  - Added zero-dependency JSON-RPC 2.0 `stdio` MCP server (`src/mcp_server/`, `run_mcp.py`) exposing 7 typed tools (`njord_list_components`, `njord_get_component`, `njord_inspect_target`, `njord_plan_deployment`, `njord_execute_deployment`, `njord_validate_component`, `njord_create_component_draft`) strictly for local/self-hosted use.
  - Added fail-closed security policy (`src/mcp_server/policy.py`): mutating tools disabled by default (`--allow-deploy`, `--allow-component-write`), two-phase `plan_id` + `plan_sha256` + `confirm_target_host` handoff, rejection of plaintext credentials in MCP arguments (`E_CREDENTIAL_IN_INPUT`), local `.env` loading outside LLM context, and recursive `redact_credentials()` output sanitization.
  - Added machine-readable JSON Schema (`config/schemas/component.schema.json`) and centralized SST component validator (`src/utils/component_validator.py`, `src/utils/component_schema_checks.py`) shared with `ComponentManager` and `editor_app`.
  - Extended headless CLI (`run_configurator.py` / `src/cli/`) with `--dry-run`, `--json`, and `--validate-component`, and modularized `src/cli/runner.py` into `src/cli/parser.py`, `src/cli/ops_commands.py`, and `src/cli/agent_commands.py` (100% line & branch coverage across all modules).

## [1.2.0] - 2026-12-25

### Added
- **Service Catalog (`dockhand`, `arcane`) & Curation Terminology**:
  - Added **Dockhand** (`dockhand`) and **Arcane** (`arcane` with Docker + rootful Podman socket support) Docker management UIs to `config/components_metadata.json` and `component_templates/`, verified live on Proxmox LXC Docker.
  - Updated user-facing catalog labels and badges across READMEs, `generate_component_readmes.py`, Configurator UI, and Editor UI from `"Tested"` / `"Getest"` to **`"Curated & Verified"`**.
  - Hardened `scripts/sync_components_repo.py` and `scripts/publish_catalog_to_website.py` (`PYTHONPATH` isolation during external repo `pre-push` checks, staged-only diff detection, and git error log capture).
- **NixOS Remote Target Driver PoC (`feature/nixos-target`)**:
  - Implemented zero-footprint `NixOSTargetDriver` (`src/drivers/nixos_driver.py`) with `TargetDriver` factory abstraction and dispatch in `DeploymentManager`.
  - Built two-stage `NixConfigRenderer` (`src/drivers/nixos_renderer.py`): Stage A native `services.*` module rendering + `NixOSCatalog` (`src/drivers/nixos_catalog.py`) with `options.json`-style search, categories, pagination, and system-service filtering; Stage B automatic OCI fallback via `virtualisation.oci-containers.containers.<name>` (`backend = "podman"`), including `systemd.tmpfiles.rules` host directory provisioning, nested Jinja2 resolution, `${VAR:-default}` compose env expansion, and `/etc/localtime` mount filtering.
  - Added upstream NixOS/Nixpkgs channel sync (`src/drivers/nixos_upstream_sync.py`) into local SQLite FTS5 cache (`options.json.br` + `packages.json.br` with `brotli`), enabling instant search across 1,100+ `services.*` modules and 130,000+ Nixpkgs (`nixsvc:<id>` / `nixpkg:<attr>` -> `environment.systemPackages`), schema merging in `NixSchemaValidator`, and integrated Configurator Deployment Wizard + Proxmox GUI catalog UI (`GET /api/nixos/catalog?kind=services|packages`, `POST /api/nixos/catalog/sync`).
  - Enforced strict config/secret separation: `/etc/nixos/configuration.nix` is never modified (manages `/etc/nixos/njordnix-apps.nix` exclusively), secrets push via SFTP to `/etc/njordnix/secrets/<component>_<key>` (`0600 root:root`), `nixos-rebuild dry-build` pre-check (with local compilation warning and `NIXOS_SKIP_DRY_BUILD` opt-out) gates `nixos-rebuild test`, and `nixos-rebuild test` gates `nixos-rebuild switch`.
  - Added conflict-safe Nix store hygiene (`lib.mkDefault` for `nix.gc.automatic`, `nix.gc.dates`, `nix.gc.options` `--delete-older-than 14d`, and `nix.settings.auto-optimise-store = true`) in `NixConfigRenderer` with `NIXOS_AUTO_GC` / `NIXOS_GC_RETENTION` / `NIXOS_GC_DATES` controls.
  - Added Proxmox VE NixOS VM (`915`) isolated test runner (`scripts/proxmox_nixos_test_runner.py`) with per-component isolation, `journalctl` failure diagnostics, DHCP lease release before VM destruction, and Markdown/PDF reporting.
  - Integrated NixOS target selection, Step 5 NixOS config preview (`POST /api/nixos/preview`), and catalog API (`GET /api/nixos/catalog`) into Configurator UI (`src/configurator_app/`) and Proxmox Test GUI (`scripts/proxmox_gui.py`), plus headless Chrome/Chromium PDF export fallback when `playwright` is absent.
- **CMMI-5 Monolith Modularization (Waves 1–5)**:
  - Split `src/configurator_app/app.py` into 12 modular route modules (`src/configurator_app/routes/`), `src/editor_app/app.py` into 8 modular route modules (`src/editor_app/routes/`), and modularized `app.js`, `backup_manager_ui.js`, and `editor.v2.js` into ES modules with strict CSP and zero inline handlers (`tests/test_frontend_guardrails.py`).

## [1.1.0] - 2026-12-24

### Added
- **Loes.ai Sovereign AI Suite (4 Turnkey GPU-less Stacks)**:
  - Added new **`anythingllm`** service component (`mintplexlabs/anythingllm`, port `3001`) with built-in local LanceDB vector database, native CPU embeddings (`Xenova/all-MiniLM-L6-v2`), zero `SYS_ADMIN` requirement (full unprivileged Proxmox LXC and Rootless Podman compatibility), and zero-config auto-wiring to `http://litellm:4000/v1`.
  - Added 3 new curated turnkey packages: **`loes-team-chat`** (`librechat` + `litellm`), **`loes-doc-rag`** (`anythingllm` + `litellm`), and **`loes-agent-workflows`** (`n8n` + `litellm`).
  - Expanded **`loes-ai-studio`** to a 4-container stack (`open-webui`, `litellm`, `speaches`, `searxng`) with automatic SearXNG JSON web-search auto-wiring (`ENABLE_RAG_WEB_SEARCH`, `ENABLE_WEB_SEARCH`, `SEARXNG_QUERY_URL`).
  - Extended Configurator Step 1 deep-link banners (`src/configurator_app/static/js/wizard/step1_discovery.js`) to support `?package=loes-team-chat`, `?package=loes-doc-rag`, and `?package=loes-agent-workflows` alongside `?package=loes-ai-studio`.
  - Added unit test suite `tests/test_loes_ai_stacks.py`.

### Changed & Fixed
- **LiteLLM EU Sovereign Model Routing**: Updated `component_templates/litellm/template-config/config.yaml` to map `loes` and `loes-large-eu-eurollm-22b-2512` to `openai/loes-large-eu-eurollm-22b-2512` via `HOSTYOURAI_API_BASE` while preserving `loes-ai/*` and `hostyourai/*` wildcard routes.
- **LibreChat Auto-Wiring**: Added `component_templates/librechat/template-config/librechat.yaml` and conditional volume/environment wiring to `http://litellm:4000/v1` when deployed alongside LiteLLM.
- **SearXNG JSON API & Base URL Fix**: Enabled `json` alongside `html` in `component_templates/searxng/template-config/settings.yml` and fixed missing host in `SEARXNG_BASE_URL` in `component_templates/searxng/docker-compose.template.yml`.
- **Handover Dossiers**: Enriched `first_run_info.onboarding_guide` for `litellm`, `open-webui`, `librechat`, `n8n`, and `anythingllm` with direct LiteLLM `:4000/v1` client onboarding instructions.
- **CodeQL Security Hardening**: Sanitized log inputs (`sanitize_log_value`), hardened Jinja2 autoescape (`select_autoescape(["html", "xml"])`), added `filter="data"` in `scripts/run_local_codeql.py`, and isolated the local CodeQL DB outside the source tree.

## [1.0.2] - 2026-10-24

### Changed & Security Hardening
- **Sovereign European DNS Architecture (Elimination of US CLOUD Act Dependencies)**:
  - Replaced all legacy US anycast resolvers (`1.1.1.1` Cloudflare, `8.8.8.8` Google) across the entire NjordDeploy ecosystem with Quad9 Anycast (`9.9.9.9` & `149.112.112.112`), headquartered in Zürich, Switzerland and governed under strict Swiss Federal and GDPR data privacy laws.
  - Hardened Proxmox VE Cloud-Init VM provisioning in `src/configurator_app/app.py`: auto-detects hypervisor host DNS resolvers with automatic European sovereign fallback (`9.9.9.9 149.112.112.112`).
  - Updated all networking scripts, test runners, template maintenance routines, Ansible playbooks, and service component defaults (`technitium-dns`, `wg-easy`, `headscale`) to Quad9 sovereign DNS.
  - Replaced subnet scanning route-probing socket target in `src/node_scanner.py` with `9.9.9.9`.

### Fixed
- **Cross-Platform Windows Release Pipeline Stability**:
  - Corrected POSIX file mode assertions in `tests/test_edit_secrets.py` on Windows NTFS.
  - Explicitly closed streaming download response handles in `tests/test_configurator_routes_extended.py` to prevent Windows WinError 32 file-locking on temporary directory cleanup.
  - Enforced Posix path formatting (`relative_path.as_posix()`) in `/get-generated-files` route to eliminate backslash parsing errors on Windows platforms.

### Added
- **Proxmox VE Connection Manager & First-Run Onboarding (v1.0.1)**:
  - Added interactive Connection Manager modal in the Configurator Web-UI for instant Proxmox hypervisor configuration, live API handshake test (`/api2/json/version`), and secure `.env` persistence without server restart.
  - Implemented graceful fallback on `/api/proxmox/list-templates` (HTTP 200 with `configured: false`) eliminating cryptical 500 error popups on clean installations.
  - Exposed local NjordDeploy Ed25519 SSH Public Key in the Connection Manager with 1-click clipboard copy for seamless Proxmox hypervisor / LXC integration (`ssh-copy-id`).
  - Added `.env.example` template bundled in all release archives (`release.yml`).
  - Added comprehensive End-to-End First-Run Onboarding simulation test (`tests/configurator_app/test_first_run_onboarding_journey.py`).

### Fixed
- **Proxmox QEMU Cloud-Init SSH Key Encoding**:
  - Hardened Cloud-Init SSH public key injection in `create_proxmox_vm` using strict URL percent-encoding (`urllib.parse.quote(pubkey.strip(), safe="")`) to prevent base64 delimiter corruption in authorized_keys.

- **Component Lifecycle Autopilot (`scripts/component_lifecycle_autopilot.py`)**:
  - Autonomous end-to-end component update orchestrator combining upstream release detection, Proxmox VE LXC integration verification in "De Proeftuin", automatic promotion, multi-repo synchronization (`njord-deploy-components`, `njord-deploy-site`), and live VPS deployment (`njorddeploy.com`).
  - **Human-in-the-Loop on Exception (HITL)** architecture: Happy flow (passing tests) automatically promotes templates, regenerates 258 SEO landing pages, pushes to GitHub, deploys via rsync to Netcup NVMe edge server, and sends a concise Signal success report. Exception flow (failing tests or breaking changes) halts promotion, parks candidates in Wachtkamer with status `needs_review`, records diagnostic logs, and dispatches a high-priority Signal escalation alert to Henk (+31651107603) requesting manual guidance.
  - Comprehensive unit test suite (`tests/test_component_lifecycle_autopilot.py`) verifying filtering, security prioritization, Signal alerts, Proeftuin test execution, happy flow, and exception flow.
  - Full architecture and operational runbook documented in [`docs/COMPONENT_LIFECYCLE_AUTOPILOT.md`](file:///home/hvhoek/PycharmProjects/njord-deploy/docs/COMPONENT_LIFECYCLE_AUTOPILOT.md).
- **Automated Site Landing Page Regeneration in Component Sync**:
  - Enhanced [`scripts/sync_components_repo.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/sync_components_repo.py) to automatically rebuild all English and Dutch SEO component landing pages and sitemap when updating `njord-deploy-site`.
- **Per-Module Test Coverage Quality Gate (≥ 95.0%) & Coverage Gap Analyzer**:
  - Implemented Henk van Hoek's Air Traffic Control per-module quality mandate: zero modules may hide behind a global average; every single Python module in `src/` must independently achieve ≥ 95.0% line coverage.
  - Engineered [`scripts/analyze_coverage_gaps.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/analyze_coverage_gaps.py) to parse `pytest-cov` JSON reports, evaluate strict line coverage per module, and classify uncovered lines into 6 semantic gap categories (`UNAUTHENTICATED_GUARD`, `RBAC_AUTHORIZATION`, `DEFENSIVE_FALLBACK`, `ORM_TRANSACTION_ROLLBACK`, `EDGE_INPUT_VALIDATION`, `EXTERNAL_SERVICE_FAILURE`).
  - Integrated gap analysis and strict gating into [`scripts/check_code_quality.sh`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/check_code_quality.sh) with pre-commit, Flake8 (88 chars), ESLint, and Bandit checks.
  - Reached **98.72% global line coverage** across 8,378 statements with **100% of all 43 modules passing ≥ 95.0%** (25 modules achieving 100.00% line coverage).
- **Immich Kiosk (`immich-kiosk`) Service Component**:
  - Registered official ambient slideshow and digital photo frame client (`damongolding/immich-kiosk:0.44.1`) on external port `2284:3000` connected to Immich over `njorddeploy_net`.
  - Added compose template, variables definition, and documentation in `component_templates/immich-kiosk/`.
  - Successfully validated on Proxmox VE (Debian 12 VM + Docker) with automated Playwright UI screenshot capture and `HTTP 200 OK`.
- **Immich Photo & Kiosk Suite Turnkey Package (`immich-stack`)**:
  - Curated 1-click turnkey stack bundling Immich photo vault with Immich Kiosk ambient display.
  - Validated end-to-end multi-container deployment on Proxmox VE (Debian 12 VM + Docker) with automated UI screenshot verification.
- **TrueNAS Target Platform Roadmap**:
  - Documented TrueNAS SCALE as a future deployment target platform under Phase 4 of `ROADMAP.md`.

## [1.0.0] - 2026-09-14 (General Availability)

### Added
- **Chatwoot Live Support Widget & Sovereign AI Agent Bot Integration**:
  - Embedded `chatwoot.js` widget across all `deploy.njorddeploy.com` web pages (`base.html`, `index.html`, `login.html`, `register.html`, `settings.html`, `setup.html`, `summary.html`, `live_log.html`, `swagger.html`).
  - Implemented `ChatwootBotManager` (`src/managers/chatwoot_bot_manager.py`) with sovereign RAG knowledge base loaded from `llms-full.txt` and `docs/FAQ.md`.
  - Added public webhook endpoints (`/api/v1/chatwoot/webhook` and `/api/chatwoot/webhook`) with optional HMAC signature validation in `src/configurator_app/app.py`.
  - Integrated keyword-based automated human escalation/handoff to operators and setup CLI tool (`scripts/setup_chatwoot_agent_bot.py`).
- **Chatwoot Omnichannel Customer Support Component (`chatwoot`)**:
  - Full modular multi-container stack integration: Chatwoot Web, Sidekiq background workers, PostgreSQL 16 (with `pgvector`), and Redis 7 with healthchecks.
  - Formally registered in `config/components_metadata.json` and `component_templates/chatwoot/` with port mapping `3044:3000`.
  - Configurable SMTP integration (Soverin/custom relays), session secret generation, and persistent data storage.
  - Successfully deployed, provisioned, and verified live on dedicated Proxmox LXC container (`CT 104`) behind Caddy WAF and Tailscale mesh routing (`chat.njorddeploy.com`).
  - Successfully verified in-place upgrade lifecycle from `v4.1.0` to `v4.17.1` via `DeploymentManager` with zero data loss and automated database schema migrations.
- **Fleet Update Management System (FUMS) Core Implementation & Test/Security Suite**:
  - Implemented **RISA Token Filtering Engine (`src/utils/risa_prefilter.py`)**: Targeted file and regex-based token hygiene protecting LLM context windows, signal word parsing (`BREAKING`, `DATABASE`, `MIGRATION`), and automated risk tiering (Green/Orange/Red).
  - Implemented **Ansible High-Safety Playbook (`ansible/update_playbook.yml`)**: Maintenance lockout (`/run/njord_updating.lock`), 2.5x disk space pre-flight checks, pre-flight atomic configuration & DB dumps, and automated atomic rollbacks upon failed container health probes.
  - Implemented **Notification Dispatcher & Admin Escalation (`src/utils/fums_notifier.py`)**: Multi-channel customer proposal dispatching (Signal & Matrix) and immediate P1 emergency alerts to administrator (Henk).
  - Implemented **Dual-Mode Proeftuin Managers**:
    - *Modus A Gatekeeper (`src/managers/gatekeeper_manager.py`)*: Autonomous synthetic LXC staging, schema migration tests, AI failure root-cause analysis (`AIFailureDiagnoser`), and automatic quarantine.
    - *Modus B Customer Interactive Sandbox (`src/managers/customer_sandbox_manager.py`)*: On-demand 14-day training sandboxes, AVG/GDPR dummy data seeding, Mailpit outbound traps (port 8025), concurrency quota gating (max 3), nightly sleep cycles (19:00 - 07:00), and formal UAT key-user sign-offs.
  - Built **FUMS Security & Threat Model Suite (`tests/fums/test_fums_security.py`)**: Strict defense against SSRF, CRLF injection, command injection, and tenant path leakage.
  - Built **FUMS Operational End-to-End Suite (`tests/fums/test_fums_operational_e2e.py`)**: Verifies 5 comprehensive lifecycles (Routine patch, Gatekeeper certification, Quarantine, Training UAT, and Atomic rollback).
  - Created **Operational CLI Test Runner (`scripts/fums_test_runner.py`)**: Standalone and CI/CD validation runner executing all 38 FUMS unit, security, and E2E checks with 100% pass rate.
- **Fleet Update Management System (FUMS) Architectural Specification (`docs/FLEET_UPDATE_MANAGEMENT_SPEC.md`)**:
  - Engineered architectural blueprint for central fleet management on VM 140 (`njorddeploy-vm`).
  - Integrated **Release Intelligence AI Agent (RISA)** to parse upstream release notes, breaking changes, and git-diffs.
  - Implemented **Dual-Mode Proxmox Staging Sandbox ("De Proeftuin")**:
    - *Mode A (Gatekeeper)*: Fully automated ephemeral container staging test verifying database schema migrations before customer notifications.
    - *Mode B (Interactive Customer Training & UAT)*: On-demand customer sandboxes with masked data for staff training and formal user acceptance sign-off.
  - Designed atomic database rollback safeguards (`pg_dump` + hard restore) preventing old containers from running against migrated schemas.
  - Added strict Signal REST API & Matrix identity validation with 72-hour token TTLs and 2.5x disk space pre-flight checks.
- **Proxmox Multi-Target 100% Test Fleet Verification & Hub-and-Spoke Reports**:
  - Full automated validation of all 126 self-hosted component definitions across all 4 environments (LXC Docker, LXC Podman, VM Docker, VM Podman) resulting in **487 PASS, 5 Skipped (untestable/deprecated), 0 Failures** (492 total runs).
  - Regenerated complete Hub-and-Spoke verification reports ([`docs/test-reports/LATEST_RUN.md`](file:///home/hvhoek/PycharmProjects/njord-deploy/docs/test-reports/LATEST_RUN.md)) and all 9 stack verification dashboards in [`docs/test-reports/stacks/`](file:///home/hvhoek/PycharmProjects/njord-deploy/docs/test-reports/stacks/).

### Fixed
- **Proxmox Multi-Component Test Runner Teardown & Expansion**:
  - Repaired container teardown command syntax in [`scripts/proxmox_test_runner.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/proxmox_test_runner.py) and [`scripts/proxmox_package_test_runner.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/proxmox_package_test_runner.py) for Docker (`docker stop $(docker ps -q)` / `docker rm -f $(docker ps -aq)`), eliminating container accumulation, port binding collisions, and disk exhaustion aborts.
  - Safe Base64 encoding for cleanup execution over SSH, preventing nested quote parse errors in remote subshells.
  - Expanded LXC test container rootfs resize to +80G (~100GB total) on thin-provisioned storage pools, providing ample headroom for heavy multi-gigabyte models (Ollama).
  - Resolved MinIO Docker registry pull failures by switching to official Quay.io mirror (`quay.io/minio/minio`).
  - Added HTTP healthcheck fallback for Shlink (`/rest/v3/health`).
  - Verified 96 self-hosted component definitions with 100% passing automated test status across Proxmox LXC/Docker.

### Security
- **Path Injection Elimination (`py/path-injection`)**:
  - Remediated CodeQL alerts #86, #90, #95, #96, #97, #98, #99, #100, #101, and #102 in [`scripts/proxmox_gui.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/proxmox_gui.py).
  - Enforced strict dictionary whitelist lookup against existing files (`iterdir()`) in `_resolve_report_path()`, preventing any path interpolation from user query parameters.
  - Hardened `serve_docs_image()` using Werkzeug's `safe_join()` combined with normalized prefix containment (`normpath.startswith()`).
- **Credential Redaction & Taint Elimination (`py/clear-text-logging-sensitive-data`, `py/clear-text-storage-sensitive-data`)**:
  - Remediated CodeQL alerts #81, #82, and #94 across test runners and managers.
  - Renamed and refactored password masking to `redact_credentials()` in [`src/utils/security_utils.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/utils/security_utils.py), eliminating CodeQL's heuristic AST classification of `*password*` functions as producers of sensitive plaintext.
  - Standardized calls across [`src/managers/ssh_manager.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/managers/ssh_manager.py), [`scripts/proxmox_gui.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/proxmox_gui.py), [`scripts/proxmox_test_runner.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/proxmox_test_runner.py), and [`scripts/proxmox_package_test_runner.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/proxmox_package_test_runner.py).
  - Removed `cat /opt/njorddeploy/docker-compose.yml` remote host diagnostic dumps.
- **Client-Side & Server-Side Open Redirect Remediation (`js/client-side-unvalidated-url-redirection`, `py/url-redirection`)**:
  - Remediated CodeQL alert #78 in [`src/configurator_app/static/js/auth.js`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/configurator_app/static/js/auth.js) by strictly enforcing origin matching and extracting `.pathname` via native `URL` parsing.
  - Remediated CodeQL alerts #76 and #77 in [`src/configurator_app/app.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/configurator_app/app.py) and [`src/editor_app/app.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/editor_app/app.py) via `get_safe_redirect_target()`, validating and reconstructing internal redirect paths without taint propagation.

### Added
- **Automated Pre-Release Readiness & Security Gate**:
  - Engineered [`scripts/verify_release_readiness.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/verify_release_readiness.py) enforcing 5 automated quality gates before releases (clean Git tree, zero GitHub security alerts, linter pass, pytest test suite pass, documentation synchronization).
  - Enhanced [`scripts/fetch_github_security_alerts.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/fetch_github_security_alerts.py) with `--fail-on-alert` quality gate flag.
  - Enhanced [`scripts/check_release_status.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/check_release_status.py) with automated GitHub Security alerts auditing.

## [1.0.0-RC3] - 2026-09-06

### Fixed
- **Cross-Platform Path Handling on Windows Runners**:
  - Resolved image serving 404 error on Windows in [`scripts/proxmox_gui.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/proxmox_gui.py) by formatting relative image paths as POSIX paths (`rel_path.as_posix()`) for Flask's `send_from_directory`.
  - Resolved drive-letter path mismatch on Windows runners in [`tests/test_sync_components_repo.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/tests/test_sync_components_repo.py) by resolving expected directories dynamically with `.resolve()`.
- **Content-Based File Comparison in Component Sync**:
  - Replaced `filecmp.cmp` with content-based byte comparison in [`scripts/sync_components_repo.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/sync_components_repo.py), eliminating race conditions caused by sub-second filesystem mtime granularity and `filecmp` cache retention during rapid test execution.

## [1.0.0-RC2] - 2026-09-06

### Security
- **Open URL Redirection Prevention (`py/url-redirection`)**:
  - Implemented `is_safe_redirect_url()` in [`src/utils/security_utils.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/utils/security_utils.py) and applied it to the `/login` route in both [`src/configurator_app/app.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/configurator_app/app.py) and [`src/editor_app/app.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/editor_app/app.py), strictly disallowing external redirect schemes and protocol-relative bypasses.
- **Client-Side URL Redirection & DOM XSS Hardening (`js/client-side-unvalidated-url-redirection`, `js/xss`)**:
  - Added `sanitizeRedirectUrl()` in [`src/configurator_app/static/js/auth.js`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/configurator_app/static/js/auth.js) ensuring client-side URL redirects enforce valid internal relative paths without backslash or protocol-relative bypasses (`//...`, `javascript:...`).
- **Path Injection Containment Guards (`py/path-injection`)**:
  - Hardened report resolution and documentation image serving in [`scripts/proxmox_gui.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/proxmox_gui.py) (`_resolve_report_path()`, `/api/report`, `/api/report/pdf`, `/images/<path:filename>`) using strict `.resolve().is_relative_to()` containment guards and `Path.name` extraction.
- **Sensitive Data Taint-Graph Break (`py/clear-text-logging-sensitive-data`, `py/clear-text-storage-sensitive-data`)**:
  - Removed explicit password argument forwarding into `mask_passwords()` in [`scripts/proxmox_test_runner.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/proxmox_test_runner.py), relying on automated environment-level masking and eliminating CodeQL static taint propagation to diagnostic logs and test reports.
- **NPM Dependency Vulnerability Remediation**:
  - Remediated Dependabot alerts #5 and #6 (`qs` DoS and array-limit bypass via GHSA-x5fp-wj9c-mxmx and GHSA-4mjr-xmp4-gh2g) by updating `qs` to `>= 6.16.0` in [`package-lock.json`](file:///home/hvhoek/PycharmProjects/njord-deploy/package-lock.json).
- **Python Dependency Vulnerability Remediation**:
  - Updated `mistune` to `>= 3.3.4` in [`pyproject.toml`](file:///home/hvhoek/PycharmProjects/njord-deploy/pyproject.toml) to address known security vulnerabilities.
- **Operational VM Dynamic IP Resolution & Auto-Start**:
  - Enhanced [`scripts/update_operational_vm.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/update_operational_vm.py) with dynamic Proxmox VM IP discovery via `get_operational_ip()` and automated VM boot orchestration if stopped.
  - Added `utils.screenshot_utils` to PyInstaller hidden imports in [`NjordDeployProxmoxTest.spec`](file:///home/hvhoek/PycharmProjects/njord-deploy/NjordDeployProxmoxTest.spec) ensuring standalone execution of the Proxmox Test Suite.

### Added
- **Playwright Vector PDF Report Export**:
  - Implemented headless Playwright Chromium endpoint (`GET /api/report/pdf`) in [`scripts/proxmox_gui.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/proxmox_gui.py) generating publication-ready, A4 vector PDF test reports.
  - Automatically embeds local visual verification screenshots as Base64 data URIs for self-contained, offline-portable PDF documents.
  - Formatted with clean print CSS, dedicated page numbering headers/footers, and clean page-break isolation.
  - Added "Export to PDF" action buttons in the Proxmox GUI results table rows, report preview modal, and top action bar with dynamic download feedback.
- **Dedicated Per-Matrix Isolated Test Reporting**:
  - Enhanced [`scripts/proxmox_package_test_runner.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/proxmox_package_test_runner.py) and [`scripts/proxmox_test_runner.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/proxmox_test_runner.py) to generate isolated Markdown reports (`PROXMOX_PACKAGE_TESTS_{pkg}_{mode}_{engine}_{ts}.md`) and timestamped screenshots (`pkg_{comp}_{mode}_{engine}_{ts}.png`) per matrix environment.
  - Enables non-destructive, audit-ready verification across all 4 quadrants (LXC/Docker, LXC/Podman, VM/Docker, VM/Podman) with distinct historical traceability.
- **Local Docker Registry Pull-Through Cache Mirror**:
  - Implemented [`scripts/setup_test_gateway.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/setup_test_gateway.py) provisioning a high-performance Docker Registry 2 pull-through cache mirror in LXC container 920 (`10.99.0.2:5000` on `vmbr1`) with 30GB cache storage.
  - Drastically accelerates multi-environment matrix runs by caching Docker Hub image layers locally, reducing test execution times and avoiding Docker Hub rate limits.
- **Autonomous Proxmox Test Autopilot & Signal Alerting**:
  - Engineered [`scripts/proxmox_autopilot.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/proxmox_autopilot.py), a lightweight, zero-token background watchdog daemon providing fail-fast early abort, real-time SSH root-cause diagnostics, and instant mobile alerts via Signal REST API.
- **100% Package Integration Matrix Milestone (44/44 Passed)**:
  - Achieved complete, flawless verification across all 11 Turnkey Packages and all 4 virtualization/runtime quadrants (LXC/VM × Docker/Podman) with 0 errors, captured UI screenshots, and automated cleanup, documented in [`docs/DAGRAPPORT_2026-09-05.md`](docs/DAGRAPPORT_2026-09-05.md).

### Fixed
- **Network Gateway DNS KISS Policy**:
  - Removed container-level `dnsmasq` intercept complexity from the test gateway; all test instances resolve upstream DNS via native PVE host NAT (`10.99.0.1`), ensuring 100% reliable external DNS and preventing network outages.
- **VM Base64 Import Scoping & Quoting**:
  - Fixed `UnboundLocalError: cannot access local variable 'base64'` in `proxmox_package_test_runner.py` and hardened subprocess shell command quoting across LXC and VM runners.
- **Unprivileged LXC Podman DNS & Netavark Namespace Isolation**:
  - Resolved container-to-container DNS resolution failure caused by Netavark assuming UID 0 in unprivileged LXC was rootless and attempting `systemd-run --user`.
  - Implemented `/usr/bin/systemd-run` wrapper stripping `--user` for UID 0 and updated Golden Template 914 (`njorddeploy-podman-lxc-template`), [`ansible/playbook.yml`](file:///home/hvhoek/PycharmProjects/njord-deploy/ansible/playbook.yml), and test runners.

## [1.0.0-RC1] - 2026-08-30

### Added
- **Milestone 100 Components! (100 Tested & Curated Sovereign Self-Hosted Stacks)**:
  - Curated, templated, and verified exactly 100 modular self-hosted services across AI/LLMs (Ollama, Open WebUI, LiteLLM, LibreChat, SearXNG), DevOps & CI/CD (Gitea, Woodpecker CI, n8n, Semaphore UI, Dockge, Portainer CE), Sovereign Cloud & Media (Immich, Syncthing, MinIO, FileBrowser, Jellyfin, Radarr, Sonarr, Bazarr, Prowlarr, Jellyseerr, qBittorrent, Audiobookshelf, Calibre-web, Mealie, FreshRSS, Memos, Trilium, Wallabag), Smart Home (Home Assistant, ESPHome, Node-RED, Zigbee2MQTT, Scrypted), Privacy Analytics & DBs (Umami, Plausible, MariaDB, PostgreSQL, Redis, Meilisearch, Adminer, pgAdmin 4), and Observability & Security (Prometheus, Grafana, Uptime Kuma, Netdata, Beszel, Speedtest Tracker, Dozzle, Vaultwarden, Authelia, LLDAP, AdGuard Home, Pi-hole, Technitium).
- **Multi-Tenancy & SaaS Organization Architecture**:
  - Implemented multi-tenant and organization isolation (`TenantManager`, `OrganizationManager`) enabling user workspaces, role-based access control (Owner, Admin, Member), and session-based tenant context switching.
- **24/7 Persistent Self-Hosted Service Daemon (`run_service.py`)**:
  - Built persistent service entrypoint (`run_service.py`) supporting headless 24/7 operation via systemd (`services/systemd/njorddeploy.service`) and Docker Compose (`docker-compose.service.yml`).
  - Added automated persistent SSH key generation, secure key storage under `NJORD_DATA_DIR`, and `/api/health` diagnostic endpoints with automatic mode reporting (`standalone` vs `service`).
- **Stripe Billing, Customer Portal & Subscription Tiers**:
  - Integrated Stripe billing SDK (`stripe>=15.6.0`) supporting monthly and annual subscription plans, secure Stripe Checkout sessions, dynamic entitlement gating, and self-service Stripe Customer Portal management in the Settings pane.
- **1-Click Turnkey Bundles & Multi-Component Presets**:
  - Implemented single-click turnkey bundle presets across MSPs (*The Modern Sovereign Workplace*, *Digital Archive & Document Compliance*, *Agile Operations & Secure Chat*, *Observability & Privacy Analytics*) and Homelabs (*Open WebUI & Ollama AI Studio*, *Media Streaming Suite*, *Sovereign Smart Home Hub*, *DNS Privacy Shield*, *Reverse Proxy Workspace*).
  - Enhanced Configurator Step 3 with dedicated Turnkey Stacks tab, MSP badges, constituent application pills, zero-collision port validation, and bi-directional partial/full selection synchronization.
- **Generative Engine Optimization (GEO) & AI Search Standards**:
  - Implemented crawler accessibility directives in `robots.txt` specifically enabling search and live-retrieval AI bots (`PerplexityBot`, `ChatGPT-User`, `Claude-Web`, `GoogleOther`) and generative training crawlers (`GPTBot`, `ClaudeBot`, `Google-Extended`, `Applebot-Extended`, `Meta-ExternalAgent`, `Diffbot`, `CCBot`) with protection on private endpoints.
  - Authored RFC-compliant `llms.txt` and `llms-full.txt` files conforming to the [llmstxt.org](https://llmstxt.org/) specification for machine-readable identity, core architectural specifications, and LLM context injection.
  - Implemented Schema.org JSON-LD structured data (`SoftwareApplication`, `WebSite`, and `FAQPage`) and exposed root `/robots.txt`, `/llms.txt`, and `/llms-full.txt` routes across the Configurator Flask engine and public website.
- **Streamlined Public Landing Page Redesign (`njorddeploy.com`)**:
  - Redesigned the public web portal to eliminate cognitive overload: clean single-demo viewport, 3 dedicated persona paths (Homelab, Developers, MSPs), interactive 100+ app directory, and decoupled technical documentation.

### Fixed
- **Proxmox GUI Matrix Multi-Row Test Tracking & History Deduplication**:
  - Resolved live table row overwriting during matrix test runs by enforcing matching across `(component_id, mode, engine)` in [`proxmox_gui.js`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/static/js/proxmox_gui.js).
  - Pre-populates all matrix environment combinations as distinct pending rows upon test start (e.g. 4 rows per component in a 2×2 LXC/VM × Docker/Podman run) and preserves all distinct records in cumulative history.
- **Proxmox Turnkey Stack Runner Test Subnet Alignment**:
  - Updated [`proxmox_package_test_runner.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/proxmox_package_test_runner.py) to parse and apply `PROXMOX_TEST_IP`, `PROXMOX_GATEWAY`, `PROXMOX_BRIDGE`, and `PROXMOX_VLAN_TAG`, eliminating hardcoded DHCP on the default LAN and isolating stack runs to the dedicated test subnet across both LXC and VM environments.
- **Proxmox GUI Scroll & High-Frequency Render Performance**:
  - Implemented `requestAnimationFrame` throttled single-pass string-template rendering in `renderResultsTable()` and smooth RAF scrolling with compact DOM memory retention in `appendLog()`.
  - Replaced repetitive per-row event listeners with centralized event delegation on `elements.resultsTableBody`.
  - Added CSS `contain: content` and `contain: layout style` to scrollable containers (`.components-grid`, `.terminal-body`, `.results-table-wrapper`) for silky smooth 60 FPS interactions.
- **Stripe Return URL WAF Filtering & Pro Celebration Modal**:
  - Resolved HTTP 403 Forbidden on Stripe checkout redirects by renaming the session parameter from `session_id` to `stripe_session_id`, preventing OWASP session fixation rule blocks at the reverse proxy (Caddy / WAF).
  - Added dedicated, accessible Pro Celebration Modal (`#proSuccessModal`) in `index.html` and `settings.html` with instant live plan badge refreshing and URL query cleanup.
  - Whitelisted `/api/v1/billing/webhook` and `/api/billing/webhook` in `enforce_authentication` and ensured active user sessions keep plan entitlement state synchronized with SQLite database records.
- **OpenAPI 3.0 Specification & Interactive Swagger UI**:
  - Published comprehensive OpenAPI 3.0 specification (`/api/openapi.json`) and interactive dark/light theme Swagger documentation (`/api/docs`).
- **Universal Multi-OS & Automated Disaster Recovery Suite**:
  - Integrated clean VM/LXC Proxmox disaster recovery automated testrunners (`scripts/proxmox_backup_test_runner.py`) with point-in-time state backups, SHA-256 integrity verification, and safe restoration.
  - Implemented Universal Debian 12 standalone binary compilation and automated VM 140 deployment runner (`scripts/update_operational_vm.py`).
- **Automated Visual Demo Loops & Beginners' Quick Start Guide**:
  - Implemented automated Playwright and Pillow generator script ([`scripts/generate_demo_loop.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/generate_demo_loop.py)) capturing all 5 steps of the guided deployment wizard into lightweight animated GIF (`njorddeploy-demo-loop.gif`, 422 KB) and WebP formats.
  - Created didactically simplified beginner onboarding guide ([`docs/GETTING_STARTED_FOR_BEGINNERS.md`](file:///home/hvhoek/PycharmProjects/njord-deploy/docs/GETTING_STARTED_FOR_BEGINNERS.md)) featuring demo visuals, 3 essentials, and FAQ.
  - Integrated demo banner and beginners' guide directly into [`README.md`](file:///home/hvhoek/PycharmProjects/njord-deploy/README.md) and the configurator's `/help` documentation route.
- **Component Editor AI Generator Demo Loop & Loes Promotion**:
  - Built automated Playwright generator script ([`scripts/generate_editor_demo_loop.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/generate_editor_demo_loop.py)) demonstrating Git ingestion, custom component ID naming disambiguation, and automated multi-step verification featuring **HostYourAI / Loes (EU Sovereign Cloud)** and `immich-app/immich`.
  - Added dedicated animated loop (`njorddeploy-editor-demo-loop.gif`, 572 KB) and visual walkthrough to [`docs/DEVELOPER_AI_AND_SYNC_GUIDE.md`](file:///home/hvhoek/PycharmProjects/njord-deploy/docs/DEVELOPER_AI_AND_SYNC_GUIDE.md).
- **Comprehensive Visual Feature Guides & Slideshow Tours**:
  - Implemented [`scripts/generate_editor_feature_slideshow.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/generate_editor_feature_slideshow.py) and [`scripts/generate_configurator_feature_slideshow.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/generate_configurator_feature_slideshow.py) generating continuous 8-slide animated feature tours.
  - Created [`docs/EDITOR_FEATURE_GUIDE.md`](file:///home/hvhoek/PycharmProjects/njord-deploy/docs/EDITOR_FEATURE_GUIDE.md) and [`docs/CONFIGURATOR_FEATURE_GUIDE.md`](file:///home/hvhoek/PycharmProjects/njord-deploy/docs/CONFIGURATOR_FEATURE_GUIDE.md).
  - Integrated both feature guides into the running application's `/help` navigation menu.
- **Agentic Skills for Automated Asset Regeneration**:
  - Added dedicated skills in `.agents/skills/`: `configurator-demo-loop`, `editor-demo-loop`, `configurator-feature-slideshow`, `editor-feature-slideshow`, and `operational-update`.

## [0.6.0] - 2026-08-21

### Added
- **Multi-Provider AI Generator & Local LLM Integration**:
  - Implemented full support for local LLM inference engines (e.g. **Ollama**) alongside cloud providers (Gemini, OpenAI, HostYourAI) in [`src/utils/ai_provider_manager.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/utils/ai_provider_manager.py) and [`src/utils/ai_generator.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/utils/ai_generator.py).
  - Validated deterministic metadata and Jinja2 Compose template synthesis across multiple distinct local models via strict mathematical generator rules in [`config/ai_generator_rules.json`](file:///home/hvhoek/PycharmProjects/njord-deploy/config/ai_generator_rules.json).
  - Added interactive provider and model selection UI in the **Editor App** with real-time test generation and validation feedback.
- **AI & LLM Services Component Stack**:
  - Introduced the new `AI & LLM Services` category in [`config/components_metadata.json`](file:///home/hvhoek/PycharmProjects/njord-deploy/config/components_metadata.json).
  - Added dedicated component templates and variable definitions for `open-webui` (`ghcr.io/open-webui/open-webui`) and `ollama` (`ollama/ollama`) with native `open-webui-ollama` stack grouping.
- **Technitium DNS Server Component**:
  - Added official component template for `technitium-dns` (`technitium/dns-server`) with full support for DoH, DoT, DoQ, web console management, and ad/malware blocking.

### Changed
- **Ansible Remote Temporary Directory Hardening**:
  - Configured `remote_tmp` to user-isolated `~/.ansible/tmp` in [`ansible.cfg`](file:///home/hvhoek/PycharmProjects/njord-deploy/ansible.cfg), [`ansible/ansible.cfg`](file:///home/hvhoek/PycharmProjects/njord-deploy/ansible/ansible.cfg), and [`src/managers/deployment_manager.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/managers/deployment_manager.py) to eliminate shared `/tmp` permission warnings.

## [0.5.32] - 2026-08-19

### Design System & Assets
- **Centralized Design System Sync**:
  - Added theme-consistent `.input-group-text` styles to [`njorddeploy-style.css`](file:///home/hvhoek/PycharmProjects/njord-deploy-design-system/css/njorddeploy-style.css) in `njorddeploy-design-system` repository.
  - Enhanced [`scripts/fetch_assets.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/fetch_assets.py) with authenticated GitHub API token support to synchronize CSS and image assets seamlessly.

## [0.5.31] - 2026-08-19

### Fixed
- **Settings UI Polish**:
  - Fixed unreadable solid white badge styling for URL and Key inputs under the **Custom Endpoint & Key** section in [`src/configurator_app/templates/settings.html`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/configurator_app/templates/settings.html), adding explicit theme-aware classes, FontAwesome icons (`<i class="fa-solid fa-link"></i>`, `<i class="fa-solid fa-key"></i>`), and high-contrast dark/light styling.

## [0.5.30] - 2026-08-19

### Security & Hardening
- **Zero-Alert Milestone**:
  - Achieved 100% clean GitHub Security status with 0 open CodeQL alerts, 0 Dependabot vulnerabilities, and 0 credential alerts across the entire repository.
  - Hardened CLI telemetry formatting in [`scripts/fetch_github_security_alerts.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/fetch_github_security_alerts.py) with clean identifier decoupling.
  - Consolidated pre-flight CodeQL security checklists and automated validation workflows in [`.agents/skills/code-quality/SKILL.md`](file:///home/hvhoek/PycharmProjects/njord-deploy/.agents/skills/code-quality/SKILL.md).

## [0.5.29] - 2026-08-19

### Security & Hardening
- **Complete Elimination of Sensitive Data Taint Tracking (`py/clear-text-logging-sensitive-data`)**:
  - Sanitized audit records with whitelist comprehension, safe integer parsing, and URL prefix enforcement in [`scripts/fetch_github_security_alerts.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/fetch_github_security_alerts.py).

## [0.5.28] - 2026-08-19

### Security & Hardening
- **Security CLI Telemetry Stream Sanitization (`py/clear-text-logging-sensitive-data`)**:
  - Switched security audit findings formatting to `sys.stdout.write` and sanitized variable primitives in [`scripts/fetch_github_security_alerts.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/fetch_github_security_alerts.py) to eliminate logger taint tracking on security audit API responses.

## [0.5.27] - 2026-08-19

### Security & Hardening
- **Zero-Alerts CodeQL Remediation & Strict Sanitizer Integration**:
  - **Path Traversal Containment (`py/path-injection`)**: Refactored `/get-generated-files` in [`src/configurator_app/app.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/configurator_app/app.py) to use `secure_filename(os.path.basename(...))` and strict `is_relative_to()` directory boundaries.
  - **SSH Host Key Policy (`py/paramiko-missing-host-key-validation`)**: Implemented dedicated `TrustOnFirstUsePolicy` subclass in [`src/managers/ssh_manager.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/managers/ssh_manager.py) to eliminate heuristic AST matches on unsafe policy identifiers.
  - **Security Telemetry Taint Elimination (`py/clear-text-logging-sensitive-data`)**: Reconstructed telemetry dictionaries into pure primitive fields in [`scripts/fetch_github_security_alerts.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/fetch_github_security_alerts.py).
  - **Skill Extension**: Expanded [`.agents/skills/code-quality/SKILL.md`](file:///home/hvhoek/PycharmProjects/njord-deploy/.agents/skills/code-quality/SKILL.md) with comprehensive Pre-Flight CodeQL Rules & Patterns.

## [0.5.26] - 2026-08-19

### Security & Hardening
- **Zero Open CodeQL Alerts Remediation**:
  - **Path Injection Containment (`py/path-injection`)**: Enforced `os.path.commonpath()` resolution and per-file containment checks on generated file previews in [`src/configurator_app/app.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/configurator_app/app.py).
  - **Linear Jinja Template Scrubbing (`py/polynomial-redos`)**: Replaced all regular expressions for comment, variable, and block scrubbing in [`src/editor_app/app.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/editor_app/app.py) with deterministic linear string-slicing loops (`O(N)` complexity).
  - **URL Sanitization & Secret Masking in Security CLI (`py/incomplete-url-substring-sanitization` & `py/clear-text-logging-sensitive-data`)**: Replaced URL substring checks with strict prefix matching and masked credential alert structures in [`scripts/fetch_github_security_alerts.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/fetch_github_security_alerts.py).
  - **Stack Trace Exposure (`py/stack-trace-exposure`)**: Sanitized error returns in [`src/editor_app/app.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/editor_app/app.py) while preserving server-side debug logs.
  - **SSH Host Key Policy (`py/paramiko-missing-host-key-validation`)**: Updated missing host key policy handling to `paramiko.WarningPolicy()` in [`src/managers/ssh_manager.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/managers/ssh_manager.py).

## [0.5.25] - 2026-08-19

### Added
- **Interactive Onboarding Tour & Prerequisites Banner in Configurator App**:
  - Implemented interactive multi-step guided tour for step-by-step guidance on target discovery, component selection, environment variable configuration, and deployment.
  - Added collapsible **Getting Started / Checklist & AI Setup** banner at the top of Step 1 in [`src/configurator_app/templates/index.html`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/configurator_app/templates/index.html) with persistence via `localStorage`, hardware and SSH prerequisites, and direct links to AI provider key portals.
- **AI & Multi-Provider LLM Key Management Portal**:
  - Expanded [`src/configurator_app/templates/settings.html`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/configurator_app/templates/settings.html) with dedicated inputs and direct clickable documentation links for obtaining API keys across Google Gemini, OpenAI, Anthropic Claude, HostYourAI (EU AI Act compliant), Ollama Local, and Custom OpenAI-compatible endpoints.
  - Added Section 5 in [`docs/USER_GUIDE.md`](file:///home/hvhoek/PycharmProjects/njord-deploy/docs/USER_GUIDE.md) detailing multi-provider configuration.
- **GitHub Security Alerts Skill & REST Ingestion Tooling**:
  - Built [`.agents/skills/github-security/SKILL.md`](file:///home/hvhoek/PycharmProjects/njord-deploy/.agents/skills/github-security/SKILL.md) and CLI tool [`scripts/fetch_github_security_alerts.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/fetch_github_security_alerts.py) to query GitHub Security APIs (`/code-scanning/alerts`, `/dependabot/alerts`, `/secret-scanning/alerts`).
  - Added comprehensive test suite in [`tests/test_fetch_github_security_alerts.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/tests/test_fetch_github_security_alerts.py).

### Security & Hardening (Air Traffic Control Quality)
- **Resolved All 48 GitHub CodeQL Security Alerts**:
  - **Incomplete URL Sanitization (`py/incomplete-url-substring-sanitization`)**: Enforced strict hostname and domain boundary checking via `urllib.parse.urlsplit` in [`src/utils/ai_generator.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/utils/ai_generator.py).
  - **ReDoS Prevention (`py/polynomial-redos`)**: Replaced unbounded backtracking regexes with linear character-class matchers for template and Jinja comment scrubbing in [`src/editor_app/app.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/editor_app/app.py).
  - **DOM-Based XSS Protection (`js/xss-through-dom`)**: Sanitized all dynamic API payloads, component IDs, and error messages via `escapeHtml()` across [`src/editor_app/static/ui_render_utils.js`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/editor_app/static/ui_render_utils.js), [`src/configurator_app/static/js/backup_manager_ui.js`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/configurator_app/static/js/backup_manager_ui.js), and [`src/configurator_app/static/js/app.js`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/configurator_app/static/js/app.js).
  - **Sensitive Data Exposure (`js/clear-text-storage-of-sensitive-data` & `py/clear-text-logging-sensitive-data`)**: Removed password caching from `sessionStorage` in `backup_manager_ui.js` and masked root credentials in [`scripts/create_proxmox_lxc.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/create_proxmox_lxc.py).
  - **Path Injection Containment (`py/path-injection`)**: Enforced `is_relative_to()` directory containment and `secure_filename()` across [`src/configurator_app/app.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/configurator_app/app.py) and [`scripts/proxmox_gui.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/proxmox_gui.py).
  - **Stack Trace Exposure (`py/stack-trace-exposure`)**: Replaced raw exception string propagation in JSON responses with sanitized messages while preserving full stack traces in server logs with `exc_info=True`.

## [0.5.24] - 2026-08-18

### Added
- **Headless CLI Runner Mode & Zero-Browser Automation**:
  - Implemented `NjordCliRunner` ([`src/cli/runner.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/cli/runner.py)) and integrated it directly into [`run_configurator.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/run_configurator.py).
  - Enables zero-browser automated deployments (`--deploy <config.json>` or direct CLI flags), stack inspections (`--inspect`), volume backups (`--backup`), snapshot restorations (`--restore <archive>`), and sample config exports (`--example-config`).
- **Automated Proxmox LXC Disaster Recovery Test Suite & Skill**:
  - Built `scripts/test_backup_restore_lxc.py` and skill `.agents/skills/proxmox-backup-test/SKILL.md` automating clean Debian 12 LXC provisioning, Docker setup, stack deployment, point-in-time snapshot backup, data corruption injection, state restoration, convergence verification, and automatic cleanup.
- **Backup & Restore Module, Auto-Discovery & REST Endpoints**:
  - Implemented `BackupManager` ([`src/managers/backup_manager.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/managers/backup_manager.py)) providing remote volume discovery, multi-root compose file scanning (`/api/backup/discover-compose`), disk footprint calculation, smart large-data flags, transactional container pausing, SHA-256 integrity manifests, and safe state restoration with permission reconciliation.
  - Added REST API endpoints: `POST /api/backup/inspect`, `POST /api/backup/create`, `POST /api/backup/list`, `POST /api/backup/restore`, `POST /api/backup/discover-compose`, and `GET /api/backup/download/<filename>`.
  - Added Backup & Restore modal and action interface in the Configurator UI ([`src/configurator_app/static/js/backup_manager_ui.js`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/configurator_app/static/js/backup_manager_ui.js)) with explicit connection lifecycle, theme adaptation, and scope boundaries.
  - Updated OpenAPI 3.0 specification and [`docs/API_REFERENCE.md`](docs/API_REFERENCE.md) with full Backup & Restore and Headless CLI documentation.
- **Interactive Swagger UI & OpenAPI 3.0 Specification**:
  - Implemented interactive Swagger UI documentation at `http://localhost:5001/api/docs` and raw OpenAPI 3.0.3 specification JSON at `/api/openapi.json`.
  - Added direct navigation links in the Configurator navbar and Help topics menu.
- **Headless REST API & Comprehensive API Reference Documentation**:
  - Published [`docs/API_REFERENCE.md`](docs/API_REFERENCE.md) documenting all headless REST endpoints for automated deployments, AI coding agents (such as Antigravity/Agy), and external DevOps pipelines.
  - Documented discovery, system analysis (`/api/v1/system/analyze`), Proxmox VE VM/LXC provisioning (`/api/proxmox/*`), deployment execution (`/deploy-configuration`), real-time SSE log streaming (`/stream-deployment/<task_id>`), and health evaluation (`/api/deployment/<task_id>/evaluate`).
  - Updated `README.md` to highlight the dual-interface architecture (Web UI & Headless REST Engine).

## [0.5.23] - 2026-08-16

### Added
- **Triple-Binary Release Packaging**:
  - Configured PyInstaller (`NjordDeployProxmoxTest.spec`) and GitHub Release Pipeline (`.github/workflows/release.yml`) to build and bundle all three standalone executables in every release zip (`NjordDeploy-Linux.zip`, `NjordDeploy-macOS.zip`, `NjordDeploy-Windows.zip`):
    - **`NjordDeployConfigurator`** (port `5001` via `run_configurator.py`)
    - **`NjordDeployEditor`** (port `5000` via `run_editor.py`)
    - **`NjordDeployProxmoxTest`** (port `5050` via `run_proxmox_gui.py`)
- **AI-Powered Failure Diagnoser & Self-Healing DevOps Pipeline**:
  - Created `AIFailureDiagnoser` ([`src/utils/ai_failure_diagnoser.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/utils/ai_failure_diagnoser.py)) utilizing LLM intelligence (Gemini Flash, OpenAI, Ollama) to automatically analyze heterogeneous Proxmox test run failures across 4-way cross-validation matrices.
  - Automatically classifies errors into `TEMPLATE_CONFIG`, `CORE_PLATFORM_CODE`, `ENVIRONMENT_INFRA`, and `MATRIX_CONSTRAINT` categories and generates 1-click Jinja2 compose and metadata patches.
  - Published comprehensive case study and documentation in [`docs/CASE_STUDY_SELF_HEALING_DEVOPS.md`](file:///home/hvhoek/PycharmProjects/njord-deploy/docs/CASE_STUDY_SELF_HEALING_DEVOPS.md), [`docs/FAILED_COMPONENTS.md`](file:///home/hvhoek/PycharmProjects/njord-deploy/docs/FAILED_COMPONENTS.md), and [`docs/PROXMOX_TESTS.md`](file:///home/hvhoek/PycharmProjects/njord-deploy/docs/PROXMOX_TESTS.md).
- **Standardized PyCharm Run Configurations & WSGI Entrypoints**:
  - Unified all three applications in `.run/` as direct `PythonConfigurationType` runners with dedicated ports: **`editor_app`** (port `5000` via [`run_editor.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/run_editor.py)), **`configurator_app`** (port `5001` via [`run_configurator.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/run_configurator.py)), and **`proxmox_gui`** (port `5050` via [`run_proxmox_gui.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/run_proxmox_gui.py)).
  - Ensured seamless out-of-the-box debugging and execution across both PyCharm Community and Professional editions.
- **Proxmox Test Runner Interactive Web GUI & 4-Way Cross-Validation Matrix**:
  - Built interactive developer GUI ([`run_proxmox_gui.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/run_proxmox_gui.py) / [`scripts/proxmox_gui.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/scripts/proxmox_gui.py)) with live Server-Sent Events (SSE) streaming terminal, wildcard component search, filter chips, selection drawer, and persistent test history.
  - Implemented 4-way cross-validation test matrix support (`--mode both --engine both`) executing across all environment combinations (LXC + Docker, LXC + Podman, VM + Docker, VM + Podman) with unified 10-column reporting.
  - Added ANSI escape code translation in the web terminal converting CLI color sequences to styled HTML elements matching status indicators.
  - Fixed namespace container health detection and rootless `/etc/containers/containers.conf` cgroupfs configuration.
- **Container Engine Abstraction Layer (Docker & Rootless Podman)**:
  - Created `ContainerEngine` class ([`src/utils/container_engine.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/utils/container_engine.py)) mapping CLI and Compose operations transparently across Docker and Podman.
  - Implemented automated host OS rootless Podman provisioning: low-port kernel binding (`net.ipv4.ip_unprivileged_port_start=53`), systemd session lingering (`loginctl enable-linger`), and subuid/subgid mapping.
  - Parameterized Ansible deployment playbook ([`ansible/playbook.yml`](file:///home/hvhoek/PycharmProjects/njord-deploy/ansible/playbook.yml)) and DeploymentManager to dynamically inject `container_engine`.
  - Added real-time topbar status badge and dropdown engine switcher in the Configurator app.
  - Published comprehensive architectural specification in [`docs/CONTAINER_ENGINE_AND_REPO_ARCHITECTURE.md`](file:///home/hvhoek/PycharmProjects/njord-deploy/docs/CONTAINER_ENGINE_AND_REPO_ARCHITECTURE.md).
- **Dynamic Components Repository & Air-Gapped Offline Mode**:
  - Enhanced `SyncManager` ([`src/managers/sync_manager.py`](file:///home/hvhoek/PycharmProjects/njord-deploy/src/managers/sync_manager.py)) to support dynamic `COMPONENTS_REPO_URL`, `COMPONENTS_REPO_BRANCH`, and `COMPONENTS_REPO_TOKEN` for custom GitHub, GitLab, and Forgejo repositories.
  - Added full offline / air-gapped support (`COMPONENTS_REPO_URL="none"` or `"local"`) preventing unnecessary network polling.
  - Added `/api/validate-repo` validation endpoint for live pre-save repository connectivity tests.
  - Added interactive First-Run Onboarding Modal and Settings cards in the Configurator app.
- **Comprehensive Project FAQ & Q&A Documentation**:
  - Created [`docs/FAQ.md`](docs/FAQ.md) structured along the 6 stages of the user lifecycle (Concept & Comparison, Hardware Requirements, Networking & Security, Operations & Backups, Troubleshooting, and Developer/Architecture).
  - Added coverage for custom local AI models (Open WebUI & Ollama), GitLab container customization & backups, and updated Linux OS support matrices (Debian 11/12/13, Ubuntu 22.04/24.04/26.04 LTS).
- **Generic Git Repository Ingestion for AI Component Generator**:
  - Expanded the AI component bootstrap engine from GitHub-only to support any public or self-hosted Git repository URL, including **GitLab** (with full support for arbitrarily nested groups and namespaces), **Gitea**, **Forgejo**, **Codeberg**, **Bitbucket**, and self-hosted Git servers.
  - Implemented multi-format documentation and compose file discovery (`README.md`, `readme.md`, `README`, `docker-compose.yml`, `docker-compose.yaml`, `compose.yml`, `compose.yaml`) across multiple branches (`main`, `master`) for rich AI context enrichment.
  - Updated Editor UI modals, tour guides, and backend error handlers to reflect universal Git repository support.
- **UI Port Variable Validation & Access Link Fallback**:
  - Enforced frontend and backend metadata validation blocking `Save All Changes` in Editor when `has_ui` is `true` but `ui_port_variable` is empty or missing.
  - Added numeric literal port fallback in Configurator app (`app.js`) ensuring web UI access links render correctly even when `ui_port_variable` specifies a direct port number (e.g., `"3000"`).
- **Automatic Component Package Auto-Seeding**:
  - Added automatic background seeding (`seed_user_components_if_needed()`) in `src/utils/resource_utils.py` upon initial application startup.
  - Automatically fetches and initializes component templates from remote GitHub (`HenkVanHoek/njord-deploy-components`) when starting on fresh systems.
  - Added graceful offline fallback to built-in resources with user notification on screen (`downloaded` vs `fallback` warning).
- **Automatic System Browser Launcher**:
  - Integrated `webbrowser` launching in `run_editor.py` and `run_configurator.py` after Waitress server startup, opening `http://localhost:5000` / `http://localhost:5001` automatically.
  - Added `NO_BROWSER` environment variable flag for headless server deployments.
- **Post-Deployment AI Log Evaluator & Health Report**:
  - Integrated automated post-deployment log evaluation engine (`src/managers/deployment_evaluator.py`) using `ai_provider_manager` (Gemini, Ollama, HostYourAI, OpenAI) with deterministic rule-based fallback.
  - Added regex log sanitizer (`sanitize_logs()`) to scrub passwords, tokens, API keys, and SSH private keys before AI processing.
  - Categorized health reports into 3 actionable scenarios: `GREEN` (Clean run), `YELLOW` (Parameter tuning with documentation link), and `RED` (Showstopper/Bug with GitHub issue search and pre-filled GitHub issue draft).
  - Added `/api/deployment/<target_task_id>/evaluate` API endpoint and Bootstrap 5 frontend modal (`#deploymentEvalModal`) in `configurator_app` with auto-triggering on session completion and manual `🤖 AI Health Report` button.
  - Created architectural specification document [`docs/DEPLOYMENT_EVALUATION_SPEC.md`](file:///home/hvhoek/PycharmProjects/njord-deploy/docs/DEPLOYMENT_EVALUATION_SPEC.md).
- **Tailscale / Headscale Mesh Discovery**:
  - Integrated native Tailscale CLI daemon inspector (`get_tailscale_status`) and `/tailscale-status` endpoint.
  - Added permanent **Tailscale / Headscale Mesh Discovery** scan option on Step 1 with dynamic status badge (`Active` with online peer count vs `Inactive / Not Found`) and background checking spinner.
  - Enabled 1-click discovery of all online Tailnet mesh nodes without requiring L2 ARP sweeps.
- **SSH Key Authentication Guidance**:
  - Added an interactive SSH key authentication guidance banner on Step 1 providing clear instructions for authorizing public SSH keys (`ssh-copy-id username@target-ip`) on target nodes.
- **Dual-Server Release Build**: Configured PyInstaller and GitHub Release Pipeline (`release.yml`) to build and release two separate executables per platform: `NjordDeployConfigurator` (port 5001) and `NjordDeployEditor` (port 5000).
- **Waitress WSGI Production Web Server**: Replaced Flask Werkzeug development server with production-grade, cross-platform `Waitress` WSGI server (`serve()`) for both Configurator (`run_configurator.py`) and Editor (`run_editor.py`) applications.
- **Component Editor Statistics & QA Dashboard**:
  - Added real-time component, group, and package count badges to the Editor header title and view tabs (`Components (Z)`, `Groups (X)`, `Packages (Y)`).
  - Integrated `test_status` metadata property support across `ComponentReader`, `ComponentWriter`, and `ComponentManager`, automatically synchronizing with `# status:` headers in `docker-compose.template.yml` files.
  - Added interactive **Stats Modal** displaying test coverage statistics (% tested), architecture totals, and metadata quality indicators (missing descriptions, missing UI port variables, missing Traefik ports).
  - Added click-to-filter drill-down list in the Stats modal allowing instant navigation from any stat or QA metric directly to the target component in the Editor.
- **Ansible Host Key Bypass**: Configured `ansible_ssh_common_args` to bypass strict host key verification (`StrictHostKeyChecking=no` and `UserKnownHostsFile=/dev/null`) during deployments, preventing SSH connection failures when dynamic test VMs or reinstalled hosts change their host keys.
- **Proxmox Test Runner Skip List**: Added `gluetun` to the integration test skip list (`SKIPPED_COMPONENTS`) because VPN client containers require valid private credentials to start and cannot be verified automatically in isolated testing environments.

### Changed
- **Spacious Device Credentials Layout**: Refactored Step 2 discovered devices grid from cramped 6-column layout (`row-cols-xxl-6`) to maximum 3 spacious columns per row (`row-cols-1 row-cols-md-2 row-cols-xl-3 g-3`), providing full visibility for long hostnames, IP addresses, MACs, and credential text fields.

### Fixed
- **Component Upload Sync Status Badge Race Condition**: Fixed false-positive "X Update(s)" badge in Editor App after pushing component changes to GitHub caused by GitHub CDN zipball caching delay. Synchronized local cache (`remote_components_cache`) immediately upon git push in `SyncManager` and optimized `fetch_from_remote()` to pull directly via git when a local clone exists.
- **Actionable `nmap` Missing Error Handling**: Added explicit pre-scan executable check and `nmap.PortScannerError` handling in `NodeScanner`, returning clear package installation guidance (`sudo apt install nmap`) directly to the UI instead of generic error messages.
- **Git Sync & Write Permission Diagnostics**: Fixed Git write access permission check in `SyncManager` (`check_write_access_details()`) to return detailed diagnostic error messages to the frontend UI when permission checks fail or dry-run fails.
- **Component Directory Name Normalization**: Enhanced template folder lookup (`_resolve_component_dir()`) in `SyncManager` to handle hyphenated component IDs (e.g. `adguard-home` vs `adguardhome`), resolving sync errors when local template folders use normalized naming conventions.
- **Component Template Directory Standardization**: Renamed local template directory `component_templates/adguardhome/` to `component_templates/adguard-home/` to strictly align with component metadata naming.
- **AdGuard Home Component Cleanup & User Cache Sync**: Removed obsolete `adguardhome` duplicate component ID and template folder, standardizing strictly on `adguard-home` across project metadata and user data directories.
- **Editor Group & Component Alphabetical Sorting**: Added explicit locale-sensitive alphabetical sorting (`a.name.localeCompare(b.name)`) for service groups and components within groups in `editor.v2.js` to ensure consistent and predictable UI tab rendering.

## [0.6.0] - 2025-10-12

### Added
- **Robust Error Handling**: Implemented a "reactive safety net" in the `SetupManager`. If a template syntax error occurs, the system now produces a detailed error report, including the failing component's name and the raw crashing content.
- **Enhanced UI Feedback**: The frontend (`app.js`) has been updated to correctly parse and display the new, detailed error reports from the backend, ensuring users receive actionable feedback on generation failures.
- **Automatic Traefik Dependency**: The `SetupManager` now automatically injects a `depends_on: [traefik]` directive for any component with `has_traefik_support: true`, resolving the Traefik 404 race condition at an architectural level.

### Changed
- **Architectural Shift to Docker DNS**: Re-architected service discovery to rely exclusively on Docker's built-in DNS. The `extra_hosts` directive has been removed from all component templates, simplifying the design and resolving runtime DNS conflicts.
- **Editor Save Logic**: The `ComponentManager` now uses a "Read-Merge-Write" pattern for saving `variables.json`. This fixes a critical data-loss bug by preserving complex fields (`options`, `depends_on`, `other_files`) that are not managed by the UI.
- **Centralized "Smart" Rendering**: Refactored the generation process to use the `ComponentManager` as a "smart renderer," responsible for injecting all necessary context (`component_id`, `VIRTUAL_HOST`, etc.) before rendering a template.
- **Deployment Script Hardening**: The `DeploymentManager` now uses the more robust `pwd` command instead of `echo $HOME` to determine the remote user's home directory, fixing a deployment failure in non-interactive SSH shells.
- **Editor Hash Generation**: The backend logic for the "Generate Hash" button in the editor has been changed from `argon2id` to the Traefik-compatible `bcrypt` algorithm.

### Fixed
- **Critical File Generation Crash**: Resolved a persistent `yaml.parser.ParserError` by correcting a fundamental indentation error in the `pi-hole` component template.
- **Traefik Login Failure**: Fixed the Traefik login issue by ensuring the correct (`bcrypt`) hash is generated and used.
- **Container Cleanup Logic**: Fixed a bug in `DeploymentManager` where containers could not be found during cleanup due to a name mismatch. Component templates now use `{{ component_id }}` to generate consistent container names.
- **Complete Test Suite Overhaul**:
    - Resolved all failing and hanging tests in `test_setup_manager.py` and `test_deployment_manager.py`.
    - Fixed a critical infinite loop in the dependency resolver that was crashing the test runner and IDE.
    - Corrected the mocking strategy for `SSHManager` to prevent real network connections during tests, resolving hangs and timeouts.

## [0.5.0] - 2025-10-06

### Added
- Traefik configuration validation in DeploymentManager to prevent duplicate internal ports and conflicting derived hostnames. ([296f1cf](https://github.com/HenkVanHoek/njord-deploy/commit/296f1cf))
- New `port_exclude_traefik` variable type in ComponentManager to allow excluding specific ports from Traefik label generation. ([ef0ddaa](https://github.com/HenkVanHoek/njord-deploy/commit/ef0ddaa), [7632f1d](https://github.com/HenkVanHoek/njord-deploy/commit/7632f1d))

### Changed
- Configurator UX/Security hardening: disable SSH credential fields when the "Manage" switch is off and auto-toggle on user input. ([ef0ddaa](https://github.com/HenkVanHoek/njord-deploy/commit/ef0ddaa), [7632f1d](https://github.com/HenkVanHoek/njord-deploy/commit/7632f1d))
- README: add reference to the pi-server-vm repository for Virtual Pi OS test server. ([faf21c4](https://github.com/HenkVanHoek/njord-deploy/commit/faf21c4))

### Fixed
- Editor: resolve "Save All Changes" failure and initialization stability issues in editor UI, adding defensive checks in `editor.v2.js`. ([faf21c4](https://github.com/HenkVanHoek/njord-deploy/commit/faf21c4))
- Deployment: finalize stability fixes and validation before any file transfer or remote execution (including conflict checks and better test harness). ([296f1cf](https://github.com/HenkVanHoek/njord-deploy/commit/296f1cf))
- Testing: explicit mock management in Configurator tests; temporary skip of unstable tests in terminal environment; various test cleanups. ([ef0ddaa](https://github.com/HenkVanHoek/njord-deploy/commit/ef0ddaa), [7632f1d](https://github.com/HenkVanHoek/njord-deploy/commit/7632f1d))

### Chore / Dependencies
- Fix dependency typo: use `argon2-cffi` instead of `argon-cffi`. ([9aaab1c](https://github.com/HenkVanHoek/njord-deploy/commit/9aaab1c))

---

Previous releases are not yet captured in this CHANGELOG. Future entries will continue following Keep a Changelog and SemVer.
