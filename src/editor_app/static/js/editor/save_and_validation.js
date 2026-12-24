// src/editor_app/static/js/editor/save_and_validation.js
// Metadata/variables/template/config save handlers, conflict gatekeeper, template validation, and deletion.

import {
    clearAllDirtyState,
    collectVariablesFromDOM,
    editorState,
    fetchJson,
    fetchText,
    getEditorElements,
    refreshSyncStatusBadge,
    showAlert,
    updateUiForDirtyState,
} from './state.js';

function buildMetadataPayload() {
    const portInput = document.getElementById('comp-traefik-port');
    const uiPortInput = document.getElementById('comp-ui-port-variable');
    const splitCsv = (id) =>
        document.getElementById(id).value.split(',').map((s) => s.trim()).filter(Boolean);

    return {
        name: document.getElementById('comp-name').value,
        description: document.getElementById('comp-desc').value,
        group: document.getElementById('comp-group').value || null,
        package_id: document.getElementById('comp-package-id').value || null,
        tags: splitCsv('comp-tags'),
        resource_profile: {
            cpu: document.getElementById('comp-cpu').value,
            ram: document.getElementById('comp-ram').value,
            storage_type: document.getElementById('comp-storage').value,
            recommended_cores: parseInt(document.getElementById('comp-lxc-cores').value, 10) || null,
            recommended_ram_mb: parseInt(document.getElementById('comp-lxc-ram').value, 10) || null,
            recommended_storage_gb: parseInt(document.getElementById('comp-lxc-storage').value, 10) || null,
        },
        depends_on: splitCsv('comp-deps'),
        conflicts_with: splitCsv('comp-conflicts'),
        has_ui: document.getElementById('comp-has-ui').checked,
        has_configuration: document.getElementById('comp-has-config').checked,
        has_traefik_support: document.getElementById('comp-has-traefik').checked,
        test_status: document.getElementById('comp-test-status')?.value || 'untested',
        ui_port_variable: uiPortInput ? uiPortInput.value.trim() || null : null,
        ui_path: document.getElementById('comp-ui-path')?.value.trim() || null,
        traefik_internal_port: portInput.disabled ? null : parseInt(portInput.value, 10) || null,
        ai_instructions: document.getElementById('comp-ai-instructions')?.value.trim() || null,
        supported_matrix: {
            modes: [
                document.getElementById('comp-matrix-lxc')?.checked ? 'lxc' : null,
                document.getElementById('comp-matrix-vm')?.checked ? 'vm' : null,
            ].filter(Boolean),
            engines: [
                document.getElementById('comp-matrix-docker')?.checked ? 'docker' : null,
                document.getElementById('comp-matrix-podman')?.checked ? 'podman' : null,
            ].filter(Boolean),
            notes: document.getElementById('comp-matrix-notes')?.value.trim() || '',
        },
    };
}

async function saveMetadata(componentId) {
    const payload = buildMetadataPayload();
    if (payload.has_ui && !payload.ui_port_variable) {
        showAlert(
            "Validation Error: 'UI Port Variable' (or port number) is required when 'Has Web UI' is checked.",
            'danger'
        );
        throw new Error('UI Port Variable is required when Has Web UI is checked.');
    }
    await fetchJson(`/api/components/${componentId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
    });
}

async function saveVariables(componentId) {
    await fetchJson(`/api/components/${componentId}/variables`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ variables: collectVariablesFromDOM() }),
    });
}

async function saveTemplate(componentId) {
    if (!editorState.codeEditor) return;
    await fetchText(`/api/components/${componentId}/template`, {
        method: 'PUT',
        headers: { 'Content-Type': 'text/plain' },
        body: editorState.codeEditor.getValue(),
    });
}

async function saveConfigs(componentId) {
    if (!editorState.dirtyTabs.has('configs-pane')) return;
    if (editorState.configCodeEditor && editorState.activeConfigFile) {
        editorState.currentConfigs[editorState.activeConfigFile] =
            editorState.configCodeEditor.getValue();
    }
    for (const [filename, content] of Object.entries(editorState.currentConfigs)) {
        await fetchText(
            `/api/components/${componentId}/configs/${encodeURIComponent(filename)}`,
            {
                method: 'PUT',
                headers: { 'Content-Type': 'text/plain' },
                body: content,
            }
        );
    }
}

async function runConflictGatekeeper(componentId) {
    const conflictsWithList = document
        .getElementById('comp-conflicts')
        .value.split(',')
        .map((s) => s.trim())
        .filter(Boolean);
    try {
        await fetchJson(`/api/components/${componentId}/validate_metadata_conflicts`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ conflicts_with: conflictsWithList }),
        });
        return true;
    } catch (error) {
        showAlert(`Conflict Validation Failed: ${error.message}`, 'danger');
        return false;
    }
}

export async function handleSaveChanges(componentId, callbacks) {
    const { saveChangesBtn } = getEditorElements();
    saveChangesBtn.disabled = true;
    saveChangesBtn.innerHTML = '<span class="spinner-border spinner-border-sm"></span> Saving...';

    try {
        if (!(await runConflictGatekeeper(componentId))) return;
        await Promise.all([
            saveMetadata(componentId),
            saveVariables(componentId),
            saveTemplate(componentId),
            saveConfigs(componentId),
        ]);
        showAlert('All changes saved successfully!', 'success');
        clearAllDirtyState();
        await callbacks.loadComponents();
        await refreshSyncStatusBadge();
        document
            .querySelector(`.component-list-item[data-component-id="${componentId}"]`)
            ?.classList.add('active');
    } catch (error) {
        console.error('Error saving changes:', error);
        showAlert(`Error: ${error.message}`, 'danger');
    } finally {
        saveChangesBtn.innerHTML = '<i class="bi bi-save"></i> Save All Changes';
        updateUiForDirtyState();
    }
}

export async function runValidation(componentId) {
    const validateBtn = document.getElementById('validate-template-btn');
    if (validateBtn) {
        validateBtn.disabled = true;
        validateBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span> Validating...';
    }
    const validVariables = collectVariablesFromDOM().filter((v) => v.id && v.id.trim() !== '');
    try {
        const response = await fetchJson(`/api/components/${componentId}/validate`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                template_content: editorState.codeEditor ? editorState.codeEditor.getValue() : '',
                variables: validVariables,
            }),
        });
        showAlert(response.message, 'success');
        return true;
    } catch (error) {
        showAlert(error.message, 'danger');
        return false;
    } finally {
        if (validateBtn) {
            validateBtn.disabled = false;
            validateBtn.innerHTML = '<i class="bi bi-check-circle"></i> Validate Template';
        }
    }
}

export async function handleDeleteComponent(componentId, callbacks) {
    if (!confirm(`Are you sure you want to delete the component '${componentId}'?`)) return;
    const { editorContent, placeholder } = getEditorElements();
    try {
        await fetch(`/api/components/${componentId}`, {
            method: 'DELETE',
            credentials: 'same-origin',
        });
        showAlert(`Component '${componentId}' deleted successfully!`, 'success');
        editorContent?.classList.add('d-none');
        placeholder?.classList.remove('d-none');
        await callbacks.loadComponents();
        await refreshSyncStatusBadge();
    } catch (error) {
        showAlert(`Error deleting component: ${error.message}`, 'danger');
    }
}
