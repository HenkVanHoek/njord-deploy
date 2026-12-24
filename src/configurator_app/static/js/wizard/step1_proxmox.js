// src/configurator_app/static/js/wizard/step1_proxmox.js
/* global bootstrap */
// Proxmox VE connection modal, nav badge, VM/NixOS templates, and existing target loader.

import { fetchAPI, setButtonState } from './state.js';

export function updateProxmoxUnconfiguredAlerts(isConfigured) {
    document.querySelectorAll('.proxmox-unconfigured-alert').forEach((el) => {
        el.classList.toggle('d-none', Boolean(isConfigured));
    });
}

export async function updateProxmoxNavBadge() {
    const badge = document.getElementById('nav-proxmox-status-badge');
    if (!badge) return;
    try {
        const res = await fetchAPI('/api/config/proxmox/status');
        if (res && res.configured) {
            badge.className = 'badge rounded-pill bg-success ms-1';
            badge.textContent = 'Connected';
            updateProxmoxUnconfiguredAlerts(true);
        } else {
            badge.className = 'badge rounded-pill bg-warning text-dark ms-1';
            badge.textContent = 'Not Configured';
            updateProxmoxUnconfiguredAlerts(false);
        }
    } catch (_err) {
        badge.className = 'badge rounded-pill bg-secondary ms-1';
        badge.textContent = 'Unknown';
    }
}

export async function openProxmoxModal() {
    const modalEl = document.getElementById('proxmoxConfigModal');
    if (!modalEl) return;
    const feedbackEl = document.getElementById('cfg_proxmox_feedback');
    if (feedbackEl) {
        feedbackEl.className = 'd-none alert py-2 px-3 small mb-0';
        feedbackEl.textContent = '';
    }
    try {
        const res = await fetchAPI('/api/config/proxmox/status');
        if (res) {
            const fields = [
                ['cfg_proxmox_host', res.host],
                ['cfg_proxmox_node', res.node],
                ['cfg_proxmox_user', res.user],
                ['cfg_proxmox_token_id', res.token_id],
                ['cfg_proxmox_ssh_key', res.public_key],
            ];
            fields.forEach(([id, val]) => {
                const el = document.getElementById(id);
                if (el && val) el.value = val;
            });
        }
    } catch (err) {
        console.error('Error fetching proxmox config status:', err);
    }
    bootstrap.Modal.getOrCreateInstance(modalEl).show();
}

function populateTemplateSelect(selectEl, templates, emptyMsg) {
    if (!selectEl) return;
    selectEl.innerHTML = `<option value="">${emptyMsg}</option>`;
    if (templates && templates.length > 0) {
        templates.forEach((tpl) => {
            const opt = document.createElement('option');
            opt.value = tpl.vmid;
            opt.textContent = `[${tpl.vmid}] ${tpl.name}`;
            selectEl.appendChild(opt);
        });
    }
}

export async function loadVmTemplates(forceReload = false) {
    const templateSelect = document.getElementById('vm_template_select');
    const nixosSelect = document.getElementById('nixos_template_select');
    const nixosManual = document.getElementById('nixos_template_manual');
    if (!templateSelect && !nixosSelect) return;

    const vmLoaded = templateSelect && templateSelect.options.length > 1;
    const nixLoaded = nixosSelect && nixosSelect.options.length > 1;
    if (!forceReload && vmLoaded && (!nixosSelect || nixLoaded)) return;

    if (templateSelect) templateSelect.innerHTML = '<option value="">-- Loading templates... --</option>';
    if (nixosSelect) nixosSelect.innerHTML = '<option value="">-- Loading templates... --</option>';

    try {
        const res = await fetchAPI('/api/proxmox/list-templates', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
        });
        if (res.configured === false) {
            const msg = '<option value="">-- Proxmox not configured (Click to set up) --</option>';
            if (templateSelect) templateSelect.innerHTML = msg;
            if (nixosSelect) nixosSelect.innerHTML = msg;
            updateProxmoxUnconfiguredAlerts(false);
            return;
        }
        updateProxmoxUnconfiguredAlerts(true);
        const templates = Array.isArray(res.templates) ? res.templates : [];
        const defaultNixosId = String(res.default_nixos_template_id || '915');
        if (templates.length > 0) {
            populateTemplateSelect(templateSelect, templates, '-- Select Template --');
            populateTemplateSelect(nixosSelect, templates, '-- Select NixOS Template --');
            const nixMatch = templates.find(
                (tpl) =>
                    String(tpl.name || '').toLowerCase().includes('nix') ||
                    String(tpl.vmid) === defaultNixosId
            );
            if (nixMatch && nixosSelect) {
                nixosSelect.value = String(nixMatch.vmid);
                if (nixosManual) nixosManual.value = String(nixMatch.vmid);
            } else if (nixosManual && !nixosManual.value) {
                nixosManual.value = defaultNixosId;
            }
        } else {
            if (templateSelect) templateSelect.innerHTML = '<option value="">-- No templates found --</option>';
            if (nixosSelect) nixosSelect.innerHTML = '<option value="">-- No templates found --</option>';
        }
    } catch (err) {
        console.error('Failed to load VM templates:', err);
        if (templateSelect) templateSelect.innerHTML = '<option value="">-- Error loading templates --</option>';
        if (nixosSelect) nixosSelect.innerHTML = '<option value="">-- Error loading templates --</option>';
    }
}

function bindTemplateSelectSync(selectId, manualId) {
    const selEl = document.getElementById(selectId);
    const manEl = document.getElementById(manualId);
    if (!selEl || !manEl) return;
    selEl.addEventListener('change', () => {
        if (selEl.value) manEl.value = selEl.value;
    });
    selEl.addEventListener('click', () => {
        if (
            selEl.value === '' &&
            selEl.options.length === 1 &&
            selEl.options[0].text.includes('Proxmox not configured')
        ) {
            openProxmoxModal();
        }
    });
}

function readProxmoxModalValues() {
    const getVal = (id) => {
        const el = document.getElementById(id);
        return el ? el.value.trim() : '';
    };
    const sslEl = document.getElementById('cfg_proxmox_verify_ssl');
    return {
        host: getVal('cfg_proxmox_host'),
        node: getVal('cfg_proxmox_node'),
        user: getVal('cfg_proxmox_user'),
        token_id: getVal('cfg_proxmox_token_id'),
        token_secret: getVal('cfg_proxmox_token_secret'),
        verify_ssl: sslEl ? sslEl.checked : false,
    };
}

function bindTestProxmoxButton() {
    const btn = document.getElementById('btn_test_proxmox_conn');
    if (!btn || btn.dataset.bound === 'true') return;
    btn.dataset.bound = 'true';
    btn.addEventListener('click', async () => {
        const feedbackEl = document.getElementById('cfg_proxmox_feedback');
        setButtonState(btn, true, { loadingText: 'Testing...' });
        if (feedbackEl) {
            feedbackEl.className = 'alert alert-info py-2 px-3 small mb-0';
            feedbackEl.textContent = 'Connecting to Proxmox VE API...';
            feedbackEl.classList.remove('d-none');
        }
        try {
            const testRes = await fetchAPI('/api/config/proxmox/test', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(readProxmoxModalValues()),
            });
            if (feedbackEl) {
                feedbackEl.className = testRes.success
                    ? 'alert alert-success py-2 px-3 small mb-0'
                    : 'alert alert-danger py-2 px-3 small mb-0';
                feedbackEl.innerHTML = testRes.success
                    ? `<i class="fa-solid fa-check-circle me-1"></i> ${testRes.message || 'Connection successful!'}`
                    : `<i class="fa-solid fa-circle-exclamation me-1"></i> ${testRes.error || 'Connection failed'}`;
            }
        } catch (err) {
            if (feedbackEl) {
                feedbackEl.className = 'alert alert-danger py-2 px-3 small mb-0';
                feedbackEl.innerHTML = `<i class="fa-solid fa-circle-exclamation me-1"></i> ${err.message || 'Request failed'}`;
            }
        } finally {
            setButtonState(btn, false, { text: '<i class="fa-solid fa-plug me-1"></i> Test Connection' });
        }
    });
}

function bindSaveProxmoxButton() {
    const btn = document.getElementById('btn_save_proxmox_conn');
    if (!btn || btn.dataset.bound === 'true') return;
    btn.dataset.bound = 'true';
    btn.addEventListener('click', async () => {
        const feedbackEl = document.getElementById('cfg_proxmox_feedback');
        const vals = readProxmoxModalValues();
        if (!vals.host || !vals.token_id) {
            if (feedbackEl) {
                feedbackEl.className = 'alert alert-danger py-2 px-3 small mb-0';
                feedbackEl.textContent = 'Host URL and Token ID are required.';
                feedbackEl.classList.remove('d-none');
            }
            return;
        }
        setButtonState(btn, true, { loadingText: 'Saving...' });
        try {
            const saveRes = await fetchAPI('/api/config/proxmox/save', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    host: vals.host,
                    node: vals.node,
                    user: vals.user,
                    token_id: vals.token_id,
                    token_secret: vals.token_secret,
                }),
            });
            if (saveRes.success) {
                if (feedbackEl) {
                    feedbackEl.className = 'alert alert-success py-2 px-3 small mb-0';
                    feedbackEl.textContent = 'Settings saved successfully! Reloading templates...';
                }
                updateProxmoxNavBadge();
                setTimeout(() => {
                    const modalEl = document.getElementById('proxmoxConfigModal');
                    const modal = modalEl ? bootstrap.Modal.getInstance(modalEl) : null;
                    if (modal) modal.hide();
                    loadVmTemplates(true);
                }, 800);
            } else if (feedbackEl) {
                feedbackEl.className = 'alert alert-danger py-2 px-3 small mb-0';
                feedbackEl.textContent = saveRes.error || 'Failed to save settings.';
            }
        } catch (err) {
            if (feedbackEl) {
                feedbackEl.className = 'alert alert-danger py-2 px-3 small mb-0';
                feedbackEl.textContent = err.message || 'Failed to save settings.';
            }
        } finally {
            setButtonState(btn, false, { text: '<i class="fa-solid fa-floppy-disk me-1"></i> Save & Apply' });
        }
    });
}

export function bindProxmoxControls() {
    bindTemplateSelectSync('vm_template_select', 'vm_template_manual');
    bindTemplateSelectSync('nixos_template_select', 'nixos_template_manual');

    const navProxmoxBtn = document.getElementById('nav-proxmox-btn');
    if (navProxmoxBtn && navProxmoxBtn.dataset.bound !== 'true') {
        navProxmoxBtn.dataset.bound = 'true';
        navProxmoxBtn.addEventListener('click', (e) => {
            e.preventDefault();
            openProxmoxModal();
        });
    }
    document.querySelectorAll('.open-proxmox-settings-btn').forEach((btn) => {
        if (btn.dataset.bound === 'true') return;
        btn.dataset.bound = 'true';
        btn.addEventListener('click', (e) => {
            e.preventDefault();
            openProxmoxModal();
        });
    });

    bindTestProxmoxButton();
    bindSaveProxmoxButton();

    const btnCopySsh = document.getElementById('btn_copy_ssh_key');
    if (btnCopySsh && btnCopySsh.dataset.bound !== 'true') {
        btnCopySsh.dataset.bound = 'true';
        btnCopySsh.addEventListener('click', () => {
            const sshKeyArea = document.getElementById('cfg_proxmox_ssh_key');
            if (sshKeyArea && sshKeyArea.value) {
                navigator.clipboard.writeText(sshKeyArea.value).then(() => {
                    const originalHtml = btnCopySsh.innerHTML;
                    btnCopySsh.innerHTML = '<i class="fa-solid fa-check text-success me-1"></i> Copied!';
                    setTimeout(() => { btnCopySsh.innerHTML = originalHtml; }, 2000);
                }).catch((err) => console.error('Clipboard copy failed:', err));
            }
        });
    }

    const refreshBtn = document.getElementById('refresh-proxmox-targets-btn');
    const targetSelect = document.getElementById('proxmox_target_select');
    const targetsError = document.getElementById('proxmox_targets_error');
    if (refreshBtn) {
        refreshBtn.addEventListener('click', async () => {
            setButtonState(refreshBtn, true, { loadingText: 'Loading...' });
            if (targetsError) targetsError.classList.add('d-none');
            try {
                const res = await fetchAPI('/api/proxmox/list-targets', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                });
                if (targetSelect) {
                    targetSelect.innerHTML = '<option value="">-- Choose an existing VM or LXC container --</option>';
                    res.targets.forEach((tgt) => {
                        const opt = document.createElement('option');
                        opt.value = JSON.stringify({
                            node: tgt.node,
                            vmid: tgt.vmid,
                            type: tgt.type,
                            status: tgt.status,
                            name: tgt.name,
                        });
                        const emoji = tgt.status === 'running' ? '🟢' : '🔴';
                        opt.textContent = `[${tgt.type.toUpperCase()}] ${tgt.name} (VMID ${tgt.vmid}) - ${emoji} ${tgt.status}`;
                        targetSelect.appendChild(opt);
                    });
                }
            } catch (err) {
                console.error('Failed to load targets:', err);
                if (targetsError) {
                    targetsError.textContent = `Failed to load targets: ${err.message}`;
                    targetsError.classList.remove('d-none');
                }
            } finally {
                setButtonState(refreshBtn, false, { text: 'Load/Refresh Targets' });
            }
        });
    }

    updateProxmoxNavBadge();
}
