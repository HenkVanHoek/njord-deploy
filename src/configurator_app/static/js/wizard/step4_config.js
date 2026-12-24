// src/configurator_app/static/js/wizard/step4_config.js
/* global bootstrap */
// Step 4: Per-service variable configuration, validation, pre-flight conflict analysis modal.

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

function createVariableInput(variable) {
    const inputId = `var-${escapeHTML(variable.id)}`;
    const savedValue =
        wizardState.finalVariablesCache[variable.id] !== undefined
            ? wizardState.finalVariablesCache[variable.id]
            : variable.default || '';

    let inputHTML;
    if (variable.source === 'dotenv') {
        inputHTML = `<input type="text" class="form-control form-control-sm" id="${inputId}" name="${escapeHTML(variable.id)}" value="" placeholder="******** (Managed in .env file)" disabled>`;
    } else if (variable.type === 'select' && variable.options) {
        const opts = variable.options
            .map((opt) => `<option value="${escapeHTML(opt)}" ${opt === savedValue ? 'selected' : ''}>${escapeHTML(opt)}</option>`)
            .join('');
        inputHTML = `<select class="form-select form-select-sm" id="${inputId}" name="${escapeHTML(variable.id)}">${opts}</select>`;
    } else if (variable.type === 'password') {
        inputHTML = `
            <div class="input-group input-group-sm">
                <input type="password" class="form-control form-control-sm" id="${inputId}" name="${escapeHTML(variable.id)}" value="${escapeHTML(savedValue)}">
                <button class="btn btn-outline-secondary toggle-password-btn" type="button" tabindex="-1" title="Show/Hide Password"><i class="fa-solid fa-eye"></i></button>
            </div>`;
    } else {
        inputHTML = `<input type="text" class="form-control form-control-sm" id="${inputId}" name="${escapeHTML(variable.id)}" value="${escapeHTML(savedValue)}">`;
    }

    return `
        <div class="mb-3">
            <label for="${inputId}" class="form-label"><strong>${escapeHTML(variable.label) || escapeHTML(variable.id)}</strong></label>
            ${inputHTML}
            <div class="form-text small">${escapeHTML(variable.description)}</div>
        </div>`;
}

function validateConfiguration() {
    let isValid = true;
    let errorMessage = '';
    document.querySelectorAll('#variables-container .tab-pane').forEach((tab) => {
        const compId = tab.getAttribute('data-comp-id') || tab.id.replace('v-pills-', '');
        const isCleanInstall = document.getElementById(`clean-install-checkbox-${compId}`)?.checked;
        const compData = wizardState.allSoftwareCache.find((c) => c.id === compId);

        compData?.required_variables?.forEach((variable) => {
            const input = tab.querySelector(`[name="${variable.id}"]`);
            if (!input) return;
            const isRequired =
                variable.required === 'always' ||
                (variable.required === 'clean-install' && isCleanInstall);
            if (isRequired && !input.value) {
                if (isValid) {
                    isValid = false;
                    errorMessage = `The '${variable.label || variable.id}' field is required for ${compData.name}.`;
                }
                input.classList.add('is-invalid');
            } else {
                input.classList.remove('is-invalid');
            }
        });
    });

    const reviewBtn = document.getElementById('review-selection-btn');
    if (reviewBtn) reviewBtn.disabled = !isValid;
    const errorDiv = document.getElementById('config-error-display');
    if (errorDiv) {
        errorDiv.textContent = isValid ? '' : errorMessage;
        errorDiv.style.display = isValid ? 'none' : 'block';
    }
    return isValid;
}

function addRealTimeValidation() {
    document
        .querySelectorAll('.clean-install-checkbox, #variables-container input, #variables-container select')
        .forEach((el) => {
            el.addEventListener('input', validateConfiguration);
            el.addEventListener('change', validateConfiguration);
        });
    validateConfiguration();
}

function displayAnalysisResults(analysisData, nav) {
    let warningsHTML = '';
    let expectedChangesHTML = '';
    let blockingConflictsHTML = '';
    let isBlocked = false;

    analysisData.resource_warnings?.forEach((w) => {
        warningsHTML += `<li class="list-group-item"><i class="fa-solid fa-triangle-exclamation text-warning me-2"></i><strong>${escapeHTML(w.type)} Warning:</strong> ${escapeHTML(w.message)}</li>`;
    });

    analysisData.external_conflicts?.ports?.forEach((p) => {
        if (p.conflict_type === 'EXPECTED_REINSTALLATION') {
            expectedChangesHTML += `<li class="list-group-item"><i class="fa-solid fa-arrows-rotate text-info me-2"></i><strong>Port ${p.port} Re-use:</strong> The existing service <strong>${escapeHTML(p.conflicting_service)}</strong> will be stopped and replaced by <strong>${escapeHTML(p.proposed_service)}</strong>.</li>`;
        } else {
            isBlocked = true;
            const icon = p.conflict_type === 'DANGEROUS_NATIVE_PROCESS_CONFLICT' ? 'fa-shield-halved' : 'fa-network-wired';
            blockingConflictsHTML += `<li class="list-group-item"><i class="fa-solid ${icon} text-danger me-2"></i><strong>Port ${p.port} Conflict:</strong> This port is already in use by a critical service: <strong>${escapeHTML(p.conflicting_service)}</strong>. You must change the port for <strong>${escapeHTML(p.proposed_service)}</strong> to continue.</li>`;
        }
    });

    analysisData.external_conflicts?.volumes?.forEach((v) => {
        warningsHTML += `<li class="list-group-item"><i class="fa-solid fa-folder-open text-warning me-2"></i><strong>Shared Volume:</strong> The path <strong>${escapeHTML(v.volume_path)}</strong> is already in use and will be shared with <strong>${escapeHTML(v.proposed_service)}</strong>. This is usually safe but be aware.</li>`;
    });

    const modalBodyHTML = `
        ${isBlocked ? '<div class="alert alert-danger" role="alert"><h4 class="alert-heading">Action Required</h4><p>One or more blocking conflicts were detected. Please review the items below and adjust your configuration before proceeding.</p></div>' : ''}
        ${blockingConflictsHTML ? `<h5><i class="fa-solid fa-ban me-2"></i>Blocking Conflicts</h5><ul class="list-group mb-4">${blockingConflictsHTML}</ul>` : ''}
        ${expectedChangesHTML ? `<h5><i class="fa-solid fa-info-circle me-2"></i>Expected Changes</h5><ul class="list-group mb-4">${expectedChangesHTML}</ul>` : ''}
        ${warningsHTML ? `<h5><i class="fa-solid fa-triangle-exclamation me-2"></i>Warnings</h5><ul class="list-group mb-2">${warningsHTML}</ul>` : ''}
        ${!blockingConflictsHTML && !expectedChangesHTML && !warningsHTML ? '<p class="text-center text-success"><i class="fa-solid fa-check-circle me-2"></i>No conflicts or warnings found. Your configuration looks good to go!</p>' : ''}
    `;

    document.getElementById('analysis-modal')?.remove();
    const modalHTML = `
        <div class="modal fade" id="analysis-modal" tabindex="-1" aria-labelledby="analysisModalLabel" aria-hidden="true">
          <div class="modal-dialog modal-lg modal-dialog-centered modal-dialog-scrollable">
            <div class="modal-content">
              <div class="modal-header">
                <h5 class="modal-title" id="analysisModalLabel">Pre-flight Analysis Report</h5>
                <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
              </div>
              <div class="modal-body">${modalBodyHTML}</div>
              <div class="modal-footer">
                <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Go Back &amp; Adjust</button>
                <button type="button" class="btn btn-primary" id="modal-proceed-btn" ${isBlocked ? 'disabled' : ''}>Proceed to Confirmation</button>
              </div>
            </div>
          </div>
        </div>`;
    document.body.insertAdjacentHTML('beforeend', modalHTML);

    const modalEl = document.querySelector('#analysis-modal');
    const proceedBtn = document.querySelector('#modal-proceed-btn');
    if (!modalEl || !proceedBtn) return;
    const analysisModal = new bootstrap.Modal(modalEl);
    proceedBtn.addEventListener('click', () => {
        analysisModal.hide();
        nav.goStep5();
    });
    analysisModal.show();
}

async function handleReviewSelection(nav) {
    if (!validateConfiguration()) return;

    const reviewBtn = document.getElementById('review-selection-btn');
    const errorDiv = document.getElementById('config-error-display');
    setButtonState(reviewBtn, true, { loadingText: 'Analyzing...' });

    wizardState.finalVariablesCache = {};
    document.querySelectorAll('#variables-container [name]:not(:disabled)').forEach((el) => {
        wizardState.finalVariablesCache[el.name] = el.value;
    });
    wizardState.componentsToCleanCache = Array.from(
        document.querySelectorAll('.clean-install-checkbox:checked')
    ).map((cb) => cb.dataset.compId);
    wizardState.componentsToRestartCache = Array.from(
        document.querySelectorAll('.restart-checkbox:checked')
    ).map((cb) => cb.dataset.compId);

    const componentsPayload = wizardState.selectedComponentsCache.map((compId) => {
        const compData = wizardState.allSoftwareCache.find((c) => c.id === compId);
        const component = { id: compId, name: compData?.name || compId, ports: [], volumes: [] };
        compData?.required_variables?.forEach((v) => {
            const val = wizardState.finalVariablesCache[v.id];
            if (!val) return;
            if (v.id.toUpperCase().endsWith('_PORT')) component.ports.push(`${val}:${val}/tcp`);
            else if (v.id.toUpperCase().endsWith('_VOLUME_PATH')) component.volumes.push(val);
        });
        return component;
    });

    try {
        const analysisData = await fetchAPI('/api/v1/system/analyze', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                devices: Object.values(wizardState.managedDeviceCache),
                components: componentsPayload,
                is_reinstallation: wizardState.componentsToCleanCache.length > 0,
            }),
        });
        if (analysisData.status === 'error') {
            if (errorDiv) {
                errorDiv.textContent =
                    analysisData.internal_conflicts?.join(', ') || 'An internal validation error occurred.';
                errorDiv.style.display = 'block';
            }
        } else {
            wizardState.analysisResultsCache = analysisData;
            displayAnalysisResults(analysisData, nav);
        }
    } catch (error) {
        console.error('Analysis failed:', error);
        if (errorDiv) {
            errorDiv.textContent = error.message || 'An unknown server error occurred.';
            errorDiv.style.display = 'block';
        }
    } finally {
        setButtonState(reviewBtn, false);
    }
}

function buildConfigTabsMarkup(components) {
    let navPillsHTML = '<div class="nav flex-column nav-pills me-3" role="tablist" aria-orientation="vertical">';
    let tabContentHTML = '<div class="tab-content">';
    let isFirst = true;

    wizardState.selectedComponentsCache.forEach((compId) => {
        const compWithVars = components[compId];
        const fullComp =
            wizardState.allSoftwareCache.find((c) => c.id === compId) ||
            wizardState.selectedNixosItemsMap.get(compId) ||
            (compWithVars ? { id: compId, name: compWithVars.name || compId } : null);
        if (!fullComp || (!compWithVars && !fullComp.post_install_restart_option)) return;

        const isCurated = wizardState.allSoftwareCache.some((c) => c.id === compId);
        const escapedId = escapeHTML(compId);
        const tabId = `v-pills-${escapedId.replace(/[^a-zA-Z0-9_-]/g, '-')}`;
        const activeClass = isFirst ? 'active' : '';
        navPillsHTML += `<button class="nav-link text-start ${activeClass}" data-bs-toggle="pill" data-bs-target="#${tabId}" type="button">${escapeHTML(fullComp.name)}</button>`;

        let paneHtml = `<div class="tab-pane fade show ${activeClass}" id="${tabId}" data-comp-id="${escapedId}" role="tabpanel">
            <div class="d-flex flex-wrap justify-content-between align-items-center border-bottom pb-2 mb-3 gap-2">
                <span class="fw-semibold">${escapeHTML(fullComp.name)}</span>
                <button type="button" class="btn btn-outline-warning btn-sm btn-skip-service" data-comp-id="${escapedId}" title="Do not install or reconfigure this service in this deployment">
                    <i class="fa-solid fa-forward-step me-1"></i>Skip Service (Already Installed)
                </button>
            </div>`;
        if (compWithVars?.variables?.length > 0) {
            paneHtml += compWithVars.variables.map(createVariableInput).join('');
        } else {
            paneHtml += '<p class="text-center text-muted pt-4">This component requires no variable configuration.</p>';
        }
        if (isCurated) {
            const cleanChk = wizardState.componentsToCleanCache.includes(compId) ? 'checked' : '';
            paneHtml += `<hr><div class="form-check mt-3"><input class="form-check-input clean-install-checkbox" type="checkbox" id="clean-install-checkbox-${escapedId}" data-comp-id="${escapedId}" ${cleanChk}><label class="form-check-label" for="clean-install-checkbox-${escapedId}"><strong>Perform a clean reinstallation</strong></label><div class="form-text small">This will permanently delete all existing data and settings for this service before deploying.</div></div>`;
        }
        if (fullComp.post_install_restart_option) {
            const restartChk = wizardState.componentsToRestartCache.includes(compId) ? 'checked' : '';
            paneHtml += `<div class="form-check mt-3"><input class="form-check-input restart-checkbox" type="checkbox" id="restart-checkbox-${escapedId}" data-comp-id="${escapedId}" ${restartChk}><label class="form-check-label" for="restart-checkbox-${escapedId}"><strong>Restart container after installation</strong></label><div class="form-text small">Recommended for services that require a restart to initialize properly.</div></div>`;
        }
        tabContentHTML += `${paneHtml}</div>`;
        isFirst = false;
    });

    return { navPillsHTML: `${navPillsHTML}</div>`, tabContentHTML: `${tabContentHTML}</div>` };
}

function appendStep4ActionBar(nav, includeErrorBanner) {
    const area = document.getElementById('step4-action-area');
    if (!area) return;
    if (includeErrorBanner) {
        const errDiv = document.createElement('div');
        errDiv.id = 'config-error-display';
        errDiv.className = 'alert alert-danger';
        errDiv.style.display = 'none';
        errDiv.setAttribute('role', 'alert');
        area.appendChild(errDiv);
    }
    const wrapper = document.createElement('div');
    wrapper.className = 'sticky-action-bar';
    const backBtn = document.createElement('button');
    backBtn.id = 'back-to-step3-btn';
    backBtn.className = 'btn btn-outline-secondary btn-lg';
    backBtn.innerHTML = '<i class="fa-solid fa-arrow-left me-2"></i>Back';
    backBtn.addEventListener('click', () => nav.goStep3());
    const reviewBtn = document.createElement('button');
    reviewBtn.id = 'review-selection-btn';
    reviewBtn.className = 'btn btn-primary btn-lg';
    reviewBtn.innerHTML = '<i class="fa-solid fa-clipboard-check me-2"></i>Review and Confirm';
    reviewBtn.addEventListener('click', () => handleReviewSelection(nav));
    wrapper.append(backBtn, reviewBtn);
    area.appendChild(wrapper);
}

export async function renderStep4_ConfigureServices(nav) {
    if (document.getElementById('v-pills-tabContent')) {
        const curatedChecked = Array.from(
            document.querySelectorAll('#v-pills-tabContent .form-check-input:not(.package-checkbox):checked')
        ).map((inp) => inp.value);
        wizardState.selectedComponentsCache = Array.from(
            new Set([...curatedChecked, ...Array.from(wizardState.selectedNixosCatalogIds)])
        );
    }

    toggleProgressBarVisibility(true, 75);
    const { wizardHeader, wizardBody } = getWizardElements();
    if (wizardHeader) {
        wizardHeader.innerHTML = '<strong>' + escapeHTML(t('step_3_of_4', 'Step 3 of 4: Configure Services')) + '</strong>';
    }
    updateWizardFooter(t('wizard_footer_configure_services', 'Provide the required values for your selected software.'));

    if (wizardState.selectedComponentsCache.length === 0) {
        wizardBody.innerHTML = '<p class="text-center text-muted">No software was selected. Please go back and select at least one component.</p>';
        return;
    }

    wizardBody.innerHTML = '<div class="text-center"><i class="fa-solid fa-spinner fa-spin fa-2x text-muted"></i><p class="mt-2">Loading configuration options...</p></div>';

    try {
        const data = await fetchAPI('/get-required-variables', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ selected_components: wizardState.selectedComponentsCache }),
        });
        const components = data.components;
        const requiringUi = wizardState.selectedComponentsCache.filter((compId) => {
            const fullComp = wizardState.allSoftwareCache.find((c) => c.id === compId);
            return Object.keys(components).includes(compId) || (fullComp && fullComp.post_install_restart_option);
        });

        if (requiringUi.length === 0) {
            wizardBody.innerHTML = '<div class="text-start"><h2 class="h4 text-center">Configure Services</h2><p class="text-center text-muted">The selected software requires no additional configuration.</p><div id="step4-action-area"></div></div>';
            appendStep4ActionBar(nav, false);
            return;
        }

        const { navPillsHTML, tabContentHTML } = buildConfigTabsMarkup(components);
        wizardBody.innerHTML = `
            <div class="text-start">
                <h2 class="h4 text-center">Configure Services</h2>
                <p class="text-muted text-center small mb-4">Provide the required settings for your selected software.</p>
                <div class="row">
                    <div class="col-md-3">${navPillsHTML}</div>
                    <div class="col-md-9"><div id="variables-container">${tabContentHTML}</div></div>
                </div>
                <div class="d-grid gap-2 col-8 mx-auto my-4" id="step4-action-area"></div>
            </div>`;
        appendStep4ActionBar(nav, true);
        addRealTimeValidation();

        document.querySelectorAll('.btn-skip-service').forEach((btn) => {
            btn.addEventListener('click', async () => {
                const skipId = btn.getAttribute('data-comp-id');
                if (!skipId) return;
                document.querySelectorAll('#variables-container [name]:not(:disabled)').forEach((el) => {
                    wizardState.finalVariablesCache[el.name] = el.value;
                });
                wizardState.componentsToCleanCache = Array.from(document.querySelectorAll('.clean-install-checkbox:checked'))
                    .map((cb) => cb.dataset.compId)
                    .filter((id) => id && id !== skipId);
                wizardState.componentsToRestartCache = Array.from(document.querySelectorAll('.restart-checkbox:checked'))
                    .map((cb) => cb.dataset.compId)
                    .filter((id) => id && id !== skipId);
                wizardState.selectedComponentsCache = wizardState.selectedComponentsCache.filter((id) => id !== skipId);
                wizardState.selectedNixosCatalogIds.delete(skipId);
                wizardState.selectedNixosItemsMap.delete(skipId);
                if (wizardState.selectedComponentsCache.length === 0) await nav.goStep3();
                else await renderStep4_ConfigureServices(nav);
            });
        });
    } catch (error) {
        console.error('Error fetching variables:', error);
        wizardBody.innerHTML = `<p class="text-center text-danger">An error occurred while loading configuration options: ${escapeHTML(error.message)}</p>`;
    }
}
