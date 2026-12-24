// src/editor_app/static/js/editor/ai_generator_modal.js
/* global bootstrap */
// AI Component Generator modal: progress stepper, SSE stream reader, preview population, and save.

import { createAiProviderController } from './ai_provider_config.js';
import { fetchJson, refreshSyncStatusBadge, showAlert } from './state.js';

function setStepState(stepId, state, detailText) {
    const stepEl = document.getElementById(`ai-pstep-${stepId}`);
    const badgeEl = document.getElementById(`ai-pstep-${stepId}-badge`);
    const iconEl = document.getElementById(`ai-pstep-${stepId}-icon`);
    const descEl = document.getElementById(`ai-pstep-${stepId}-desc`);
    if (!stepEl || !badgeEl || !iconEl) return;
    if (detailText && descEl) descEl.textContent = detailText;

    badgeEl.style.width = '32px';
    badgeEl.style.height = '32px';
    if (state === 'active') {
        stepEl.classList.remove('opacity-50', 'text-muted');
        badgeEl.className = 'badge rounded-circle p-2 bg-primary d-flex align-items-center justify-content-center';
        iconEl.className = 'bi bi-arrow-repeat spin';
    } else if (state === 'done') {
        stepEl.classList.remove('opacity-50', 'text-muted');
        badgeEl.className = 'badge rounded-circle p-2 bg-success text-white d-flex align-items-center justify-content-center';
        iconEl.className = 'bi bi-check-circle-fill';
    } else {
        stepEl.classList.add('opacity-50');
        badgeEl.className = 'badge rounded-circle p-2 bg-secondary d-flex align-items-center justify-content-center';
        iconEl.className = 'bi bi-circle';
    }
}

function updateAIProgress(currentStep, detail) {
    const order = ['fetch', 'init', 'generate', 'validate'];
    const mapped = currentStep === 'fetch_repo' ? 'fetch' : currentStep === 'init_llm' ? 'init' : currentStep;
    let found = false;
    for (const k of order) {
        if (k === mapped) {
            setStepState(k, 'active', detail);
            found = true;
        } else {
            setStepState(k, found ? 'pending' : 'done');
        }
    }
}

function resetAIProgress() {
    setStepState('fetch', 'active', 'Retrieving README and Compose files...');
    setStepState('init', 'pending', 'Waiting to initialize LLM engine...');
    setStepState('generate', 'pending', 'Drafting Docker Compose template & variables...');
    setStepState('validate', 'pending', 'Verifying persistent volume paths, permissions & ports...');
}

async function readAiSseStream(response) {
    const reader = response.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';
    let resultPayload = null;
    let doneReading = false;

    while (!doneReading) {
        const { done, value } = await reader.read();
        if (done) { doneReading = true; break; }
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop();

        for (const line of lines) {
            const trimmed = line.trim();
            if (!trimmed.startsWith('data:')) continue;
            const jsonStr = trimmed.slice(5).trim();
            if (!jsonStr) continue;
            let evt;
            try { evt = JSON.parse(jsonStr); } catch (_err) { continue; }
            if (evt.type === 'progress') updateAIProgress(evt.step, evt.detail);
            else if (evt.type === 'result') resultPayload = evt;
            else if (evt.type === 'error') throw new Error(evt.error || 'AI generation failed');
        }
    }
    return resultPayload;
}

function populateAiPreviewUI(generatedData, previewEls) {
    const meta = (generatedData && generatedData.metadata) || generatedData || {};
    if (previewEls.id) previewEls.id.value = generatedData.id || '';

    const dupBadge = document.getElementById('ai-duplicate-badge');
    const sugBtn = document.getElementById('ai-use-suggested-id-btn');
    const sugLbl = document.getElementById('ai-suggested-id-label');
    const isDup = Boolean(generatedData?.is_duplicate && generatedData?.suggested_id);
    dupBadge?.classList.toggle('d-none', !isDup);
    if (sugBtn && sugLbl) {
        sugBtn.classList.toggle('d-none', !isDup);
        if (isDup) {
            sugLbl.textContent = generatedData.suggested_id;
            sugBtn.setAttribute('data-suggested-id', generatedData.suggested_id);
        }
    }

    if (previewEls.name) previewEls.name.value = meta.name || '';
    if (previewEls.group) previewEls.group.value = meta.group || '';
    if (previewEls.pkg) previewEls.pkg.value = meta.package_id || 'None (General)';
    if (previewEls.desc) previewEls.desc.value = meta.description || '';
    if (previewEls.image) previewEls.image.value = meta.image_name || '';
    if (previewEls.conflicts) previewEls.conflicts.value = (meta.conflicts_with || []).join(', ');
    if (previewEls.compose) previewEls.compose.value = generatedData.docker_compose || '';
    if (previewEls.overwrite) previewEls.overwrite.checked = false;

    const warnContainer = document.getElementById('ai-warnings-container');
    const warnList = document.getElementById('ai-warnings-list');
    if (warnContainer && warnList) {
        warnList.innerHTML = '';
        const warnings = generatedData.security_warnings || [];
        warnings.forEach((w) => {
            const li = document.createElement('li');
            li.textContent = String(w);
            warnList.appendChild(li);
        });
        warnContainer.classList.toggle('d-none', warnings.length === 0);
    }

    previewEls.varsBody.innerHTML = '';
    (generatedData.variables || []).forEach((v) => {
        const tr = document.createElement('tr');
        [v.id, v.label, v.type, v.default, v.description].forEach((val) => {
            const td = document.createElement('td');
            td.textContent = val || '';
            tr.appendChild(td);
        });
        previewEls.varsBody.appendChild(tr);
    });

    previewEls.configSelector.innerHTML = '';
    const configs = generatedData.config_templates || {};
    const names = Object.keys(configs);
    if (names.length > 0) {
        names.forEach((name) => {
            const opt = document.createElement('option');
            opt.value = name;
            opt.textContent = name;
            previewEls.configSelector.appendChild(opt);
        });
        previewEls.configContent.value = configs[names[0]];
    } else {
        const opt = document.createElement('option');
        opt.textContent = 'No configuration templates generated';
        previewEls.configSelector.appendChild(opt);
        previewEls.configContent.value = '';
    }
}

function showAiErrorStep(err, errorTitle, form, inputStep) {
    const errorStep = document.getElementById('ai-error-step');
    const errorTitleEl = document.getElementById('ai-error-title');
    const errorMsgEl = document.getElementById('ai-error-msg');
    if (!errorStep || !errorTitleEl || !errorMsgEl) {
        showAlert(`AI Generation failed: ${err.message}`, 'danger');
        inputStep.classList.remove('d-none');
        return;
    }
    errorTitleEl.textContent = errorTitle || 'AI Generation Failed';
    errorMsgEl.textContent = err.message || 'Failed to communicate with AI API.';

    const retryBtn = document.getElementById('ai-error-retry-btn');
    const cancelBtn = document.getElementById('ai-error-cancel-btn');
    const newRetry = retryBtn.cloneNode(true);
    const newCancel = cancelBtn.cloneNode(true);
    retryBtn.parentNode.replaceChild(newRetry, retryBtn);
    cancelBtn.parentNode.replaceChild(newCancel, cancelBtn);

    newRetry.addEventListener('click', () => {
        errorStep.classList.add('d-none');
        form.requestSubmit();
    });
    newCancel.addEventListener('click', () => {
        errorStep.classList.add('d-none');
        inputStep.classList.remove('d-none');
    });
    errorStep.classList.remove('d-none');
}

function normalizeMetadataBeforeSave(generatedData, previewEls) {
    if (!generatedData.metadata || Object.keys(generatedData.metadata).length === 0) {
        generatedData.metadata = {
            name: previewEls.name?.value.trim() || generatedData.name || '',
            description: previewEls.desc?.value.trim() || generatedData.description || '',
            group: previewEls.group?.value.trim() || generatedData.group || '',
            image_name: previewEls.image?.value.trim() || generatedData.image_name || '',
            package_id: generatedData.package_id || null,
            tags: generatedData.tags || [],
            resource_profile: generatedData.resource_profile || {},
            depends_on: generatedData.depends_on || [],
            conflicts_with: generatedData.conflicts_with || [],
            has_ui: generatedData.has_ui || false,
            has_configuration: generatedData.has_configuration || false,
            has_traefik_support: generatedData.has_traefik_support || false,
            ui_port_variable: generatedData.ui_port_variable || null,
            ui_path: generatedData.ui_path || null,
            traefik_internal_port: generatedData.traefik_internal_port || null,
        };
        return;
    }
    if (previewEls.name?.value.trim()) generatedData.metadata.name = previewEls.name.value.trim();
    if (previewEls.group?.value.trim()) generatedData.metadata.group = previewEls.group.value.trim();
    if (previewEls.desc) generatedData.metadata.description = previewEls.desc.value.trim();
    if (previewEls.image?.value.trim()) generatedData.metadata.image_name = previewEls.image.value.trim();
}

async function handleSaveAiComponent(generatedData, previewEls, modal, callbacks) {
    const finalId = (previewEls.id ? previewEls.id.value.trim().toLowerCase() : '') || generatedData.id;
    if (!finalId) {
        showAlert('A valid Component ID is required.', 'danger');
        return;
    }
    generatedData.id = finalId;
    normalizeMetadataBeforeSave(generatedData, previewEls);
    generatedData.overwrite = previewEls.overwrite ? previewEls.overwrite.checked : false;

    const response = await fetch('/api/components/ai', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(generatedData),
    });

    if (!response.ok) {
        const errData = await response.json().catch(() => ({}));
        if (response.status === 409 && errData.code === 'component_exists') {
            const suggested = errData.suggested_id || `${finalId}-1`;
            const useSuggested = confirm(
                `Component '${finalId}' already exists in your library.\n\n` +
                    `• Click [OK] to save as suggested unique ID: '${suggested}'\n` +
                    `• Click [Cancel] if you want to overwrite '${finalId}' instead.`
            );
            if (useSuggested) {
                if (previewEls.id) previewEls.id.value = suggested;
                generatedData.id = suggested;
                generatedData.overwrite = false;
            } else if (confirm(`Are you sure you want to OVERWRITE the existing component '${finalId}'?`)) {
                if (previewEls.overwrite) previewEls.overwrite.checked = true;
                generatedData.overwrite = true;
            } else {
                return;
            }
            await fetchJson('/api/components/ai', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(generatedData),
            });
        } else {
            throw new Error(errData.error || `HTTP error ${response.status}`);
        }
    }

    showAlert(`Component '${generatedData.metadata.name}' saved successfully!`, 'success');
    modal.hide();
    await callbacks.loadComponents();
    await callbacks.loadComponentDetails(generatedData.id, false);
    await refreshSyncStatusBadge();
}

function getAiPreviewElements() {
    return {
        id: document.getElementById('ai-preview-id'),
        name: document.getElementById('ai-preview-name'),
        group: document.getElementById('ai-preview-group'),
        pkg: document.getElementById('ai-preview-package'),
        desc: document.getElementById('ai-preview-desc'),
        image: document.getElementById('ai-preview-image'),
        conflicts: document.getElementById('ai-preview-conflicts'),
        overwrite: document.getElementById('ai-preview-overwrite'),
        compose: document.getElementById('ai-preview-compose'),
        varsBody: document.getElementById('ai-preview-vars-body'),
        configSelector: document.getElementById('ai-preview-config-selector'),
        configContent: document.getElementById('ai-preview-config-content'),
    };
}

async function runAiGenerationSubmit(ctx) {
    const apiKey = ctx.apiKeyInput.value.trim();
    const { provider, baseUrl, modelOverride } = ctx.providerCtrl.getProviderConfig();
    resetAIProgress();
    ctx.inputStep.classList.add('d-none');
    ctx.loadingStep.classList.remove('d-none');
    document.getElementById('ai-warnings-container')?.classList.add('d-none');

    let errorTitle = 'AI Generation Failed';
    try {
        const response = await fetch('/api/ai/generate', {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                repo_url: document.getElementById('ai-repo-url').value.trim(),
                component_id: document.getElementById('ai-component-id')?.value.trim() || '',
                custom_instructions: document.getElementById('ai-instructions').value.trim(),
                api_key: apiKey,
                save_key: Boolean(document.getElementById('ai-save-key')?.checked),
                provider,
                base_url: baseUrl,
                model: modelOverride,
                stream: true,
            }),
        });
        if (!response.ok) {
            const errData = await response.json().catch(() => ({}));
            if (errData.error) errorTitle = errData.error;
            throw new Error(errData.details || errData.error || `Request failed with status ${response.status}`);
        }
        const resultPayload = await readAiSseStream(response);
        if (!resultPayload?.data) throw new Error('No component data received from AI generator.');

        ['fetch', 'init', 'generate', 'validate'].forEach((k) => setStepState(k, 'done'));
        ctx.generatedData = resultPayload.data;
        if (ctx.packageSelect) {
            if (!ctx.generatedData.metadata) ctx.generatedData.metadata = {};
            ctx.generatedData.metadata.package_id = ctx.packageSelect.value || null;
        }
        if (apiKey) {
            ctx.apiKeyInput.value = '';
            ctx.apiKeyInput.placeholder = 'Gemini API key is configured (leave blank to keep)';
            if (resultPayload.key_saved) showAlert('API key successfully saved to .env file.', 'success');
        }
        populateAiPreviewUI(ctx.generatedData, ctx.previewEls);
        ctx.loadingStep.classList.add('d-none');
        ctx.previewStep.classList.remove('d-none');
    } catch (err) {
        ctx.loadingStep.classList.add('d-none');
        showAiErrorStep(err, errorTitle, ctx.form, ctx.inputStep);
    }
}

export function setupAIComponentModal(callbacks) {
    const createAiBtn = document.getElementById('create-new-ai-btn');
    const modalElement = document.getElementById('ai-component-modal');
    if (!createAiBtn || !modalElement) return;

    const modal = new bootstrap.Modal(modalElement);
    const ctx = {
        providerCtrl: createAiProviderController(),
        form: document.getElementById('ai-generator-form'),
        inputStep: document.getElementById('ai-input-step'),
        loadingStep: document.getElementById('ai-loading-step'),
        previewStep: document.getElementById('ai-preview-step'),
        packageSelect: document.getElementById('ai-package-id'),
        apiKeyInput: document.getElementById('ai-api-key'),
        previewEls: getAiPreviewElements(),
        generatedData: null,
    };

    createAiBtn.addEventListener('click', async () => {
        ctx.form.reset();
        ctx.providerCtrl.resetForModalOpen();
        ctx.inputStep.classList.remove('d-none');
        ctx.loadingStep.classList.add('d-none');
        ctx.previewStep.classList.add('d-none');
        ctx.generatedData = null;

        if (ctx.packageSelect) {
            ctx.packageSelect.innerHTML = '<option value="">None (General)</option>';
            const packages = await fetchJson('/api/packages').catch(() => ({}));
            Object.entries(packages).forEach(([pkgId, pkgData]) => {
                const opt = document.createElement('option');
                opt.value = pkgId;
                opt.textContent = pkgData.name || pkgId;
                ctx.packageSelect.appendChild(opt);
            });
        }
        ctx.providerCtrl.updateProviderFields();
        modal.show();
    });

    ctx.form.addEventListener('submit', (e) => {
        e.preventDefault();
        runAiGenerationSubmit(ctx);
    });

    document.getElementById('ai-use-suggested-id-btn')?.addEventListener('click', (e) => {
        const sugId = e.currentTarget.getAttribute('data-suggested-id');
        if (!sugId) return;
        if (ctx.previewEls.id) ctx.previewEls.id.value = sugId;
        if (ctx.generatedData) ctx.generatedData.id = sugId;
        e.currentTarget.classList.add('d-none');
        document.getElementById('ai-duplicate-badge')?.classList.add('d-none');
        showAlert(`Component ID updated to '${sugId}'.`, 'info');
    });

    ctx.previewEls.configSelector.addEventListener('change', () => {
        const configs = (ctx.generatedData && ctx.generatedData.config_templates) || {};
        ctx.previewEls.configContent.value = configs[ctx.previewEls.configSelector.value] || '';
    });

    document.getElementById('ai-back-btn')?.addEventListener('click', () => {
        ctx.previewStep.classList.add('d-none');
        ctx.inputStep.classList.remove('d-none');
        document.getElementById('ai-warnings-container')?.classList.add('d-none');
    });

    document.getElementById('ai-save-btn')?.addEventListener('click', async () => {
        if (!ctx.generatedData) return;
        try {
            await handleSaveAiComponent(ctx.generatedData, ctx.previewEls, modal, callbacks);
        } catch (err) {
            showAlert(`Error saving component: ${err.message}`, 'danger');
        }
    });
}
