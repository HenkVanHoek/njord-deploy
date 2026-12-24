// src/configurator_app/static/js/wizard/step5_log_tabs.js
// Post-deployment tabbed log viewer (Deployment Progress, Generated Config Files, Container/NixOS Logs).

import { escapeHTML, wizardState } from './state.js';

function appendGeneratedConfigTabs(tabList, tabContent, generatedFiles) {
    Object.entries(generatedFiles).forEach(([fileName, content]) => {
        const safeId = 'cfg-' + fileName.replace(/[^a-zA-Z0-9]/g, '-');
        const li = document.createElement('li');
        li.className = 'nav-item';
        li.setAttribute('role', 'presentation');
        li.innerHTML = `<button class="nav-link" id="tab-${safeId}" data-bs-toggle="tab" data-bs-target="#pane-${safeId}" type="button" role="tab"><i class="fa-solid fa-file-code text-warning me-1"></i>${escapeHTML(fileName)}</button>`;
        tabList.appendChild(li);

        const pane = document.createElement('div');
        pane.className = 'tab-pane fade';
        pane.id = `pane-${safeId}`;
        pane.setAttribute('role', 'tabpanel');
        pane.innerHTML = `
            <div class="card"><div class="card-body bg-dark text-white rounded" style="font-family: monospace; font-size: 0.9em; max-height: 400px; overflow-y: auto;">
                <div class="d-flex justify-content-between align-items-center mb-2">
                    <span class="text-muted small">File: ${escapeHTML(fileName)}</span>
                    <button class="btn btn-sm btn-outline-light btn-copy-config" data-target-id="code-${safeId}"><i class="fa-solid fa-copy me-1"></i>Copy</button>
                </div>
                <pre id="code-${safeId}" class="mb-0 text-light" style="white-space: pre-wrap;">${escapeHTML(content)}</pre>
            </div></div>`;
        tabContent.appendChild(pane);
    });
}

function appendContainerLogTabs(tabList, tabContent, selectedComponents, isNixos) {
    selectedComponents.forEach((compId) => {
        const compData =
            wizardState.allSoftwareCache.find((c) => c.id === compId) ||
            wizardState.selectedNixosItemsMap.get(compId);
        const compName = compData ? compData.name : compId;
        const isNixSvc = isNixos && compId.startsWith('nixsvc:');
        const containerDisplay = isNixSvc
            ? `NixOS Unit: ${compId.slice(7)}*`
            : isNixos
                ? `Podman Container: ${compId}`
                : `Container: njorddeploy-${compId}`;
        const domSafeId = compId.replace(/[^a-zA-Z0-9_-]/g, '-');
        const escapedDomId = escapeHTML(domSafeId);
        const escapedCompId = escapeHTML(compId);
        const paneId = `log-pane-${domSafeId}`;

        const li = document.createElement('li');
        li.className = 'nav-item';
        li.setAttribute('role', 'presentation');
        li.innerHTML = `<button class="nav-link" id="tab-${escapedDomId}" data-bs-toggle="tab" data-bs-target="#${escapeHTML(paneId)}" type="button" role="tab"><i class="fa-solid fa-cubes text-info me-1"></i>${escapeHTML(compName)} Logs</button>`;
        tabList.appendChild(li);

        const pane = document.createElement('div');
        pane.className = 'tab-pane fade';
        pane.id = paneId;
        pane.setAttribute('role', 'tabpanel');
        pane.innerHTML = `
            <div class="card"><div class="card-body bg-dark text-white rounded" style="font-family: monospace; font-size: 0.9em; max-height: 400px; overflow-y: auto;">
                <div class="d-flex justify-content-between align-items-center mb-2">
                    <span class="text-muted small">${escapeHTML(containerDisplay)}</span>
                    <button class="btn btn-sm btn-outline-info btn-refresh-logs" data-comp-id="${escapedCompId}"><i class="fa-solid fa-arrows-rotate me-1"></i>Refresh</button>
                </div>
                <pre id="log-output-${escapedDomId}" class="mb-0 text-light" style="white-space: pre-wrap;">Loading logs...</pre>
            </div></div>`;
        tabContent.appendChild(pane);
    });
}

function bindLogTabActions(logContainer, tabContent, selectedComponents, targetDevice, isNixos, showConfigs) {
    if (showConfigs) {
        logContainer.querySelectorAll('.btn-copy-config').forEach((btn) => {
            btn.addEventListener('click', (e) => {
                const pre = document.getElementById(e.currentTarget.getAttribute('data-target-id'));
                if (!pre) return;
                navigator.clipboard.writeText(pre.textContent).then(() => {
                    const orig = e.currentTarget.innerHTML;
                    e.currentTarget.innerHTML = '<i class="fa-solid fa-check me-1"></i>Copied!';
                    setTimeout(() => { e.currentTarget.innerHTML = orig; }, 2000);
                }).catch((err) => console.error('Failed to copy text:', err));
            });
        });
    }
    if (!targetDevice) return;

    const fetchLogs = async (compId) => {
        const logPre = document.getElementById(`log-output-${compId.replace(/[^a-zA-Z0-9_-]/g, '-')}`);
        if (!logPre) return;
        logPre.textContent = 'Fetching logs from host...';
        try {
            const res = await fetch('/get-container-logs', {
                method: 'POST',
                credentials: 'same-origin',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    ip: targetDevice.ip,
                    username: targetDevice.username,
                    password: targetDevice.password,
                    target_type: isNixos ? 'nixos' : 'standard',
                    container_name: isNixos ? compId : `njorddeploy-${compId}`,
                }),
            });
            const data = await res.json();
            logPre.textContent = res.ok
                ? data.logs || 'No logs found in container.'
                : `Error: ${data.error || 'Failed to fetch logs.'}`;
        } catch (err) {
            logPre.textContent = `Connection error: ${err.message}`;
        }
    };

    selectedComponents.forEach((compId) => {
        const domSafeId = compId.replace(/[^a-zA-Z0-9_-]/g, '-');
        document.getElementById(`tab-${domSafeId}`)?.addEventListener('shown.bs.tab', () => fetchLogs(compId));
        tabContent.querySelector(`.btn-refresh-logs[data-comp-id="${compId}"]`)?.addEventListener('click', (e) => {
            e.stopPropagation();
            fetchLogs(compId);
        });
    });
}

export async function setupLogsTabs(outputPath) {
    const logContainer = document.getElementById('log-viewer-container');
    const selectedComponents = wizardState.selectedComponentsCache;
    if (!logContainer || !selectedComponents || selectedComponents.length === 0) return;
    const originalCard = logContainer.querySelector('.card');
    if (!originalCard) return;

    let generatedFiles = {};
    try {
        const response = await fetch('/get-generated-files', {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ output_path: outputPath, selected_components: selectedComponents }),
        });
        if (response.ok) generatedFiles = (await response.json()).files || {};
    } catch (err) {
        console.error('Failed to load generated files:', err);
    }

    const controlPanel = document.createElement('div');
    controlPanel.className = 'd-flex align-items-center mb-3 text-start bg-light p-2 rounded border';
    controlPanel.innerHTML = `
        <div class="form-check form-switch mb-0">
            <input class="form-check-input" type="checkbox" id="show-configs-checkbox" style="cursor: pointer;">
            <label class="form-check-label fw-bold" for="show-configs-checkbox" style="cursor: pointer; user-select: none;">
                <i class="fa-solid fa-file-signature text-primary me-1"></i>Show Generated Configuration Files (for debugging)
            </label>
        </div>`;

    const devices = Object.values(wizardState.managedDeviceCache);
    const targetDevice = devices[0];
    const isNixos = Boolean(targetDevice && targetDevice.target_type === 'nixos');

    const renderTabs = (showConfigs) => {
        logContainer.innerHTML = '';
        logContainer.appendChild(controlPanel);

        const tabList = document.createElement('ul');
        tabList.className = 'nav nav-tabs mb-3';
        tabList.id = 'log-tabs';
        tabList.setAttribute('role', 'tablist');
        tabList.innerHTML = '<li class="nav-item" role="presentation"><button class="nav-link active" id="deploy-log-tab" data-bs-toggle="tab" data-bs-target="#deploy-log-pane" type="button" role="tab"><i class="fa-solid fa-server me-1"></i>Deployment Progress</button></li>';

        const tabContent = document.createElement('div');
        tabContent.className = 'tab-content';
        tabContent.id = 'log-tabs-content';
        const deployPane = document.createElement('div');
        deployPane.className = 'tab-pane fade show active';
        deployPane.id = 'deploy-log-pane';
        deployPane.setAttribute('role', 'tabpanel');
        deployPane.appendChild(originalCard.cloneNode(true));
        tabContent.appendChild(deployPane);

        if (showConfigs) appendGeneratedConfigTabs(tabList, tabContent, generatedFiles);
        appendContainerLogTabs(tabList, tabContent, selectedComponents, isNixos);
        logContainer.append(tabList, tabContent);
        bindLogTabActions(logContainer, tabContent, selectedComponents, targetDevice, isNixos, showConfigs);
    };

    renderTabs(false);
    controlPanel.querySelector('#show-configs-checkbox')?.addEventListener('change', (e) => {
        renderTabs(e.target.checked);
        const cb = logContainer.querySelector('#show-configs-checkbox');
        if (cb) cb.checked = e.target.checked;
    });
}
