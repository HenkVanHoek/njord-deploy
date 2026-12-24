// src/configurator_app/static/js/wizard/step1_discovery.js
// Step 0/1 welcome screen, discovery method tabs/radios, Tailscale check, and contextual help card.

import {
    clearAllWizardState,
    escapeHTML,
    getWizardElements,
    toggleProgressBarVisibility,
    updateLogoVisibility,
    updateWizardFooter,
    wizardState,
} from './state.js';
import { bindProxmoxControls, loadVmTemplates } from './step1_proxmox.js';
import {
    performExistingTargetScan,
    performLxcProvision,
    performNetworkScan,
    performVmOrNixosProvision,
} from './step1_provision.js';

const METHOD_HELP_MAP = {
    auto: {
        icon: 'fa-solid fa-wifi',
        title: 'Auto-Detect Local Subnet (L2 ARP Broadcast)',
        text: 'Scans your primary local subnet using L2 ARP broadcasts (nmap -sn -PR). Ideal for Raspberry Pi or SBCs connected directly to your local router.',
        snippet: 'ssh-copy-id pi@192.168.1.50',
    },
    manual: {
        icon: 'fa-solid fa-network-wired',
        title: 'Manual Subnet Scan (Custom CIDR)',
        text: 'Scans a custom IP range (e.g. 192.168.2.0/24 or 10.0.0.0/24). Use this if your target devices are on a separate VLAN, IoT network, or sub-router.',
        snippet: 'ssh-copy-id username@192.168.2.100',
    },
    direct: {
        icon: 'fa-solid fa-bullseye',
        title: 'Direct Target Deployment (IP / Hostname / MAC)',
        text: 'Directly connects to a specific IP (192.168.1.50 or Tailscale IP 100.x.y.z), local domain (my-server.local), or MAC address without scanning the network.',
        snippet: 'ssh-copy-id username@target-ip',
    },
    tailscale: {
        icon: 'fa-solid fa-diagram-project',
        title: 'Tailscale / Headscale Mesh Discovery',
        text: 'Automatically queries your local Tailscale daemon status to list all online nodes across your global overlay network. Bypasses L2 local subnet sweeps entirely.',
        snippet: 'ssh-copy-id username@100.x.y.z',
    },
    lxc: {
        icon: 'fa-solid fa-box',
        title: 'Automated Proxmox LXC Provisioning',
        text: 'Provisions a brand new Debian LXC container on your Proxmox VE server via API/SSH, automatically installs Docker Engine, and sets up root SSH access.',
        snippet: 'ssh-copy-id root@proxmox-host-ip',
    },
    vm: {
        icon: 'fa-solid fa-desktop',
        title: 'Automated Proxmox QEMU VM Cloning',
        text: 'Clones a clean Debian cloud-init master template on your Proxmox VE server, configures CPU/RAM/Disk, and boots up a brand-new QEMU Virtual Machine target.',
        snippet: 'ssh-copy-id debian@vm-ip',
    },
    nixos: {
        icon: 'fa-solid fa-snowflake',
        title: 'Automated NixOS Instance Provisioning',
        text: 'Clones your NixOS Proxmox VM template (e.g. VMID 915), allocates CPU/RAM/Disk, and connects via SSH as root without installing Debian/Docker.',
        snippet: 'ssh root@nixos-ip',
    },
    existing: {
        icon: 'fa-solid fa-server',
        title: 'Existing Proxmox VE Target Selection',
        text: 'Fetches existing LXC containers and VMs from your Proxmox server, allowing you to select and auto-start an existing target for service deployment.',
        snippet: 'ssh-copy-id root@target-ip',
    },
};

function buildDeepLinkBanner() {
    try {
        const urlParams = new URLSearchParams(window.location.search);
        const targetPkg =
            urlParams.get('package') ||
            urlParams.get('pkg') ||
            urlParams.get('stack') ||
            urlParams.get('preset');
        const loesBanners = {
            'loes-ai-studio': {
                title: 'Loes.ai Sovereign AI Studio',
                desc: 'Open WebUI, LiteLLM, Speaches spraakherkenning en SearXNG websearch worden direct klaargezet.'
            },
            'loes-team-chat': {
                title: 'Loes.ai Team & MCP Workspace',
                desc: 'LibreChat multi-user workspace en LiteLLM EU gateway worden direct klaargezet voor installatie.'
            },
            'loes-doc-rag': {
                title: 'Loes.ai Document & Knowledge RAG',
                desc: 'AnythingLLM privé document-chat (LanceDB + CPU embeddings) en LiteLLM worden direct klaargezet.'
            },
            'loes-agent-workflows': {
                title: 'Loes.ai AI Agents & Workflows',
                desc: 'n8n workflow automation en LiteLLM EU gateway worden direct klaargezet voor installatie.'
            }
        };
        if (targetPkg && Object.prototype.hasOwnProperty.call(loesBanners, targetPkg)) {
            const banner = loesBanners[targetPkg];
            return `
                <div class="alert alert-primary border-primary d-flex align-items-center mb-4 text-start shadow-sm mx-auto" style="max-width: 500px;" role="alert">
                    <div class="p-2 bg-primary bg-opacity-10 rounded-circle me-3 d-flex align-items-center justify-content-center" style="width: 48px; height: 48px;">
                        <i class="fa-solid fa-brain text-primary fs-4"></i>
                    </div>
                    <div class="flex-grow-1">
                        <span class="badge bg-primary text-white mb-1"><i class="fa-solid fa-wand-magic-sparkles me-1"></i>1-Click Turnkey Stack</span>
                        <h6 class="alert-heading mb-0 fw-bold">${banner.title}</h6>
                        <p class="small text-muted mb-0">${banner.desc}</p>
                    </div>
                </div>`;
        }
        if (targetPkg) {
            return `
                <div class="alert alert-primary border-primary d-flex align-items-center mb-4 text-start shadow-sm mx-auto" style="max-width: 500px;" role="alert">
                    <i class="fa-solid fa-layer-group text-primary fs-3 me-3"></i>
                    <div class="flex-grow-1">
                        <span class="badge bg-primary text-white mb-1">1-Click Turnkey Stack</span>
                        <h6 class="alert-heading mb-0 fw-bold">${escapeHTML(targetPkg)}</h6>
                        <p class="small text-muted mb-0">Stack automatisch voorgeselecteerd via directe link.</p>
                    </div>
                </div>`;
        }
    } catch (e) {
        console.warn('URL deep link parse warning in Step 1:', e);
    }
    return '';
}

function buildStep1Markup(savedSubnet, deepLinkBanner) {
    return `
        <div class="text-center">
            <div class="mb-4 logo-container">
                <img src="/static/images/njorddeploy-icon512x512.png" alt="NjordDeploy Logo" class="logo-light" style="width: 300px; height: 300px;">
                <img src="/static/images/njorddeploy-icon512x512-dark.png" alt="NjordDeploy Logo" class="logo-dark" style="width: 300px; height: 300px;">
            </div>
            <h2 class="h4">Network Discovery</h2>
            <p class="text-muted small">We need to find supported single-board computers (Raspberry Pi, Orange Pi, ODROID, Radxa, or Pine64) on your network to begin.</p>
            ${deepLinkBanner}
            <div class="card card-body bg-light text-start mx-auto mb-4" style="max-width: 560px;">
                <ul class="nav nav-pills nav-fill mb-3 gap-1" id="discovery-method-tabs" role="tablist">
                    <li class="nav-item" role="presentation"><button class="nav-link active py-2 small fw-semibold" id="tab-discovery-network" data-bs-toggle="pill" data-bs-target="#pane-discovery-network" type="button" role="tab" aria-controls="pane-discovery-network" aria-selected="true"><i class="fa-solid fa-wifi me-1"></i> Network Scan</button></li>
                    <li class="nav-item" role="presentation"><button class="nav-link py-2 small fw-semibold" id="tab-discovery-proxmox-new" data-bs-toggle="pill" data-bs-target="#pane-discovery-proxmox-new" type="button" role="tab" aria-controls="pane-discovery-proxmox-new" aria-selected="false"><i class="fa-solid fa-cloud-plus me-1"></i> New Proxmox</button></li>
                    <li class="nav-item" role="presentation"><button class="nav-link py-2 small fw-semibold" id="tab-discovery-proxmox-existing" data-bs-toggle="pill" data-bs-target="#pane-discovery-proxmox-existing" type="button" role="tab" aria-controls="pane-discovery-proxmox-existing" aria-selected="false"><i class="fa-solid fa-server me-1"></i> Existing Target</button></li>
                </ul>
                <div class="tab-content" id="discovery-method-tab-content">
                    <div class="tab-pane fade show active" id="pane-discovery-network" role="tabpanel" aria-labelledby="tab-discovery-network">
                        <div class="form-check mb-2"><input class="form-check-input" type="radio" name="scanMethod" id="autoDetectRadio" checked><label class="form-check-label fw-bold" for="autoDetectRadio"><strong>Auto-Detect (Recommended)</strong><span class="d-block small text-muted">Scans your current local subnet automatically.</span></label></div>
                        <div class="form-check mb-2"><input class="form-check-input" type="radio" name="scanMethod" id="manualScanRadio"><label class="form-check-label" for="manualScanRadio"><strong>Manual Subnet Scan</strong><span class="d-block small text-muted">Use this if you are on a different VLAN or VPN.</span></label></div>
                        <div class="mt-2 mb-3"><input type="text" id="manualSubnetInput" class="form-control" placeholder="e.g. 192.168.1.0/24" value="${escapeHTML(savedSubnet)}" disabled aria-label="Manual subnet input"></div>
                        <div class="form-check mb-2"><input class="form-check-input" type="radio" name="scanMethod" id="method_direct_ip" value="direct_ip"><label class="form-check-label" for="method_direct_ip"><strong>Direct IP / Hostname / MAC Deployment</strong><span class="d-block small text-muted">Target a specific host or local MAC address directly, bypassing standard discovery.</span></label></div>
                        <div class="mt-2 mb-3 d-none" id="direct_ip_input_container"><input type="text" class="form-control" name="direct_target_ip" id="direct_target_ip" placeholder="e.g., 100.121.216.150 or b8:27:eb:01:02:03" aria-label="Direct Target IP"></div>
                        <div class="form-check mb-1"><input class="form-check-input" type="radio" name="scanMethod" id="method_tailscale" value="tailscale" disabled><label class="form-check-label" for="method_tailscale"><strong><i class="fa-solid fa-network-wired me-1"></i> Tailscale / Headscale Mesh Discovery</strong><span class="badge bg-secondary ms-2" id="tailscale-status-badge"><i class="fa-solid fa-circle-notch fa-spin me-1"></i>Checking...</span><span class="d-block small text-muted">Automatically discover online nodes across your Tailscale / Headscale overlay network.</span></label></div>
                    </div>
                    <div class="tab-pane fade" id="pane-discovery-proxmox-new" role="tabpanel" aria-labelledby="tab-discovery-proxmox-new">
                        <div class="form-check mb-2"><input class="form-check-input" type="radio" name="scanMethod" id="method_proxmox_lxc" value="proxmox_lxc"><label class="form-check-label fw-bold" for="method_proxmox_lxc"><strong>Create New Proxmox LXC Target</strong><span class="d-block small text-muted">Provision a brand new LXC container on your Proxmox VE server automatically.</span></label></div>
                        <div class="mt-2 mb-3 d-none" id="proxmox_lxc_input_container"><div class="row g-2">
                            <div class="col-sm-12"><label for="lxc_hostname" class="form-label small mb-1">Container Name (Hostname)</label><input type="text" class="form-control form-control-sm" id="lxc_hostname" placeholder="e.g. njord-server"></div>
                            <div class="col-sm-6"><label for="lxc_cores" class="form-label small mb-1">CPU Cores</label><input type="number" class="form-control form-control-sm" id="lxc_cores" value="2" min="1"></div>
                            <div class="col-sm-6"><label for="lxc_memory" class="form-label small mb-1">RAM (MB)</label><input type="number" class="form-control form-control-sm" id="lxc_memory" value="4096" min="512"></div>
                            <div class="col-sm-6"><label for="lxc_storage_size" class="form-label small mb-1">Storage (GB)</label><input type="number" class="form-control form-control-sm" id="lxc_storage_size" value="20" min="5"></div>
                            <div class="col-sm-6"><label for="lxc_storage_name" class="form-label small mb-1">Storage Pool</label><input type="text" class="form-control form-control-sm" id="lxc_storage_name" value="local-lvm"></div>
                        </div></div>
                        <div class="form-check mb-2"><input class="form-check-input" type="radio" name="scanMethod" id="method_proxmox_vm" value="proxmox_vm"><label class="form-check-label fw-bold" for="method_proxmox_vm"><strong>Create New Proxmox VM Target</strong><span class="d-block small text-muted">Clone and provision a brand new QEMU VM from a Proxmox template.</span></label></div>
                        <div class="mt-2 mb-3 d-none" id="proxmox_vm_input_container"><div class="row g-2">
                            <div class="col-sm-6"><label for="vm_hostname" class="form-label small mb-1">VM Name (Hostname)</label><input type="text" class="form-control form-control-sm" id="vm_hostname" placeholder="e.g. njord-vm"></div>
                            <div class="col-sm-6"><label for="vm_template_select" class="form-label small mb-1">Source VM Template</label><div class="input-group input-group-sm"><select class="form-select form-select-sm" id="vm_template_select"><option value="">-- Load Templates --</option></select><input type="number" class="form-control form-control-sm" id="vm_template_manual" placeholder="VMID" style="max-width: 80px;"></div></div>
                            <div class="col-sm-6"><label for="vm_cores" class="form-label small mb-1">CPU Cores</label><input type="number" class="form-control form-control-sm" id="vm_cores" value="2" min="1"></div>
                            <div class="col-sm-6"><label for="vm_memory" class="form-label small mb-1">RAM (MB)</label><input type="number" class="form-control form-control-sm" id="vm_memory" value="4096" min="512"></div>
                            <div class="col-sm-6"><label for="vm_storage_name" class="form-label small mb-1">Storage Pool</label><input type="text" class="form-control form-control-sm" id="vm_storage_name" value="local-lvm"></div>
                            <div class="col-sm-6"><label for="vm_storage_size" class="form-label small mb-1">Storage Size (GB)</label><input type="number" class="form-control form-control-sm" id="vm_storage_size" value="32" min="10"></div>
                            <div class="col-sm-6"><label for="vm_username" class="form-label small mb-1">VM Username</label><input type="text" class="form-control form-control-sm" id="vm_username" value="debian"></div>
                        </div></div>
                        <div class="form-check mb-1"><input class="form-check-input" type="radio" name="scanMethod" id="method_proxmox_nixos" value="proxmox_nixos"><label class="form-check-label fw-bold" for="method_proxmox_nixos"><strong><i class="fa-solid fa-snowflake text-info me-1"></i> Create New NixOS Instance</strong><span class="d-block small text-muted">Clone and provision a declarative NixOS VM from your NixOS Proxmox template.</span></label></div>
                        <div class="mt-2 d-none" id="proxmox_nixos_input_container"><div class="row g-2">
                            <div class="col-sm-6"><label for="nixos_hostname" class="form-label small mb-1">NixOS Hostname</label><input type="text" class="form-control form-control-sm" id="nixos_hostname" placeholder="e.g. njord-nixos"></div>
                            <div class="col-sm-6"><label for="nixos_template_select" class="form-label small mb-1">NixOS VM Template</label><div class="input-group input-group-sm"><select class="form-select form-select-sm" id="nixos_template_select"><option value="">-- Load Templates --</option></select><input type="number" class="form-control form-control-sm" id="nixos_template_manual" placeholder="915" value="915" style="max-width: 80px;"></div></div>
                            <div class="col-sm-6"><label for="nixos_cores" class="form-label small mb-1">CPU Cores</label><input type="number" class="form-control form-control-sm" id="nixos_cores" value="2" min="1"></div>
                            <div class="col-sm-6"><label for="nixos_memory" class="form-label small mb-1">RAM (MB)</label><input type="number" class="form-control form-control-sm" id="nixos_memory" value="4096" min="512"></div>
                            <div class="col-sm-6"><label for="nixos_storage_name" class="form-label small mb-1">Storage Pool</label><input type="text" class="form-control form-control-sm" id="nixos_storage_name" value="local-lvm"></div>
                            <div class="col-sm-6"><label for="nixos_storage_size" class="form-label small mb-1">Storage Size (GB)</label><input type="number" class="form-control form-control-sm" id="nixos_storage_size" value="32" min="10"></div>
                            <div class="col-sm-6"><label for="nixos_username" class="form-label small mb-1">SSH Username</label><input type="text" class="form-control form-control-sm" id="nixos_username" value="root"></div>
                        </div></div>
                    </div>
                    <div class="tab-pane fade" id="pane-discovery-proxmox-existing" role="tabpanel" aria-labelledby="tab-discovery-proxmox-existing">
                        <div class="form-check mb-2"><input class="form-check-input" type="radio" name="scanMethod" id="method_proxmox_existing" value="proxmox_existing"><label class="form-check-label fw-bold" for="method_proxmox_existing"><strong>Select Existing Proxmox Target</strong><span class="d-block small text-muted">Deploy to an existing VM or LXC container on your Proxmox server.</span></label></div>
                        <div class="mt-2 d-none" id="proxmox_existing_container">
                            <div class="mb-2"><button type="button" class="btn btn-sm btn-outline-secondary" id="refresh-proxmox-targets-btn"><i class="fa-solid fa-sync me-1"></i> Load/Refresh Targets</button></div>
                            <div class="form-text text-danger d-none mb-2" id="proxmox_targets_error"></div>
                            <select class="form-select form-select-sm" id="proxmox_target_select" aria-label="Select Target"><option value="">-- Click refresh/load to fetch targets --</option></select>
                        </div>
                    </div>
                </div>
            </div>
            <div class="d-grid gap-2 col-8 mx-auto my-4">
                <button id="begin-scan-btn" class="btn btn-primary btn-lg"><i class="fa-solid fa-search me-2"></i> Begin Scan</button>
            </div>
        </div>
    `;
}

function checkTailscaleStatus(tsRadio) {
    fetch('/tailscale-status', { credentials: 'same-origin' })
        .then((res) => res.json())
        .then((data) => {
            const badge = document.getElementById('tailscale-status-badge');
            if (!tsRadio || !badge) return;
            if (data.active) {
                tsRadio.disabled = false;
                badge.className = 'badge bg-success ms-2';
                badge.innerHTML = `<i class="fa-solid fa-check me-1"></i> Active (${data.peers ? data.peers.length : 0} peers)`;
            } else if (data.timed_out) {
                tsRadio.disabled = false;
                badge.className = 'badge bg-warning text-dark ms-2';
                badge.innerHTML = '<i class="fa-solid fa-clock me-1"></i> Active (Busy / Click to Scan)';
                badge.title = 'Tailscale CLI daemon timed out during background check, but radio option remains available.';
            } else {
                tsRadio.disabled = true;
                badge.className = 'badge bg-secondary ms-2';
                badge.textContent = 'Inactive / Not Found';
                badge.title = data.reason || 'Tailscale is not active on this host';
            }
        })
        .catch(() => {
            const badge = document.getElementById('tailscale-status-badge');
            if (badge) {
                badge.className = 'badge bg-secondary ms-2';
                badge.textContent = 'Inactive';
            }
        });
}

function updateMethodHelpCard(key) {
    const data = METHOD_HELP_MAP[key] || METHOD_HELP_MAP.auto;
    const iconEl = document.getElementById('method-help-icon');
    const titleEl = document.getElementById('method-help-title');
    const textEl = document.getElementById('method-help-text');
    const snippetEl = document.getElementById('method-help-snippet');
    if (iconEl) iconEl.innerHTML = `<i class="${data.icon}"></i>`;
    if (titleEl) titleEl.textContent = data.title;
    if (textEl) textEl.textContent = data.text;
    if (snippetEl) snippetEl.textContent = data.snippet;
}

function getStep1Elements() {
    return {
        scanBtn: document.getElementById('begin-scan-btn'),
        manualInput: document.getElementById('manualSubnetInput'),
        directIpContainer: document.getElementById('direct_ip_input_container'),
        directIpInput: document.getElementById('direct_target_ip'),
        autoRadio: document.getElementById('autoDetectRadio'),
        manualRadio: document.getElementById('manualScanRadio'),
        directRadio: document.getElementById('method_direct_ip'),
        tsRadio: document.getElementById('method_tailscale'),
        lxcRadio: document.getElementById('method_proxmox_lxc'),
        lxcContainer: document.getElementById('proxmox_lxc_input_container'),
        vmRadio: document.getElementById('method_proxmox_vm'),
        vmContainer: document.getElementById('proxmox_vm_input_container'),
        nixosRadio: document.getElementById('method_proxmox_nixos'),
        nixosContainer: document.getElementById('proxmox_nixos_input_container'),
        existingRadio: document.getElementById('method_proxmox_existing'),
        existingContainer: document.getElementById('proxmox_existing_container'),
        targetSelect: document.getElementById('proxmox_target_select'),
    };
}

function bindCopySnippetButton() {
    const copyBtn = document.getElementById('copy-snippet-btn');
    if (!copyBtn || copyBtn.dataset.bound === 'true') return;
    copyBtn.dataset.bound = 'true';
    copyBtn.addEventListener('click', () => {
        const snippetEl = document.getElementById('method-help-snippet');
        if (snippetEl && snippetEl.textContent) {
            navigator.clipboard.writeText(snippetEl.textContent).then(() => {
                copyBtn.innerHTML = '<i class="fa-solid fa-check me-1"></i> Copied!';
                setTimeout(() => { copyBtn.innerHTML = '<i class="fa-solid fa-copy me-1"></i> Copy'; }, 2000);
            });
        }
    });
}

function setupStep1(nav) {
    const els = getStep1Elements();
    checkTailscaleStatus(els.tsRadio);
    bindProxmoxControls();
    bindCopySnippetButton();

    let lastNetworkRadio = els.autoRadio;
    let lastProxmoxNewRadio = els.lxcRadio;
    const containers = [els.directIpContainer, els.lxcContainer, els.vmContainer, els.nixosContainer, els.existingContainer];

    const modeConfigs = [
        { radio: els.autoRadio, key: 'auto', group: 'net', btn: '<i class="fa-solid fa-search me-2"></i> Begin Scan' },
        { radio: els.manualRadio, key: 'manual', group: 'net', enableManual: true, btn: '<i class="fa-solid fa-search me-2"></i> Begin Scan' },
        { radio: els.directRadio, key: 'direct', group: 'net', show: els.directIpContainer, focus: els.directIpInput, btn: '<i class="fa-solid fa-search me-2"></i> Begin Scan' },
        { radio: els.tsRadio, key: 'tailscale', group: 'net', btn: '<i class="fa-solid fa-network-wired me-2"></i> Discover Tailscale Mesh' },
        { radio: els.lxcRadio, key: 'lxc', group: 'pxnew', show: els.lxcContainer, btn: '<i class="fa-solid fa-cloud-plus me-2"></i> Create & Provision LXC' },
        { radio: els.vmRadio, key: 'vm', group: 'pxnew', show: els.vmContainer, loadTemplates: true, btn: '<i class="fa-solid fa-cloud-plus me-2"></i> Create & Provision VM' },
        { radio: els.nixosRadio, key: 'nixos', group: 'pxnew', show: els.nixosContainer, loadTemplates: true, btn: '<i class="fa-solid fa-snowflake me-2"></i> Create & Provision NixOS' },
        { radio: els.existingRadio, key: 'existing', show: els.existingContainer, btn: '<i class="fa-solid fa-network-wired me-2"></i> Use Selected Target' },
    ];

    const updateInputs = async () => {
        const activeCfg = modeConfigs.find((cfg) => cfg.radio && cfg.radio.checked);
        if (!activeCfg) return;
        if (activeCfg.group === 'net') lastNetworkRadio = activeCfg.radio;
        if (activeCfg.group === 'pxnew') lastProxmoxNewRadio = activeCfg.radio;
        if (els.manualInput) {
            els.manualInput.disabled = !activeCfg.enableManual;
            if (activeCfg.enableManual) els.manualInput.focus();
        }
        containers.forEach((c) => { if (c) c.classList.add('d-none'); });
        if (activeCfg.show) activeCfg.show.classList.remove('d-none');
        if (activeCfg.focus) activeCfg.focus.focus();
        if (els.scanBtn) els.scanBtn.innerHTML = activeCfg.btn;
        updateMethodHelpCard(activeCfg.key);
        if (activeCfg.loadTemplates) await loadVmTemplates();
    };

    modeConfigs.forEach((cfg) => { if (cfg.radio) cfg.radio.addEventListener('change', updateInputs); });
    [
        ['tab-discovery-network', () => lastNetworkRadio || els.autoRadio],
        ['tab-discovery-proxmox-new', () => lastProxmoxNewRadio || els.lxcRadio],
        ['tab-discovery-proxmox-existing', () => els.existingRadio],
    ].forEach(([tabId, getRadio]) => {
        document.getElementById(tabId)?.addEventListener('shown.bs.tab', () => {
            const targetRadio = getRadio();
            if (targetRadio) {
                targetRadio.checked = true;
                updateInputs();
            }
        });
    });

    els.scanBtn?.addEventListener('click', () => {
        if (els.existingRadio?.checked) return performExistingTargetScan(els.scanBtn, els.targetSelect, nav);
        if (els.lxcRadio?.checked) return performLxcProvision(els.scanBtn, nav);
        if (els.vmRadio?.checked) return performVmOrNixosProvision(els.scanBtn, false, nav);
        if (els.nixosRadio?.checked) return performVmOrNixosProvision(els.scanBtn, true, nav);
        return performNetworkScan(els.scanBtn, els, nav);
    });

    try {
        const urlParams = new URLSearchParams(window.location.search);
        const targetIp = urlParams.get('target') || urlParams.get('ip') || urlParams.get('host');
        if (targetIp && els.directRadio && els.directIpInput) {
            els.directRadio.checked = true;
            els.directIpInput.value = targetIp;
            updateInputs();
        }
    } catch (e) {
        console.warn('URL param parse warning in setupStep1:', e);
    }
}

export function renderStep1_Welcome(nav) {
    clearAllWizardState();
    toggleProgressBarVisibility(false, 0);
    updateWizardFooter('Select a scanning method to find NjordDeploy devices on your network.');
    const { wizardBody } = getWizardElements();
    if (!wizardBody) return;
    wizardBody.innerHTML = buildStep1Markup(wizardState.lastSubnetInput || '', buildDeepLinkBanner());
    setupStep1(nav);
    updateLogoVisibility();
}
