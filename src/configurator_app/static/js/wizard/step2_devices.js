// src/configurator_app/static/js/wizard/step2_devices.js
/* global bootstrap */
// Step 2: Device selection, SSH credential management, target platform toggle, and hardware probe.

import {
    escapeHTML,
    fetchAPI,
    getWizardElements,
    setButtonState,
    t,
    toggleProgressBarVisibility,
    updateWizardFooter,
    wizardState,
} from './state.js';

export function syncDeviceCardsToCache() {
    document.querySelectorAll('.device-card').forEach((card) => {
        const ip = card.dataset.ip;
        const hostname = card.dataset.hostname || 'Unknown Host';
        const toggle = card.querySelector('[type="checkbox"]');
        if (!ip || !toggle || !toggle.checked) return;

        const usernameEl = card.querySelector('.device-username');
        const passwordEl = card.querySelector('.device-password');
        const targetTypeEl = card.querySelector('.device-target-type');
        const existing = wizardState.managedDeviceCache[ip] || { ip, hostname };
        const rawUser = usernameEl ? usernameEl.value.trim() : existing.username || '';
        const targetTypeVal = targetTypeEl ? targetTypeEl.value : existing.target_type || 'standard';

        wizardState.managedDeviceCache[ip] = {
            ...existing,
            ip,
            hostname: existing.hostname || hostname,
            username: rawUser || (targetTypeVal === 'nixos' ? 'root' : ''),
            password: passwordEl ? passwordEl.value : existing.password || '',
            target_type: targetTypeVal,
        };
    });
}

function appendHardwareDetails(detailsEl, details) {
    const hr = document.createElement('hr');
    hr.className = 'my-2';
    detailsEl.appendChild(hr);

    const diskInfo =
        details.disks && details.disks.length > 0
            ? details.disks.find((d) => d.mounted_on === '/')
            : null;
    const rows = [
        ['fa-solid fa-microchip me-1', ` Serial: ${details.serial || 'N/A'}`],
        ['fa-solid fa-memory me-1', ` RAM: ${details.ram || 'N/A'}`],
        [
            'fa-solid fa-hard-drive me-1',
            diskInfo ? ` Disk: ${diskInfo.size} (${diskInfo.pcent} used)` : ' Disk: N/A',
        ],
    ];
    rows.forEach(([iconCls, text], idx) => {
        const span = document.createElement('span');
        const icon = document.createElement('i');
        icon.className = iconCls;
        span.appendChild(icon);
        span.appendChild(document.createTextNode(text));
        detailsEl.appendChild(span);
        if (idx < rows.length - 1) detailsEl.appendChild(document.createElement('br'));
    });
}

function buildDeviceCredentialsSection(cachedDevice, isManaged) {
    const rowG2 = document.createElement('div');
    rowG2.className = 'row g-2';
    const colUser = document.createElement('div');
    colUser.className = 'col-sm-6';
    const usernameInput = document.createElement('input');
    usernameInput.type = 'text';
    usernameInput.className = 'form-control form-control-sm device-username';
    usernameInput.placeholder = 'Username';
    usernameInput.value = cachedDevice ? cachedDevice.username || '' : '';
    usernameInput.disabled = !isManaged;
    colUser.appendChild(usernameInput);

    const colPass = document.createElement('div');
    colPass.className = 'col-sm-6';
    const passGroup = document.createElement('div');
    passGroup.className = 'input-group input-group-sm';
    const passwordInput = document.createElement('input');
    passwordInput.type = 'password';
    passwordInput.className = 'form-control form-control-sm device-password';
    passwordInput.placeholder = 'Password';
    passwordInput.value = cachedDevice ? cachedDevice.password || '' : '';
    passwordInput.disabled = !isManaged;
    const passToggleBtn = document.createElement('button');
    passToggleBtn.type = 'button';
    passToggleBtn.className = 'btn btn-outline-secondary btn-sm toggle-password-btn';
    passToggleBtn.tabIndex = -1;
    passToggleBtn.title = 'Show/Hide Password';
    passToggleBtn.innerHTML = '<i class="fa-solid fa-eye"></i>';
    passGroup.append(passwordInput, passToggleBtn);
    colPass.appendChild(passGroup);
    rowG2.append(colUser, colPass);

    const targetTypeGroup = document.createElement('div');
    targetTypeGroup.className = 'mt-2';
    const targetTypeLabel = document.createElement('label');
    targetTypeLabel.className = 'form-label small text-muted mb-1';
    targetTypeLabel.textContent = 'Target Platform';
    const targetTypeSelect = document.createElement('select');
    targetTypeSelect.className = 'form-select form-select-sm device-target-type';
    targetTypeSelect.disabled = !isManaged;
    targetTypeSelect.innerHTML =
        '<option value="standard">Standard Linux (Docker / Podman)</option>' +
        '<option value="nixos">NixOS (Declarative SSH/SFTP)</option>';
    const isNixCached =
        cachedDevice &&
        (cachedDevice.target_type === 'nixos' ||
            String(cachedDevice.os_version || '').toLowerCase().includes('nixos'));
    targetTypeSelect.value = isNixCached ? 'nixos' : 'standard';
    targetTypeGroup.append(targetTypeLabel, targetTypeSelect);
    return { rowG2, targetTypeGroup };
}

function buildDeviceCardElement(host, index) {
    const cachedDevice = wizardState.managedDeviceCache[host.ip];
    const isManaged = Boolean(cachedDevice);
    const cardWrapper = document.createElement('div');
    cardWrapper.className = 'col';

    const card = document.createElement('div');
    card.className = 'card h-100 device-card shadow-sm';
    card.dataset.ip = host.ip;
    card.dataset.hostname = host.hostname || 'Unknown Host';

    const header = document.createElement('div');
    header.className = 'card-header bg-light';
    const title = document.createElement('div');
    title.className = 'fw-bold text-truncate mb-2';
    title.title = host.hostname || 'Unknown Host';
    const serverIcon = document.createElement('i');
    serverIcon.className = 'fa-solid fa-server me-2';
    title.append(serverIcon, document.createTextNode(host.hostname || 'Unknown Host'));

    const formCheck = document.createElement('div');
    formCheck.className = 'form-check form-switch';
    const switchInput = document.createElement('input');
    switchInput.className = 'form-check-input';
    switchInput.type = 'checkbox';
    switchInput.role = 'switch';
    switchInput.id = `manageDeviceSwitch-${index}`;
    switchInput.checked = isManaged;
    const switchLabel = document.createElement('label');
    switchLabel.className = 'form-check-label';
    switchLabel.htmlFor = `manageDeviceSwitch-${index}`;
    switchLabel.textContent = 'Manage';
    formCheck.append(switchInput, switchLabel);
    header.append(title, formCheck);

    const body = document.createElement('div');
    body.className = 'card-body d-flex flex-column';
    const ipMacDiv = document.createElement('div');
    ipMacDiv.className = 'mb-3';
    const ipDiv = document.createElement('div');
    ipDiv.className = 'fw-bold text-primary';
    ipDiv.style.fontSize = '1.1rem';
    ipDiv.textContent = `IP: ${host.ip}`;
    const macDiv = document.createElement('div');
    macDiv.className = 'text-muted small';
    macDiv.textContent = `MAC: ${host.mac}`;
    ipMacDiv.append(ipDiv, macDiv);

    const { rowG2, targetTypeGroup } = buildDeviceCredentialsSection(cachedDevice, isManaged);
    const hwDetails = document.createElement('div');
    hwDetails.className = 'hardware-details mt-auto pt-3';
    hwDetails.style.fontSize = '0.8rem';
    hwDetails.style.display = isManaged ? 'block' : 'none';
    if (isManaged && cachedDevice) appendHardwareDetails(hwDetails, cachedDevice);
    body.append(ipMacDiv, rowG2, targetTypeGroup, hwDetails);

    const footer = document.createElement('div');
    footer.className = 'card-footer text-body-secondary small';
    footer.appendChild(document.createTextNode('Status: '));
    const statusSpan = document.createElement('span');
    if (isManaged && cachedDevice && (cachedDevice.model || cachedDevice.os_version)) {
        statusSpan.className = 'status-text text-success fw-bold';
        statusSpan.textContent = `Success! (${cachedDevice.os_version || cachedDevice.model})`;
    } else if (isManaged && cachedDevice) {
        statusSpan.className = 'status-text text-info';
        statusSpan.textContent = 'Selected (click Connect & Get Details or Proceed)';
    } else {
        statusSpan.className = 'status-text';
        statusSpan.textContent = 'Pending credentials...';
    }
    footer.appendChild(statusSpan);

    card.append(header, body, footer);
    cardWrapper.appendChild(card);
    return cardWrapper;
}

function bindDeviceCardInteractions() {
    document.querySelectorAll('.device-card').forEach((card) => {
        const manageSwitch = card.querySelector('[type="checkbox"]');
        const usernameInput = card.querySelector('.device-username');
        const passwordInput = card.querySelector('.device-password');
        const targetTypeSelect = card.querySelector('.device-target-type');
        const cardIp = card.dataset.ip;

        if (targetTypeSelect && cardIp) {
            targetTypeSelect.addEventListener('change', () => {
                if (targetTypeSelect.value === 'nixos' && usernameInput && !usernameInput.value.trim()) {
                    usernameInput.value = 'root';
                }
                if (wizardState.managedDeviceCache[cardIp]) {
                    wizardState.managedDeviceCache[cardIp].target_type = targetTypeSelect.value;
                    if (targetTypeSelect.value === 'nixos' && !wizardState.managedDeviceCache[cardIp].username) {
                        wizardState.managedDeviceCache[cardIp].username = 'root';
                    }
                }
            });
        }
        if (!manageSwitch || !usernameInput || !passwordInput) return;

        const handleSwitchChange = () => {
            const isDisabled = !manageSwitch.checked;
            usernameInput.disabled = isDisabled;
            passwordInput.disabled = isDisabled;
            if (targetTypeSelect) targetTypeSelect.disabled = isDisabled;
            if (manageSwitch.checked) usernameInput.focus();
        };
        manageSwitch.addEventListener('change', handleSwitchChange);
        [usernameInput, passwordInput].forEach((input) => {
            input.addEventListener('input', () => {
                if (!manageSwitch.checked && input.value.length > 0) {
                    manageSwitch.checked = true;
                    handleSwitchChange();
                }
            });
        });
        handleSwitchChange();
    });
}

function buildStep2ActionBar(nav, getDetailsBtn) {
    const actionWrapper = document.createElement('div');
    actionWrapper.className = 'sticky-action-bar';

    const backBtn = document.createElement('button');
    backBtn.id = 'back-to-step1-btn';
    backBtn.className = 'btn btn-outline-secondary btn-lg';
    backBtn.innerHTML = '<i class="fa-solid fa-arrow-left me-2"></i>Back';
    backBtn.addEventListener('click', () => nav.goStep1());
    actionWrapper.appendChild(backBtn);
    actionWrapper.appendChild(getDetailsBtn);

    if (Object.keys(wizardState.managedDeviceCache).length > 0) {
        const proceedBtn = document.createElement('button');
        proceedBtn.id = 'proceed-to-step3-btn';
        proceedBtn.className = 'btn btn-success btn-lg';
        proceedBtn.innerHTML = '<i class="fa-solid fa-arrow-right-to-bracket me-2"></i>Proceed';
        proceedBtn.addEventListener('click', () => {
            syncDeviceCardsToCache();
            nav.goStep3();
        });
        actionWrapper.appendChild(proceedBtn);
    }
    return actionWrapper;
}

async function handleGetDeviceDetails(nav) {
    wizardState.managedDeviceCache = {};
    const step2ActionArea = document.getElementById('step2-action-area');
    const getDetailsBtn = document.getElementById('get-details-btn');
    setButtonState(getDetailsBtn, true, { loadingText: 'Connecting...' });

    const promises = [];
    document.querySelectorAll('.device-card').forEach((card) => {
        if (!card.querySelector('[type="checkbox"]').checked) return;

        const ip = card.dataset.ip;
        const hostname = card.dataset.hostname;
        const username = card.querySelector('.device-username').value;
        const password = card.querySelector('.device-password').value;
        const targetTypeSelect = card.querySelector('.device-target-type');
        const selectedTargetType = targetTypeSelect ? targetTypeSelect.value : 'standard';
        const statusEl = card.querySelector('.status-text');
        const detailsEl = card.querySelector('.hardware-details');

        detailsEl.style.display = 'none';
        detailsEl.textContent = '';
        statusEl.className = 'status-text text-primary';
        statusEl.textContent = 'Connecting...';

        const promise = fetchAPI('/get-device-details', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ ip, username, password }),
        })
            .then((data) => {
                const details = data.details || data;
                const detectedNixos = String(details.os_version || '').toLowerCase().includes('nixos');
                const effectiveType = selectedTargetType === 'nixos' || detectedNixos ? 'nixos' : 'standard';
                if (targetTypeSelect && effectiveType === 'nixos') targetTypeSelect.value = 'nixos';

                statusEl.className = 'status-text text-success fw-bold';
                statusEl.textContent = `Success! (Model: ${details.model || 'Unknown Model'})`;
                wizardState.managedDeviceCache[ip] = {
                    ...details,
                    ip,
                    username,
                    password,
                    hostname,
                    target_type: effectiveType,
                };
                appendHardwareDetails(detailsEl, details);
                detailsEl.style.display = 'block';
            })
            .catch((error) => {
                console.error(`Error for IP ${ip}:`, error);
                statusEl.className = 'status-text text-danger';
                statusEl.textContent = `Failed: ${error.message || 'Unknown error'}`;
                delete wizardState.managedDeviceCache[ip];
            });
        promises.push(promise);
    });

    await Promise.allSettled(promises);

    const count = Object.keys(wizardState.managedDeviceCache).length;
    updateWizardFooter(
        count > 0
            ? `Found ${count} manageable device(s). Ready to proceed.`
            : 'No devices could be contacted. Check credentials and click "Try Again".',
        count > 0 ? 'success' : 'danger'
    );
    setButtonState(getDetailsBtn, false, {
        text: '<i class="fa-solid fa-plug-circle-check me-2"></i>Try Again',
    });
    if (step2ActionArea) {
        step2ActionArea.textContent = '';
        step2ActionArea.appendChild(buildStep2ActionBar(nav, getDetailsBtn));
    }
}

export function renderStep2_ConfigureDevices(scanData, nav) {
    toggleProgressBarVisibility(true, 25);
    const { wizardHeader, wizardBody } = getWizardElements();
    if (wizardHeader) {
        wizardHeader.innerHTML =
            '<strong>' + escapeHTML(t('step_1_of_4', 'Step 1 of 4: Discovery & SSH')) + '</strong>';
    }
    updateWizardFooter(
        t('wizard_footer_credentials', 'Enter the SSH credentials for the devices you want to manage.')
    );
    const popoverContent =
        "The scanner looks for two types of devices:\n1. Physical single-board computers by checking for a hardware model file.\n2. NjordDeploy Virtual Pis by checking for the '/etc/njorddeploy-virtual-pi-server' file inside the guest OS.";

    wizardBody.innerHTML = `
        <div class="text-start">
            <h2 class="h4 text-center">
                Device Configuration
                <i class="fa-solid fa-circle-question text-muted ms-2" style="font-size: 0.8em; cursor: pointer;"
                   data-bs-toggle="popover" data-bs-trigger="hover focus"
                   data-bs-title="How Detection Works" data-bs-content="${escapeHTML(popoverContent)}"></i>
            </h2>
            <p class="text-muted text-center small mb-4">
                Found ${scanData.hosts.length} potential Pi network interfaces.
                Provide credentials for each device to get more details.
            </p>
            <div class="card card-body bg-light mb-4">
                <h3 class="h6">Common Actions</h3>
                <p class="small text-muted">Use these fields to apply credentials to all devices, or to clear all selections.</p>
                <div class="row g-2">
                    <div class="col-sm-4"><input type="text" class="form-control form-control-sm" id="master-username" placeholder="Username"></div>
                    <div class="col-sm-4"><div class="input-group input-group-sm"><input type="password" class="form-control form-control-sm" id="master-password" placeholder="Password"><button class="btn btn-outline-secondary toggle-password-btn" type="button" tabindex="-1" title="Show/Hide Password"><i class="fa-solid fa-eye"></i></button></div></div>
                    <div class="col-sm-2 d-grid"><button class="btn btn-secondary btn-sm" id="apply-to-all-btn">Apply</button></div>
                    <div class="col-sm-2 d-grid"><button class="btn btn-outline-secondary btn-sm" id="deselect-all-btn">Clear All</button></div>
                </div>
            </div>
            <div id="device-cards-container" class="row row-cols-1 row-cols-md-2 row-cols-xl-3 g-3"></div>
            <div class="d-grid gap-2 col-8 mx-auto my-4" id="step2-action-area"></div>
        </div>
    `;

    const container = document.getElementById('device-cards-container');
    scanData.hosts.forEach((host, idx) => container.appendChild(buildDeviceCardElement(host, idx)));
    bindDeviceCardInteractions();

    document.getElementById('apply-to-all-btn').addEventListener('click', () => {
        const masterUser = document.getElementById('master-username').value;
        const masterPass = document.getElementById('master-password').value;
        document.querySelectorAll('.device-username').forEach((inp) => { inp.value = masterUser; });
        document.querySelectorAll('.device-password').forEach((inp) => { inp.value = masterPass; });
    });
    document.getElementById('deselect-all-btn').addEventListener('click', () => {
        document.querySelectorAll('.device-card .form-check-input').forEach((s) => { s.checked = false; });
    });

    const getDetailsBtn = document.createElement('button');
    getDetailsBtn.id = 'get-details-btn';
    getDetailsBtn.className = 'btn btn-primary btn-lg';
    getDetailsBtn.innerHTML = '<i class="fa-solid fa-plug-circle-check me-2"></i>Connect & Get Details';
    getDetailsBtn.addEventListener('click', () => handleGetDeviceDetails(nav));

    const step2ActionArea = document.getElementById('step2-action-area');
    if (step2ActionArea) {
        step2ActionArea.textContent = '';
        step2ActionArea.appendChild(buildStep2ActionBar(nav, getDetailsBtn));
    }

    document.querySelectorAll('[data-bs-toggle="popover"]').forEach((el) => new bootstrap.Popover(el, {}));
}
