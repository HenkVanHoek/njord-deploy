// src/editor_app/static/js/editor/state.js
/* global bootstrap */
// Shared Editor state, dirty-tab tracking, fetch wrappers, feedback alerts, and sync badge.

export const editorState = {
    codeEditor: null,
    configCodeEditor: null,
    currentConfigs: {},
    activeConfigFile: null,
    currentVariables: [],
    internalRenderVariablesRows: null,
    componentData: null,
    dirtyTabs: new Set(),
    nextTabTarget: null,
    unsavedChangesModal: null,
};

export function getEditorElements() {
    return {
        componentList: document.getElementById('component-list'),
        editorPane: document.getElementById('editor-pane'),
        placeholder: document.getElementById('placeholder-text'),
        editorContent: document.getElementById('editor-content'),
        saveChangesBtn: document.getElementById('save-changes-btn'),
        discardChangesBtn: document.getElementById('discard-changes-btn'),
        editorTabs: document.querySelectorAll('#editorTabs button[data-bs-toggle="tab"]'),
    };
}

export function initUnsavedModal() {
    const el = document.getElementById('unsavedChangesModal');
    editorState.unsavedChangesModal = el ? new bootstrap.Modal(el) : null;
}

export function updateUiForDirtyState() {
    const { saveChangesBtn, discardChangesBtn, editorTabs } = getEditorElements();
    const isDirty = editorState.dirtyTabs.size > 0;
    if (saveChangesBtn) saveChangesBtn.disabled = !isDirty;
    if (discardChangesBtn) discardChangesBtn.classList.toggle('d-none', !isDirty);
    editorTabs.forEach((tabButton) => {
        const paneId = tabButton.getAttribute('data-bs-target').substring(1);
        tabButton.classList.toggle('tab-dirty', editorState.dirtyTabs.has(paneId));
    });
}

export function markTabAsDirty(paneId) {
    editorState.dirtyTabs.add(paneId);
    updateUiForDirtyState();
}

export function clearAllDirtyState() {
    editorState.dirtyTabs.clear();
    updateUiForDirtyState();
}

export function collectVariablesFromDOM() {
    const newVariables = [];
    document.querySelectorAll('#variables-list .card').forEach((row) => {
        const idEl = row.querySelector('[data-field="id"]');
        if (!idEl || !idEl.value) return;
        const val = (field, fallback = '') => {
            const el = row.querySelector(`[data-field="${field}"]`);
            return el ? el.value : fallback;
        };
        newVariables.push({
            id: idEl.value,
            label: val('label'),
            description: val('description'),
            type: val('type', 'text'),
            source: val('source'),
            default: val('default'),
            required: val('required'),
        });
    });
    return newVariables;
}

export async function fetchJson(url, options = {}) {
    const response = await fetch(url, { credentials: 'same-origin', ...options });
    if (!response.ok) {
        let errorMsg = `Request failed with status ${response.status}`;
        try {
            const errorData = await response.json();
            errorMsg = errorData.error || errorMsg;
        } catch (_e) {
            // Ignore non-JSON error body
        }
        throw new Error(errorMsg);
    }
    return response.json();
}

export async function fetchText(url, options = {}) {
    const response = await fetch(url, { credentials: 'same-origin', ...options });
    if (!response.ok) {
        throw new Error(`Request failed with status ${response.status}`);
    }
    return response.text();
}

export function showAlert(message, type = 'success') {
    let alertEl = document.getElementById('feedback-alert');
    if (!alertEl) {
        alertEl = document.createElement('div');
        alertEl.id = 'feedback-alert';
        alertEl.setAttribute('role', 'alert');
        const mainContainer = document.querySelector('.main-container');
        if (mainContainer) document.body.insertBefore(alertEl, mainContainer);
        else document.body.appendChild(alertEl);
    }
    alertEl.className = `alert alert-${type} alert-dismissible fade show`;
    alertEl.textContent = message;

    const closeBtn = document.createElement('button');
    closeBtn.type = 'button';
    closeBtn.className = 'btn-close';
    closeBtn.setAttribute('data-bs-dismiss', 'alert');
    closeBtn.setAttribute('aria-label', 'Close');
    alertEl.appendChild(closeBtn);

    if (type !== 'danger') {
        setTimeout(() => {
            const currentAlert = document.getElementById('feedback-alert');
            if (currentAlert && currentAlert === alertEl) {
                bootstrap.Alert.getOrCreateInstance(currentAlert)?.close();
            }
        }, 5000);
    }
}

export async function refreshSyncStatusBadge(forceRemoteCheck = true) {
    const badge = document.getElementById('git-sync-badge');
    const globalAlert = document.getElementById('git-global-warning-alert');
    try {
        const endpoint = forceRemoteCheck ? '/api/sync/check-updates' : '/api/sync/status';
        const statusData = await fetchJson(endpoint, { method: forceRemoteCheck ? 'POST' : 'GET' });
        const seedInfo = statusData.initial_seed_info;
        if (seedInfo && seedInfo.status !== 'already_seeded') {
            if (seedInfo.status === 'downloaded') {
                showAlert(
                    seedInfo.message || 'De nieuwste componentpakketten zijn automatisch gedownload van GitHub.',
                    'success'
                );
            } else if (seedInfo.status === 'fallback') {
                showAlert(
                    seedInfo.message || 'Geen netwerkverbinding. Ingebouwde pakketten geïnstalleerd als fallback.',
                    'warning'
                );
            }
            seedInfo.status = 'already_seeded';
        }
        if (badge) {
            badge.classList.remove('d-none');
            if (statusData.is_offline) {
                badge.className = 'badge bg-secondary ms-1';
                badge.textContent = 'Offline';
                badge.title = 'Geen internetverbinding - Lokale modus actief';
            } else if (statusData.remote_updates_available > 0) {
                badge.className = 'badge bg-warning text-dark ms-1';
                badge.textContent = `${statusData.remote_updates_available} Update(s)`;
                badge.title = `${statusData.remote_updates_available} component(en) bijgewerkt in remote repository`;
            } else if (statusData.global_metadata_out_of_sync) {
                badge.className = 'badge bg-danger ms-1';
                badge.textContent = 'Unsynced!';
                badge.title = 'Globale metadata niet gepusht';
            } else {
                badge.className = 'badge bg-success ms-1';
                badge.textContent = 'Synced';
                badge.title = 'Alle componenten up-to-date';
            }
        }
        if (globalAlert) {
            globalAlert.classList.toggle('d-none', !statusData.global_metadata_out_of_sync);
        }
    } catch (err) {
        console.error('Failed to refresh sync status badge:', err);
        if (badge) {
            badge.classList.remove('d-none');
            badge.className = 'badge bg-secondary ms-1';
            badge.textContent = 'Offline';
            badge.title = 'Geen netwerkverbinding';
        }
    }
}
