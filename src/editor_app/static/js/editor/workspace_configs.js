// src/editor_app/static/js/editor/workspace_configs.js
/* global CodeMirror */
// Companion configuration files tab (CodeMirror editor, file selector, add/delete config templates).

import { editorState, fetchJson, markTabAsDirty, showAlert } from './state.js';

const MODE_MAP = {
    yaml: 'yaml',
    yml: 'yaml',
    json: 'javascript',
    xml: 'xml',
    conf: 'yaml',
    caddyfile: 'yaml',
    sh: 'shell',
};

function getCodeMirrorMode(filename) {
    const ext = filename.split('.').pop().toLowerCase();
    return MODE_MAP[ext] || 'yaml';
}

function ensureConfigCodeEditor() {
    if (editorState.configCodeEditor) return editorState.configCodeEditor;
    const currentAppTheme = document.documentElement.getAttribute('data-theme') || 'futuristic-dark';
    const isLight = currentAppTheme === 'light' || currentAppTheme === 'high-contrast-light';
    const textarea = document.getElementById('config-editor-textarea');
    if (textarea) {
        editorState.configCodeEditor = CodeMirror.fromTextArea(textarea, {
            lineNumbers: true,
            mode: 'yaml',
            theme: isLight ? 'default' : 'material-darker',
            tabSize: 2,
        });
    }
    return editorState.configCodeEditor;
}

function loadConfigIntoCodeMirror(filename, content) {
    const cm = editorState.configCodeEditor;
    if (!cm) return;
    if (cm.dirtyMarker) cm.off('change', cm.dirtyMarker);
    cm.setValue(content !== undefined ? content : '');
    if (filename) cm.setOption('mode', getCodeMirrorMode(filename));
    if (cm.dirtyMarker) cm.on('change', cm.dirtyMarker);
    setTimeout(() => {
        if (editorState.configCodeEditor) {
            editorState.configCodeEditor.refresh();
            editorState.configCodeEditor.setSize('100%', '100%');
        }
    }, 50);
}

function rebindClick(el, handler) {
    if (!el) return null;
    const fresh = el.cloneNode(true);
    el.replaceWith(fresh);
    fresh.addEventListener('click', handler);
    return fresh;
}

function bindConfigFileActions(componentId, ui) {
    const freshSelect = ui.fileSelect.cloneNode(true);
    ui.fileSelect.replaceWith(freshSelect);
    ui.fileSelect = freshSelect;

    ui.fileSelect.addEventListener('change', () => {
        if (editorState.configCodeEditor && editorState.activeConfigFile) {
            editorState.currentConfigs[editorState.activeConfigFile] =
                editorState.configCodeEditor.getValue();
        }
        const newFile = ui.fileSelect.value;
        if (!newFile || editorState.currentConfigs[newFile] === undefined) return;
        editorState.activeConfigFile = newFile;
        loadConfigIntoCodeMirror(newFile, editorState.currentConfigs[newFile]);
        if (ui.mountHint) ui.mountHint.textContent = `{{ DATA_ROOT }}/${componentId}/${newFile}`;
    });

    rebindClick(ui.addBtn, () => {
        const name = prompt('Enter configuration file name (e.g., config.yaml, Caddyfile, settings.json):');
        if (!name || !name.trim()) return;
        const cleanName = name.trim();
        if (editorState.currentConfigs[cleanName] !== undefined) {
            showAlert(`File '${cleanName}' already exists.`, 'warning');
            return;
        }
        editorState.currentConfigs[cleanName] = `# Configuration file for ${componentId}\n`;
        const opt = document.createElement('option');
        opt.value = cleanName;
        opt.textContent = cleanName;
        opt.selected = true;
        ui.fileSelect.appendChild(opt);
        ui.fileSelect.value = cleanName;
        editorState.activeConfigFile = cleanName;
        ui.noConfigsMsg?.classList.add('d-none');
        ui.editorWrapper?.classList.remove('d-none');
        const delBtn = document.getElementById('btn-delete-config-file');
        if (delBtn) delBtn.disabled = false;
        loadConfigIntoCodeMirror(cleanName, editorState.currentConfigs[cleanName]);
        if (ui.tabCount) ui.tabCount.textContent = String(Object.keys(editorState.currentConfigs).length);
        if (ui.mountHint) ui.mountHint.textContent = `{{ DATA_ROOT }}/${componentId}/${cleanName}`;
        markTabAsDirty('configs-pane');
    });

    rebindClick(ui.deleteBtn, async () => {
        if (!editorState.activeConfigFile) return;
        if (!confirm(`Are you sure you want to delete '${editorState.activeConfigFile}'?`)) return;
        try {
            await fetchJson(
                `/api/components/${componentId}/configs/${encodeURIComponent(editorState.activeConfigFile)}`,
                { method: 'DELETE' }
            );
            delete editorState.currentConfigs[editorState.activeConfigFile];
            showAlert(`Configuration file '${editorState.activeConfigFile}' deleted.`, 'success');
            await setupConfigsPane(componentId);
            markTabAsDirty('configs-pane');
        } catch (err) {
            console.error('Failed to delete config file:', err);
            showAlert('Error deleting configuration file: ' + err.message, 'danger');
        }
    });
}

export async function setupConfigsPane(componentId) {
    const ui = {
        fileSelect: document.getElementById('config-file-select'),
        tabCount: document.getElementById('configs-tab-count'),
        noConfigsMsg: document.getElementById('no-configs-msg'),
        editorWrapper: document.getElementById('config-editor-wrapper'),
        addBtn: document.getElementById('btn-add-config-file'),
        deleteBtn: document.getElementById('btn-delete-config-file'),
        mountHint: document.getElementById('config-mount-hint'),
    };
    if (!ui.fileSelect) return;

    ui.fileSelect.innerHTML = '';
    editorState.currentConfigs = {};
    editorState.activeConfigFile = null;

    try {
        const data = await fetchJson(`/api/components/${componentId}/configs`);
        editorState.currentConfigs = (data && data.configs) || {};
    } catch (e) {
        console.error('Error fetching component configs:', e);
        editorState.currentConfigs = {};
    }

    const filenames = Object.keys(editorState.currentConfigs);
    if (ui.tabCount) ui.tabCount.textContent = String(filenames.length);

    if (filenames.length === 0) {
        ui.noConfigsMsg?.classList.remove('d-none');
        ui.editorWrapper?.classList.add('d-none');
        if (ui.deleteBtn) ui.deleteBtn.disabled = true;
        if (ui.mountHint) ui.mountHint.textContent = `{{ DATA_ROOT }}/${componentId}/...`;
    } else {
        ui.noConfigsMsg?.classList.add('d-none');
        ui.editorWrapper?.classList.remove('d-none');
        if (ui.deleteBtn) ui.deleteBtn.disabled = false;
        filenames.forEach((fn, idx) => {
            const opt = document.createElement('option');
            opt.value = fn;
            opt.textContent = fn;
            if (idx === 0) opt.selected = true;
            ui.fileSelect.appendChild(opt);
        });
        editorState.activeConfigFile = filenames[0];
        ui.fileSelect.value = editorState.activeConfigFile;
        if (ui.mountHint) ui.mountHint.textContent = `{{ DATA_ROOT }}/${componentId}/${editorState.activeConfigFile}`;
    }

    const cm = ensureConfigCodeEditor();
    if (cm) {
        const configDirtyMarker = () => {
            if (editorState.activeConfigFile) {
                editorState.currentConfigs[editorState.activeConfigFile] = cm.getValue();
                markTabAsDirty('configs-pane');
            }
        };
        if (cm.dirtyMarker) cm.off('change', cm.dirtyMarker);
        cm.dirtyMarker = configDirtyMarker;
        loadConfigIntoCodeMirror(
            editorState.activeConfigFile,
            editorState.activeConfigFile ? editorState.currentConfigs[editorState.activeConfigFile] : ''
        );
    }

    const configsTabBtn = document.getElementById('configs-tab');
    if (configsTabBtn && !configsTabBtn.dataset.listenerAttached) {
        configsTabBtn.dataset.listenerAttached = 'true';
        configsTabBtn.addEventListener('shown.bs.tab', () => {
            if (editorState.configCodeEditor) {
                editorState.configCodeEditor.refresh();
                editorState.configCodeEditor.setSize('100%', '100%');
            }
        });
    }

    bindConfigFileActions(componentId, ui);
}
