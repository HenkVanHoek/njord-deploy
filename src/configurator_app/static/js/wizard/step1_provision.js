// src/configurator_app/static/js/wizard/step1_provision.js
// Target provisioning & network scan handlers for Step 1 (Existing Proxmox, LXC, VM/NixOS, Network/Tailscale).

import {
    escapeHTML,
    fetchAPI,
    setButtonState,
    updateWizardFooter,
    wizardState,
} from './state.js';

export async function performExistingTargetScan(scanBtn, targetSelect, nav) {
    const selectedVal = targetSelect ? targetSelect.value : '';
    if (!selectedVal) {
        updateWizardFooter('<i class="fa-solid fa-xmark me-2"></i>Please select a Proxmox target first.', 'danger');
        return;
    }
    const target = JSON.parse(selectedVal);
    setButtonState(scanBtn, true, { loadingText: 'Connecting...' });
    updateWizardFooter(`Querying Proxmox target ${target.name} (VMID ${target.vmid})...`, 'primary');

    try {
        const endpoint = target.status === 'stopped' ? '/api/proxmox/start-target' : '/api/proxmox/get-target-ip';
        if (target.status === 'stopped') {
            updateWizardFooter(`Starting ${target.type.toUpperCase()} target (VMID ${target.vmid}) and waiting for IP address...`, 'primary');
        }
        const ipRes = await fetchAPI(endpoint, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ node: target.node, vmid: target.vmid, type: target.type }),
        });
        if (!ipRes.ip) {
            throw new Error('Failed to retrieve target IP address. Make sure the container/VM is running and guest agent/network interface is active.');
        }
        const looksNixos = String(target.name || '').toLowerCase().includes('nix');
        let deviceEntry = {
            ip: ipRes.ip,
            hostname: target.name,
            username: target.type === 'lxc' || looksNixos ? 'root' : '',
            password: '',
            target_type: looksNixos ? 'nixos' : 'standard',
            existing_target: true,
        };
        try {
            const probe = await fetchAPI('/get-device-details', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ ip: ipRes.ip, username: 'root', password: '' }),
            });
            if (probe && !probe.error) {
                const probeNixos = String(probe.os_version || '').toLowerCase().includes('nixos');
                deviceEntry = {
                    ...probe,
                    ...deviceEntry,
                    username: 'root',
                    target_type: probeNixos || looksNixos ? 'nixos' : deviceEntry.target_type,
                };
            }
        } catch (_probeErr) {
            // Credentials can be entered manually on Step 2
        }
        wizardState.managedDeviceCache[ipRes.ip] = deviceEntry;
        const virtualScanData = { hosts: [{ ip: ipRes.ip, hostname: target.name }], messages: [], permissions_error: false };
        wizardState.lastScanData = virtualScanData;
        nav.goStep2(virtualScanData);
    } catch (error) {
        console.error('An error occurred during Proxmox target configuration:', error);
        updateWizardFooter(`<i class="fa-solid fa-xmark me-2"></i>An error occurred: ${escapeHTML(error.message)}`, 'danger');
    } finally {
        setButtonState(scanBtn, false);
        if (scanBtn) scanBtn.innerHTML = '<i class="fa-solid fa-network-wired me-2"></i> Use Selected Target';
    }
}

export async function performLxcProvision(scanBtn, nav) {
    setButtonState(scanBtn, true, { loadingText: 'Provisioning LXC...' });
    updateWizardFooter('Creating Proxmox LXC container and installing Docker (this takes a few minutes)...', 'primary');
    const payload = {
        cores: parseInt(document.getElementById('lxc_cores').value, 10) || 2,
        memory: parseInt(document.getElementById('lxc_memory').value, 10) || 4096,
        storage_size: document.getElementById('lxc_storage_size').value || '20',
        storage_name: document.getElementById('lxc_storage_name').value || 'local-lvm',
        hostname: document.getElementById('lxc_hostname').value.trim(),
    };
    try {
        const res = await fetchAPI('/api/proxmox/create-lxc', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
        });
        const hostName = res.hostname || `LXC-${res.vmid}`;
        wizardState.managedDeviceCache[res.ip] = { ip: res.ip, hostname: hostName, username: 'root', password: res.password };
        const virtualScanData = { hosts: [{ ip: res.ip, hostname: hostName }], messages: [], permissions_error: false };
        wizardState.lastScanData = virtualScanData;
        nav.goStep2(virtualScanData);
    } catch (error) {
        console.error('An error occurred during Proxmox LXC creation:', error);
        updateWizardFooter(`<i class="fa-solid fa-xmark me-2"></i>An error occurred: ${escapeHTML(error.message)}`, 'danger');
    } finally {
        setButtonState(scanBtn, false);
        if (scanBtn) scanBtn.innerHTML = '<i class="fa-solid fa-cloud-plus me-2"></i> Create & Provision LXC';
    }
}

export async function performVmOrNixosProvision(scanBtn, isNixos, nav) {
    const pfx = isNixos ? 'nixos' : 'vm';
    const defaultBtnHtml = isNixos
        ? '<i class="fa-solid fa-snowflake me-2"></i> Create & Provision NixOS'
        : '<i class="fa-solid fa-cloud-plus me-2"></i> Create & Provision VM';
    setButtonState(scanBtn, true, { loadingText: isNixos ? 'Provisioning NixOS...' : 'Provisioning VM...' });
    updateWizardFooter(
        isNixos
            ? 'Cloning NixOS VM template on Proxmox VE and verifying SSH readiness...'
            : 'Cloning Proxmox VM, configuring Cloud-Init, and installing Docker (this takes a few minutes)...',
        'primary'
    );
    const templateManualVal = document.getElementById(`${pfx}_template_manual`).value.trim();
    if (!templateManualVal) {
        updateWizardFooter('<i class="fa-solid fa-xmark me-2"></i>Please select a template or enter a Template VMID.', 'danger');
        setButtonState(scanBtn, false);
        if (scanBtn) scanBtn.innerHTML = defaultBtnHtml;
        return;
    }
    const defaultUser = isNixos ? 'root' : 'debian';
    const sizeEl = document.getElementById(`${pfx}_storage_size`);
    const payload = {
        cores: parseInt(document.getElementById(`${pfx}_cores`).value, 10) || 2,
        memory: parseInt(document.getElementById(`${pfx}_memory`).value, 10) || 4096,
        storage_name: document.getElementById(`${pfx}_storage_name`).value || 'local-lvm',
        storage_size: sizeEl ? parseInt(sizeEl.value, 10) || 32 : 32,
        hostname: document.getElementById(`${pfx}_hostname`).value.trim(),
        template_vmid: templateManualVal,
        username: document.getElementById(`${pfx}_username`).value.trim() || defaultUser,
        target_type: isNixos ? 'nixos' : 'standard',
    };
    try {
        const res = await fetchAPI('/api/proxmox/create-vm', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
        });
        const hostName = res.hostname || `VM-${res.vmid}`;
        wizardState.managedDeviceCache[res.ip] = {
            ip: res.ip,
            hostname: hostName,
            username: res.username || defaultUser,
            password: res.password || '',
            target_type: res.target_type || (isNixos ? 'nixos' : 'standard'),
        };
        const virtualScanData = { hosts: [{ ip: res.ip, hostname: hostName }], messages: [], permissions_error: false };
        wizardState.lastScanData = virtualScanData;
        nav.goStep2(virtualScanData);
    } catch (error) {
        console.error('An error occurred during Proxmox VM creation:', error);
        updateWizardFooter(`<i class="fa-solid fa-xmark me-2"></i>An error occurred: ${escapeHTML(error.message)}`, 'danger');
    } finally {
        setButtonState(scanBtn, false);
        if (scanBtn) scanBtn.innerHTML = defaultBtnHtml;
    }
}

export async function performNetworkScan(scanBtn, els, nav) {
    setButtonState(scanBtn, true, { loadingText: 'Scanning...' });
    updateWizardFooter('Scanning network for supported single-board computers...', 'primary');

    const isDirect = Boolean(els.directRadio && els.directRadio.checked);
    const isManual = Boolean(els.manualRadio && els.manualRadio.checked);
    const isTs = Boolean(els.tsRadio && els.tsRadio.checked);
    const subnetToScan = isManual ? els.manualInput.value : null;
    const directIpValue = isDirect ? (els.directIpInput ? els.directIpInput.value : '') : null;

    try {
        const method = isTs ? 'tailscale' : isDirect ? 'direct_ip' : isManual ? 'manual' : 'auto';
        const data = await fetchAPI('/scan-pis', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                subnet: subnetToScan,
                discovery_method: method,
                direct_target_ip: directIpValue,
            }),
        });
        if (data.permissions_error) {
            const url = 'https://github.com/HenkVanHoek/njord-deploy/blob/main/docs/TROUBLESHOOTING.md#network-scan-issues';
            updateWizardFooter(`<strong>Warning:</strong> The scanner may not have required permissions. Please check our <a href='${url}' target='_blank'>troubleshooting guide</a>.`, 'warning');
        } else {
            wizardState.lastScanData = data;
            if (subnetToScan) wizardState.lastSubnetInput = subnetToScan;
            nav.goStep2(data);
        }
    } catch (error) {
        console.error('An error occurred during the scan:', error);
        updateWizardFooter(`<i class="fa-solid fa-xmark me-2"></i>An error occurred: ${escapeHTML(error.message)}`, 'danger');
    } finally {
        setButtonState(scanBtn, false);
        if (scanBtn) scanBtn.innerHTML = '<i class="fa-solid fa-search me-2"></i> Begin Scan';
    }
}
