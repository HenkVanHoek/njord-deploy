// src/editor_app/static/js/editor/workspace_render.js
/* global bootstrap, CodeMirror */
// Component workspace rendering, CodeMirror template editor, Jinja snippet buttons, and file import.

import { renderEditor, renderVariablesPane } from '../../ui_render_utils.js';
import {
    handleDeleteComponent,
    handleSaveChanges,
    runValidation,
} from './save_and_validation.js';
import {
    clearAllDirtyState,
    editorState,
    fetchJson,
    fetchText,
    getEditorElements,
    markTabAsDirty,
    refreshSyncStatusBadge,
    showAlert,
} from './state.js';
import { setupConfigsPane } from './workspace_configs.js';

function handleVariablesStateAndRender(indexToRemove) {
    if (indexToRemove !== undefined) editorState.currentVariables.splice(indexToRemove, 1);
    if (editorState.internalRenderVariablesRows) editorState.internalRenderVariablesRows();
}

function handleAddVariable() {
    editorState.currentVariables.push({
        id: '',
        label: '',
        description: '',
        type: 'text',
        source: '',
        default: '',
        required: '',
    });
    handleVariablesStateAndRender();
    markTabAsDirty('variables-pane');
}

function setupEditorImportFeatures() {
    const editorWrapper = document.getElementById('editor-wrapper');
    const importBtn = document.getElementById('import-template-btn');
    const fileInput = document.getElementById('template-file-input');
    if (!editorWrapper || !importBtn || !fileInput || !editorState.codeEditor) return;
    if (editorWrapper.dataset.importBound === 'true') return;
    editorWrapper.dataset.importBound = 'true';

    const handleFile = (file) => {
        const reader = new FileReader();
        reader.onload = (e) => {
            if (editorState.codeEditor) {
                editorState.codeEditor.setValue(e.target.result);
                markTabAsDirty('template-pane');
                showAlert('Template imported successfully!');
            }
        };
        reader.onerror = () => showAlert('Error reading the file.', 'danger');
        reader.readAsText(file);
    };

    importBtn.addEventListener('click', () => fileInput.click());
    fileInput.addEventListener('change', (event) => {
        const file = event.target.files[0];
        if (file) handleFile(file);
    });
    editorWrapper.addEventListener('dragover', (e) => {
        e.preventDefault();
        editorWrapper.classList.add('drag-over');
    });
    editorWrapper.addEventListener('dragleave', () => editorWrapper.classList.remove('drag-over'));
    editorWrapper.addEventListener('drop', (e) => {
        e.preventDefault();
        editorWrapper.classList.remove('drag-over');
        const file = e.dataTransfer.files[0];
        if (file) handleFile(file);
    });
}

function insertCodeSnippet(snippet) {
    if (!editorState.codeEditor) return;
    const doc = editorState.codeEditor.getDoc();
    doc.replaceRange(snippet, doc.getCursor());
    editorState.codeEditor.focus();
    markTabAsDirty('template-pane');
}

function rebindButtonClick(el, handler) {
    if (!el) return null;
    const fresh = el.cloneNode(true);
    el.replaceWith(fresh);
    fresh.addEventListener('click', handler);
    return fresh;
}

function bindTemplateToolbarButtons(componentId) {
    rebindButtonClick(document.getElementById('validate-template-btn'), () => runValidation(componentId));

    rebindButtonClick(document.getElementById('btn-mark-component-tested'), async () => {
        try {
            const testStatus = document.getElementById('comp-test-status')?.value || 'stable';
            const res = await fetchJson(`/api/components/${componentId}/mark-tested`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ test_status: testStatus }),
            });
            if (res && res.status === 'success') {
                const label = document.getElementById('comp-tested-date-label');
                if (label) label.textContent = new Date().toLocaleString('nl-NL');
                showAlert(`Component '${componentId}' succesvol gemarkeerd als geverifieerd (${testStatus})!`, 'success');
                refreshSyncStatusBadge();
            } else {
                showAlert(`Fout bij markeren van component '${componentId}' als geverifieerd.`, 'danger');
            }
        } catch (err) {
            console.error('Error marking component as verified:', err);
            showAlert('Fout bij markeren als geverifieerd: ' + err.message, 'danger');
        }
    });

    rebindButtonClick(document.getElementById('add-header-btn'), () => {
        if (!editorState.codeEditor) return;
        const currentVal = editorState.codeEditor.getValue();
        if (currentVal.startsWith('# status:')) {
            showAlert('Metadata header is already present in this template.', 'info');
            return;
        }
        const header =
            '# status: "untested"\n' +
            '# last_tested_version: "none"\n' +
            '# platform_notes: "None"\n' +
            '# breaking_changes: "None"\n';
        editorState.codeEditor.setValue(header + currentVal);
        markTabAsDirty('template-pane');
        showAlert('Metadata header added successfully!', 'success');
    });

    document.querySelectorAll('.jinja-var-badge').forEach((badge) => {
        rebindButtonClick(badge, () => insertCodeSnippet(`{{ ${badge.getAttribute('data-var')} }}`));
    });

    rebindButtonClick(document.getElementById('insert-podman-condition-btn'), (e) => {
        e.preventDefault();
        insertCodeSnippet(
            "{%- if CONTAINER_ENGINE == 'podman' %}\n    # Podman specific settings\n{%- else %}\n    # Standard Docker settings\n{%- endif %}\n"
        );
    });

    rebindButtonClick(document.getElementById('insert-lxc-condition-btn'), (e) => {
        e.preventDefault();
        insertCodeSnippet(
            "{%- if TARGET_MODE == 'lxc' %}\n    # LXC container settings\n{%- else %}\n    # QEMU VM settings\n{%- endif %}\n"
        );
    });
}

async function loadTemplateContent(componentId) {
    if (!editorState.codeEditor) return;
    if (editorState.codeEditor.dirtyMarker) {
        editorState.codeEditor.off('change', editorState.codeEditor.dirtyMarker);
    }
    try {
        const templateText = await fetchText(`/api/components/${componentId}/template`);
        editorState.codeEditor.setValue(templateText);
    } catch (error) {
        console.error(`Failed to load template for ${componentId}:`, error);
        editorState.codeEditor.setValue(`# Error: Failed to load template.\n# ${error.message}`);
    } finally {
        if (editorState.codeEditor.dirtyMarker) {
            editorState.codeEditor.on('change', editorState.codeEditor.dirtyMarker);
        }
    }
}

async function applicationRenderEditor(details, callbacks) {
    const componentId = details.id;
    editorState.currentVariables = details.required_variables || [];

    renderEditor(
        details,
        editorState.componentData,
        markTabAsDirty,
        (id) => handleSaveChanges(id, callbacks),
        (id) => handleDeleteComponent(id, callbacks)
    );

    editorState.internalRenderVariablesRows = renderVariablesPane({
        variables: editorState.currentVariables,
        renderAllRowsCallback: handleVariablesStateAndRender,
        markTabDirtyCallback: () => markTabAsDirty('variables-pane'),
        onAddVariable: handleAddVariable,
    });

    rebindButtonClick(document.getElementById('add-variable-btn'), handleAddVariable);

    if (!editorState.codeEditor) {
        const currentTheme = document.documentElement.getAttribute('data-theme') || 'futuristic-dark';
        const isLight = currentTheme === 'light' || currentTheme === 'high-contrast-light';
        editorState.codeEditor = CodeMirror.fromTextArea(document.getElementById('template-editor'), {
            lineNumbers: true,
            mode: 'yaml',
            theme: isLight ? 'default' : 'material-darker',
            tabSize: 2,
        });
    }
    if (editorState.codeEditor.dirtyMarker) {
        editorState.codeEditor.off('change', editorState.codeEditor.dirtyMarker);
    }
    const dirtyMarker = () => markTabAsDirty('template-pane');
    editorState.codeEditor.on('change', dirtyMarker);
    editorState.codeEditor.dirtyMarker = dirtyMarker;

    setupEditorImportFeatures();
    bindTemplateToolbarButtons(componentId);

    const { placeholder, editorContent } = getEditorElements();
    placeholder?.classList.add('d-none');
    editorContent?.classList.remove('d-none');
    setTimeout(() => {
        if (editorState.codeEditor) editorState.codeEditor.setSize('100%', '100%');
    }, 50);
    await loadTemplateContent(componentId);
    await setupConfigsPane(componentId);
}

export async function loadComponentDetails(componentId, force = false, callbacks) {
    if (editorState.dirtyTabs.size > 0 && !force) {
        if (!confirm('You have unsaved changes that will be lost. Are you sure?')) return;
    }
    clearAllDirtyState();

    document.querySelectorAll('.component-list-item').forEach((item) => item.classList.remove('active'));
    const activeLink = document.querySelector(`.component-list-item[data-component-id="${componentId}"]`);
    if (activeLink) {
        activeLink.classList?.add('active');
        const wrapper = activeLink.closest('.component-list-wrapper');
        if (wrapper && !wrapper.classList.contains('show')) {
            bootstrap.Collapse.getOrCreateInstance(wrapper)?.show();
        }
    }

    const { placeholder, editorContent, editorPane } = getEditorElements();
    placeholder?.classList.add('d-none');
    editorContent?.classList.add('d-none');

    if (!document.getElementById('loading-indicator')) {
        const loader = document.createElement('div');
        loader.id = 'loading-indicator';
        loader.className = 'text-center text-muted';
        loader.textContent = 'Loading...';
        editorPane?.appendChild(loader);
    }

    try {
        const details = await fetchJson(`/api/components/${componentId}`);
        details.id = componentId;
        await applicationRenderEditor(details, callbacks);
    } catch (error) {
        console.error('Error loading component details:', error);
        editorContent?.classList.add('d-none');
        if (placeholder) {
            placeholder.classList.remove('d-none');
            placeholder.textContent = '';
            const failHeader = document.createElement('h4');
            failHeader.className = 'text-danger';
            failHeader.textContent = `Failed to load details: ${error.message}`;
            placeholder.appendChild(failHeader);
        }
    } finally {
        document.getElementById('loading-indicator')?.remove();
    }
}
