// src/configurator_app/static/js/backup_api.js
// API & credential storage helpers for the Backup & Disaster Recovery modal.

export function escapeHtml(str) {
    if (str === null || str === undefined) return "";
    return String(str)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}

function readFallbackInput(modalInput, wizardIds, storageKey, defaultValue = "") {
    let val = modalInput ? modalInput.value.trim() : "";
    if (val) return val;

    for (const id of wizardIds) {
        const el = document.getElementById(id);
        if (el && el.value && el.value.trim()) {
            val = el.value.trim();
            if (modalInput) modalInput.value = val;
            return val;
        }
    }

    if (storageKey) {
        const saved = sessionStorage.getItem(storageKey);
        if (saved) {
            if (modalInput) modalInput.value = saved;
            return saved;
        }
    }
    return defaultValue;
}

export function getTargetCredentials(inputs) {
    const ip = readFallbackInput(
        inputs.ip,
        ["ip_address", "device_ip"],
        "njorddeploy_backup_ip",
        ""
    );
    const username = readFallbackInput(
        inputs.user,
        ["username", "ssh_user"],
        "njorddeploy_backup_user",
        "root"
    );
    let password = inputs.pass ? inputs.pass.value : "";
    if (!password) {
        const wizardPass = document.getElementById("password") || document.getElementById("ssh_password");
        if (wizardPass && wizardPass.value) {
            password = wizardPass.value;
            if (inputs.pass) inputs.pass.value = password;
        }
    }
    const project_config_dir = readFallbackInput(
        inputs.path,
        [],
        "njorddeploy_backup_path",
        "/opt/njorddeploy"
    );
    return { ip, username, password, project_config_dir };
}

export function saveCredentials(creds) {
    if (creds.ip) sessionStorage.setItem("njorddeploy_backup_ip", creds.ip);
    if (creds.username) sessionStorage.setItem("njorddeploy_backup_user", creds.username);
    if (creds.project_config_dir) {
        sessionStorage.setItem("njorddeploy_backup_path", creds.project_config_dir);
    }
}

async function postBackupJson(url, payload) {
    const response = await fetch(url, {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
    });
    const data = await response.json();
    return { ok: response.ok, data };
}

export function inspectTargetVolumes(creds) {
    return postBackupJson("/api/backup/inspect", creds);
}

export function createBackupArchive(payload) {
    return postBackupJson("/api/backup/create", payload);
}

export function listBackupArchives(creds) {
    return postBackupJson("/api/backup/list", creds);
}

export function restoreBackupArchive(payload) {
    return postBackupJson("/api/backup/restore", payload);
}

export function discoverComposePaths(creds) {
    return postBackupJson("/api/backup/discover-compose", creds);
}
