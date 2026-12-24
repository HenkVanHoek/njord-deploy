// src/configurator_app/static/js/backup_manager_ui.js
import {
    createBackupArchive,
    discoverComposePaths,
    escapeHtml,
    getTargetCredentials,
    inspectTargetVolumes,
    listBackupArchives,
    restoreBackupArchive,
    saveCredentials,
} from "./backup_api.js";

function renderComponentListHtml(components, data, creds) {
    if (components.length === 0) {
        const scope = escapeHtml(data.managed_scope || creds.project_config_dir);
        return `
            <div class="alert alert-info small mb-0">
                <i class="fa-solid fa-circle-info me-1"></i> No managed services found under <code>${scope}</code>.
            </div>
        `;
    }

    let html = '<div class="list-group list-group-flush border rounded">';
    components.forEach((comp) => {
        const heavyBadge = comp.is_heavy
            ? '<span class="badge bg-warning text-dark ms-2"><i class="fa-solid fa-hard-drive me-1"></i>Large Data</span>'
            : "";
        const safeId = escapeHtml(comp.id);
        html += `
            <label class="list-group-item d-flex justify-content-between align-items-center cursor-pointer">
                <div class="form-check m-0">
                    <input class="form-check-input backup-comp-checkbox" type="checkbox" value="${safeId}" checked id="bk-comp-${safeId}">
                    <label class="form-check-label fw-semibold ms-1" for="bk-comp-${safeId}">
                        ${escapeHtml(comp.name)}
                    </label>
                    ${heavyBadge}
                </div>
                <span class="badge bg-secondary rounded-pill">${escapeHtml(comp.total_size_human)}</span>
            </label>
        `;
    });
    html += "</div>";
    html += `
        <div class="d-flex justify-content-between align-items-center mt-2 text-muted small px-1">
            <span>Total Managed Footprint: <strong>${escapeHtml(data.total_managed_size_human)}</strong> (Scope: <code>${escapeHtml(data.managed_scope)}</code>)</span>
            <a href="#" id="backup-toggle-all" class="text-decoration-none">Toggle All</a>
        </div>
    `;
    return html;
}

function renderArchivesTableHtml(backups) {
    return backups.map((bk) => `
        <tr>
            <td><input type="radio" name="selected_backup_radio" value="${escapeHtml(bk.filename)}" class="form-check-input"></td>
            <td><code>${escapeHtml(bk.filename)}</code></td>
            <td>${escapeHtml(bk.created_at)}</td>
            <td><span class="badge bg-secondary">${escapeHtml(bk.size_human)}</span></td>
        </tr>
    `).join("");
}

function renderInitialBackupState(ui) {
    if (ui.componentList) {
        ui.componentList.innerHTML = `
            <div class="text-center py-4 text-muted bg-body-tertiary border rounded">
                <i class="fa-solid fa-server fa-2x mb-2 text-primary opacity-50"></i>
                <div class="fw-semibold">Enter Target Host Details Above</div>
                <div class="small mt-1 text-secondary">
                    Provide the IP address, SSH credentials, and stack directory above and click <strong>Connect</strong> to inspect services.
                </div>
            </div>
        `;
    }
    if (ui.backupList) {
        ui.backupList.innerHTML = `
            <tr><td colspan="4" class="text-center py-3 text-muted">Enter host credentials and connect to list available archives.</td></tr>
        `;
    }
    if (ui.createBackupBtn) ui.createBackupBtn.disabled = true;
    if (ui.restoreBackupBtn) ui.restoreBackupBtn.disabled = true;
}

async function loadTargetVolumesForUi(inputs, ui) {
    if (!ui.componentList) return;
    const creds = getTargetCredentials(inputs);
    if (!creds.ip) {
        renderInitialBackupState(ui);
        return;
    }
    saveCredentials(creds);
    ui.componentList.innerHTML = `
        <div class="text-center py-4 text-muted bg-body-tertiary border rounded">
            <span class="spinner-border text-primary spinner-border-sm me-2"></span> Inspecting stack at <code>${escapeHtml(creds.project_config_dir)}</code> on <code>${escapeHtml(creds.ip)}</code>...
        </div>
    `;
    if (ui.backupAlert) ui.backupAlert.classList.add("d-none");

    try {
        const { ok, data } = await inspectTargetVolumes(creds);
        if (!ok || data.status !== "success") {
            const errMsg = escapeHtml(data.message || data.error || "No compose stack detected at specified path.");
            ui.componentList.innerHTML = `<div class="alert alert-warning small mb-0"><i class="fa-solid fa-triangle-exclamation me-1"></i> ${errMsg}</div>`;
            if (ui.createBackupBtn) ui.createBackupBtn.disabled = true;
            return;
        }
        if (ui.createBackupBtn) ui.createBackupBtn.disabled = false;
        if (data.managed_scope && inputs.path && data.managed_scope !== inputs.path.value) {
            inputs.path.value = data.managed_scope;
            sessionStorage.setItem("njorddeploy_backup_path", data.managed_scope);
        }
        ui.componentList.innerHTML = renderComponentListHtml(data.components || [], data, creds);
        const toggleAll = document.getElementById("backup-toggle-all");
        if (toggleAll) {
            toggleAll.addEventListener("click", (e) => {
                e.preventDefault();
                const boxes = ui.componentList.querySelectorAll(".backup-comp-checkbox");
                const anyUnchecked = Array.from(boxes).some((b) => !b.checked);
                boxes.forEach((b) => { b.checked = anyUnchecked; });
            });
        }
    } catch (err) {
        ui.componentList.innerHTML = `<div class="alert alert-danger small mb-0"><i class="fa-solid fa-circle-exclamation me-1"></i> Failed to communicate with backup API: ${escapeHtml(err.message)}</div>`;
    }
}

async function loadBackupListForUi(inputs, ui) {
    if (!ui.backupList) return;
    const creds = getTargetCredentials(inputs);
    if (!creds.ip) {
        ui.backupList.innerHTML = `<tr><td colspan="4" class="text-center py-3 text-muted">Enter host credentials and connect to list available archives.</td></tr>`;
        return;
    }
    ui.backupList.innerHTML = `<tr><td colspan="4" class="text-center py-3 text-muted"><span class="spinner-border spinner-border-sm me-2"></span> Loading archives from <code>${escapeHtml(creds.project_config_dir)}</code> on <code>${escapeHtml(creds.ip)}</code>...</td></tr>`;

    try {
        const { ok, data } = await listBackupArchives(creds);
        if (!ok || data.status !== "success") {
            ui.backupList.innerHTML = `<tr><td colspan="4" class="text-center text-muted py-3">Unable to list backups. Make sure device is connected and directory exists.</td></tr>`;
            if (ui.restoreBackupBtn) ui.restoreBackupBtn.disabled = true;
            return;
        }
        const backups = data.backups || [];
        if (backups.length === 0) {
            ui.backupList.innerHTML = `<tr><td colspan="4" class="text-center text-muted py-3">No previous backups found in <code>${escapeHtml(creds.project_config_dir)}/backups</code>.</td></tr>`;
            if (ui.restoreBackupBtn) ui.restoreBackupBtn.disabled = true;
            return;
        }
        ui.backupList.innerHTML = renderArchivesTableHtml(backups);
        const firstRadio = ui.backupList.querySelector("input[type=radio]");
        if (firstRadio) firstRadio.checked = true;
        if (ui.restoreBackupBtn) ui.restoreBackupBtn.disabled = false;
    } catch (err) {
        ui.backupList.innerHTML = `<tr><td colspan="4" class="text-center text-danger py-3">Error: ${escapeHtml(err.message)}</td></tr>`;
        if (ui.restoreBackupBtn) ui.restoreBackupBtn.disabled = true;
    }
}

async function handleCreateBackupAction(inputs, ui) {
    const creds = getTargetCredentials(inputs);
    if (!creds.ip) {
        alert("Please enter the Target Host IP address above.");
        return;
    }
    const selected = Array.from(document.querySelectorAll(".backup-comp-checkbox:checked")).map((b) => b.value);
    if (selected.length === 0) {
        alert("Please select at least one component to include in the backup.");
        return;
    }
    const pauseCheckbox = document.getElementById("backup-pause-containers");
    ui.createBackupBtn.disabled = true;
    ui.createBackupBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span> Archiving...';
    if (ui.backupAlert) {
        ui.backupAlert.className = "alert alert-info small mt-3";
        ui.backupAlert.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span> Generating compressed backup tarball on target host...';
        ui.backupAlert.classList.remove("d-none");
    }
    try {
        const { ok, data } = await createBackupArchive({
            ...creds,
            selected_components: selected,
            pause_containers: pauseCheckbox ? pauseCheckbox.checked : false,
        });
        if (!ok || data.status !== "success") {
            if (ui.backupAlert) {
                ui.backupAlert.className = "alert alert-danger small mt-3";
                ui.backupAlert.innerHTML = `<i class="fa-solid fa-circle-xmark me-1"></i> Backup failed: ${escapeHtml(data.message || data.error || "Unknown error")}`;
            }
        } else {
            if (ui.backupAlert) {
                const dlUrl = `/api/backup/download/${encodeURIComponent(data.filename)}?ip=${encodeURIComponent(creds.ip)}&username=${encodeURIComponent(creds.username)}&project_config_dir=${encodeURIComponent(creds.project_config_dir)}`;
                ui.backupAlert.className = "alert alert-success small mt-3";
                ui.backupAlert.innerHTML = `
                    <div><i class="fa-solid fa-circle-check me-1"></i> <strong>Backup Created Successfully!</strong></div>
                    <div class="mt-1">Archive: <code>${escapeHtml(data.filename)}</code> (${escapeHtml(data.size_human)})</div>
                    <div class="mt-2"><a href="${dlUrl}" class="btn btn-sm btn-success text-white"><i class="fa-solid fa-download me-1"></i> Download to Local Machine</a></div>
                `;
            }
            loadBackupListForUi(inputs, ui);
        }
    } catch (err) {
        if (ui.backupAlert) {
            ui.backupAlert.className = "alert alert-danger small mt-3";
            ui.backupAlert.innerHTML = `<i class="fa-solid fa-circle-xmark me-1"></i> Network error: ${escapeHtml(err.message)}`;
        }
    } finally {
        ui.createBackupBtn.disabled = false;
        ui.createBackupBtn.innerHTML = '<i class="fa-solid fa-box-archive me-1"></i> Create Backup';
    }
}

async function handleRestoreBackupAction(inputs, ui) {
    const selectedRadio = document.querySelector("input[name=selected_backup_radio]:checked");
    if (!selectedRadio) {
        alert("Please select a backup archive to restore.");
        return;
    }
    const filename = selectedRadio.value;
    if (!confirm(`Are you sure you want to restore from ${filename}?\nThis will stop current services and restore configurations and volumes in the active stack directory.`)) {
        return;
    }
    ui.restoreBackupBtn.disabled = true;
    ui.restoreBackupBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span> Restoring...';
    if (ui.restoreAlert) {
        ui.restoreAlert.className = "alert alert-info small mt-3";
        ui.restoreAlert.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span> Restoring files and restarting container stack...';
        ui.restoreAlert.classList.remove("d-none");
    }
    const creds = getTargetCredentials(inputs);
    try {
        const { ok, data } = await restoreBackupArchive({ ...creds, backup_filename: filename, restart_after: true });
        if (!ok || data.status !== "success") {
            if (ui.restoreAlert) {
                ui.restoreAlert.className = "alert alert-danger small mt-3";
                ui.restoreAlert.innerHTML = `<i class="fa-solid fa-circle-xmark me-1"></i> Restore failed: ${escapeHtml(data.message || data.error || "Unknown error")}`;
            }
        } else if (ui.restoreAlert) {
            ui.restoreAlert.className = "alert alert-success small mt-3";
            ui.restoreAlert.innerHTML = `
                <div><i class="fa-solid fa-circle-check me-1"></i> <strong>Restore Completed Successfully!</strong></div>
                <div class="mt-1">All managed services and volume data have been restored and restarted in <code>${escapeHtml(data.managed_scope || creds.project_config_dir)}</code>.</div>
            `;
        }
    } catch (err) {
        if (ui.restoreAlert) {
            ui.restoreAlert.className = "alert alert-danger small mt-3";
            ui.restoreAlert.innerHTML = `<i class="fa-solid fa-circle-xmark me-1"></i> Network error: ${escapeHtml(err.message)}`;
        }
    } finally {
        ui.restoreBackupBtn.disabled = false;
        ui.restoreBackupBtn.innerHTML = '<i class="fa-solid fa-rotate-left me-1"></i> Restore Selected Backup';
    }
}

async function handleScanComposeAction(inputs, ui) {
    const creds = getTargetCredentials(inputs);
    if (!creds.ip) {
        alert("Please enter the Target Host IP address first.");
        return;
    }
    ui.scanComposeBtn.disabled = true;
    ui.scanComposeBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span> Scanning...';
    if (ui.scanFeedback) {
        ui.scanFeedback.innerHTML = '<span class="spinner-border spinner-border-sm me-1 text-primary"></span> Searching $HOME, /opt, /srv...';
    }
    try {
        const { ok, data } = await discoverComposePaths(creds);
        if (!ok || data.status !== "success" || !data.discovered_paths || data.discovered_paths.length === 0) {
            if (ui.scanFeedback) {
                ui.scanFeedback.innerHTML = '<span class="text-warning"><i class="fa-solid fa-triangle-exclamation me-1"></i> No compose files found.</span>';
            }
        } else {
            const firstMatch = data.discovered_paths[0];
            if (inputs.path) {
                inputs.path.value = firstMatch.directory;
                sessionStorage.setItem("njorddeploy_backup_path", firstMatch.directory);
            }
            if (ui.scanFeedback) {
                ui.scanFeedback.innerHTML = `<span class="text-success"><i class="fa-solid fa-check me-1"></i> Found: <code>${escapeHtml(firstMatch.directory)}</code></span>`;
            }
            await loadTargetVolumesForUi(inputs, ui);
            await loadBackupListForUi(inputs, ui);
        }
    } catch (err) {
        if (ui.scanFeedback) {
            ui.scanFeedback.innerHTML = `<span class="text-danger"><i class="fa-solid fa-circle-xmark me-1"></i> Scan error: ${escapeHtml(err.message)}</span>`;
        }
    } finally {
        ui.scanComposeBtn.disabled = false;
        ui.scanComposeBtn.innerHTML = '<i class="fa-solid fa-magnifying-glass me-1"></i> Scan Host';
    }
}

function initBackupManagerModal() {
    const modalEl = document.getElementById("backupRestoreModal");
    if (!modalEl) return;

    const inputs = {
        ip: document.getElementById("backup-target-ip"),
        user: document.getElementById("backup-target-user"),
        pass: document.getElementById("backup-target-pass"),
        path: document.getElementById("backup-target-path"),
    };
    const ui = {
        connectBtn: document.getElementById("backup-connect-btn"),
        refreshInspectBtn: document.getElementById("backup-refresh-inspect-btn"),
        createBackupBtn: document.getElementById("backup-create-btn"),
        listBackupsBtn: document.getElementById("backup-refresh-list-btn"),
        restoreBackupBtn: document.getElementById("backup-restore-btn"),
        componentList: document.getElementById("backup-components-container"),
        backupList: document.getElementById("backup-archives-table-body"),
        backupAlert: document.getElementById("backup-status-alert"),
        restoreAlert: document.getElementById("restore-status-alert"),
        scanComposeBtn: document.getElementById("backup-scan-compose-btn"),
        scanFeedback: document.getElementById("backup-scan-feedback"),
    };

    if (ui.createBackupBtn) ui.createBackupBtn.addEventListener("click", () => handleCreateBackupAction(inputs, ui));
    if (ui.restoreBackupBtn) ui.restoreBackupBtn.addEventListener("click", () => handleRestoreBackupAction(inputs, ui));
    if (ui.scanComposeBtn) ui.scanComposeBtn.addEventListener("click", () => handleScanComposeAction(inputs, ui));
    if (ui.connectBtn) {
        ui.connectBtn.addEventListener("click", async () => {
            ui.connectBtn.disabled = true;
            ui.connectBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span> Connecting...';
            await loadTargetVolumesForUi(inputs, ui);
            await loadBackupListForUi(inputs, ui);
            ui.connectBtn.disabled = false;
            ui.connectBtn.innerHTML = '<i class="fa-solid fa-plug me-1"></i> Connect';
        });
    }
    Object.values(inputs).forEach((inp) => {
        if (!inp) return;
        inp.addEventListener("keydown", (e) => {
            if (e.key === "Enter") {
                e.preventDefault();
                if (ui.connectBtn) ui.connectBtn.click();
            }
        });
        inp.addEventListener("input", () => saveCredentials(getTargetCredentials(inputs)));
    });
    modalEl.addEventListener("show.bs.modal", () => {
        if (ui.backupAlert) ui.backupAlert.classList.add("d-none");
        if (ui.restoreAlert) ui.restoreAlert.classList.add("d-none");
        if (ui.scanFeedback) {
            ui.scanFeedback.innerHTML = '<i class="fa-solid fa-wand-magic-sparkles text-primary me-1"></i> Auto-detects compose stacks.';
        }
        getTargetCredentials(inputs);
        renderInitialBackupState(ui);
    });
    if (ui.refreshInspectBtn) ui.refreshInspectBtn.addEventListener("click", () => loadTargetVolumesForUi(inputs, ui));
    if (ui.listBackupsBtn) ui.listBackupsBtn.addEventListener("click", () => loadBackupListForUi(inputs, ui));
}

if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initBackupManagerModal);
} else {
    initBackupManagerModal();
}
