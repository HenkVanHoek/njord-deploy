// src/configurator_app/static/js/wizard/step5_deploy.js
// Step 5: Confirmation summary, file generation, NixOS preview, and SSE deployment stream.

import {
    showErrorSummary,
    showHandoverDossier,
    showServicesSummary,
    triggerDeploymentEvaluation,
} from './handover_summary.js';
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
import { setupLogsTabs } from './step5_log_tabs.js';

const DEPLOY_STEP_MATCHERS = [
    ['Pre flight check', 10, 'Checking disk space...'],
    ['Ensure prerequisites for Docker', 20, 'Installing system dependencies...'],
    ['keyring exists', 30, 'Preparing Docker keyring...'],
    ['Download Docker official GPG', 40, 'Fetching Docker security keys...'],
    ['Add Docker repository', 50, 'Adding Docker package repositories...'],
    ['Docker CE and Compose plugin', 65, 'Installing Docker Engine (this may take a minute)...'],
    ['project directory exists', 70, 'Creating configuration directories...'],
    ['Copy all deployment files', 80, 'Transferring configuration files to target...'],
    ['Perform Clean Install', 85, 'Performing clean install of services...'],
    ['Docker network exists', 90, 'Setting up container network...'],
    ['Pull latest service images', 93, 'Downloading Docker images...'],
    ['Deploy services with Docker', 96, 'Starting services...'],
    ['Restart specifically requested', 98, 'Restarting services...'],
    ['SUCCESS:', 100, 'Deployment completed successfully!'],
    ['finished successfully', 100, 'Deployment completed successfully!'],
];

function updateDeploymentProgressLine(line, logOutput, statusIcon, statusTitle) {
    let className = 'text-light';
    let isError = false;
    if (line.includes('SUCCESS:')) className = 'text-success';
    if (line.includes('ERROR:') || line.includes('FATAL:')) {
        className = 'text-danger';
        isError = true;
    }
    if (line.includes('WARN:')) className = 'text-warning';
    if (line.includes('---')) className = 'text-info fw-bold';

    const span = document.createElement('span');
    span.className = className;
    span.textContent = line + '\n';
    logOutput.appendChild(span);
    logOutput.parentElement.scrollTop = logOutput.parentElement.scrollHeight;

    const progressBar = document.getElementById('deployment-progress-bar');
    const playbookStep = document.getElementById('deployment-playbook-step');
    const matched = DEPLOY_STEP_MATCHERS.find(([needle]) => line.includes(needle));
    if (matched) {
        const [, progress, stepText] = matched;
        if (progressBar) {
            progressBar.style.width = `${progress}%`;
            progressBar.setAttribute('aria-valuenow', String(progress));
            progressBar.textContent = `${progress}%`;
        }
        if (playbookStep) playbookStep.textContent = stepText;
    }
    if (line.includes('FAILED:') || line.includes('FATAL:')) {
        progressBar?.classList.remove('bg-success');
        progressBar?.classList.add('bg-danger');
        if (playbookStep) {
            playbookStep.className = 'text-danger fw-bold mt-2';
            playbookStep.textContent = 'Deployment failed. Check logs below.';
        }
        if (statusIcon) statusIcon.innerHTML = '<i class="fa-solid fa-circle-xmark fa-3x text-danger mb-3"></i>';
        if (statusTitle) statusTitle.textContent = 'Deployment Failed';
    } else if (line.includes('SUCCESS:')) {
        if (statusIcon) statusIcon.innerHTML = '<i class="fa-solid fa-circle-check fa-3x text-success mb-3"></i>';
        if (statusTitle) statusTitle.textContent = 'Deployment Successful';
    }
    return isError;
}

async function finalizeDeploymentSuccess(taskId, outputPath, deployButton, wizardHeader, statusIcon, statusTitle) {
    setButtonState(deployButton, false, {
        text: '<i class="fa-solid fa-circle-check me-2"></i>' + escapeHTML(t('btn_deployment_finished', 'Deployment Finished')),
    });
    if (wizardHeader) {
        wizardHeader.innerHTML = '<strong>' + escapeHTML(t('wizard_header_deployment_finished', 'Deployment Finished')) + '</strong>';
    }
    updateWizardFooter(t('wizard_footer_deployment_success', 'Deployment process completed successfully.'), 'success');
    const targetHosts = Object.values(wizardState.managedDeviceCache)
        .map((d) => `${escapeHTML(d.hostname || 'Unknown Host')} (${escapeHTML(d.ip)})`)
        .join(', ');
    if (statusIcon) statusIcon.innerHTML = '<i class="fa-solid fa-circle-check fa-3x text-success mb-3"></i>';
    if (statusTitle) statusTitle.textContent = `Deployment Successful on ${targetHosts}!`;

    const progressBar = document.getElementById('deployment-progress-bar');
    if (progressBar) {
        progressBar.style.width = '100%';
        progressBar.setAttribute('aria-valuenow', '100');
        progressBar.textContent = '100%';
    }
    const playbookStep = document.getElementById('deployment-playbook-step');
    if (playbookStep) playbookStep.textContent = 'All services are up and running.';

    await setupLogsTabs(outputPath);

    const finalActions = document.getElementById('final-actions-container');
    if (finalActions) {
        finalActions.innerHTML = `
            <div class="sticky-action-bar d-flex gap-2 justify-content-center flex-wrap">
                 <button id="show-summary-btn" class="btn btn-info btn-lg"><i class="fa-solid fa-list-check me-2"></i>Access Your Services</button>
                 <button id="show-dossier-btn" class="btn btn-outline-success btn-lg"><i class="fa-solid fa-file-shield me-2"></i>Handover Dossier</button>
                 <button id="ai-eval-btn" class="btn btn-primary btn-lg"><i class="fa-solid fa-robot me-2"></i>AI Health Report</button>
            </div>`;
        document.getElementById('show-summary-btn').addEventListener('click', () => showServicesSummary(taskId));
        document.getElementById('show-dossier-btn').addEventListener('click', () => showHandoverDossier(taskId));
        document.getElementById('ai-eval-btn').addEventListener('click', () => triggerDeploymentEvaluation(taskId));
    }
    setTimeout(() => triggerDeploymentEvaluation(taskId), 800);
}

function finalizeDeploymentErrors(taskId, deployButton, wizardHeader, statusIcon, statusTitle) {
    const reportButton = deployButton.cloneNode(false);
    reportButton.id = 'show-error-report-btn';
    deployButton.replaceWith(reportButton);
    setButtonState(reportButton, false, {
        text: '<i class="fa-solid fa-triangle-exclamation me-2"></i>' + escapeHTML(t('btn_show_error_report', 'Show Error Report')),
    });
    if (wizardHeader) {
        wizardHeader.innerHTML = '<strong>' + escapeHTML(t('wizard_header_deployment_errors', 'Deployment Finished with Errors')) + '</strong>';
    }
    updateWizardFooter(t('wizard_footer_deployment_errors', 'Deployment completed, but some steps failed.'), 'warning');
    reportButton.addEventListener('click', () => showErrorSummary(taskId));
    if (statusIcon) statusIcon.innerHTML = '<i class="fa-solid fa-circle-xmark fa-3x text-danger mb-3"></i>';
    if (statusTitle) statusTitle.textContent = t('status_deployment_failed', 'Deployment Failed');
    document.getElementById('deployment-progress-bar')?.classList.replace('bg-success', 'bg-danger');
    const stepEl = document.getElementById('deployment-playbook-step');
    if (stepEl) {
        stepEl.className = 'text-danger fw-bold mt-2';
        stepEl.textContent = t('status_deployment_failed_errors', 'Deployment failed with errors.');
    }
}

async function handleDeployment(outputPath) {
    const deployButton = document.getElementById('deploy-button');
    const logContainer = document.getElementById('log-viewer-container');
    const logOutput = document.getElementById('log-output');
    const { wizardHeader } = getWizardElements();
    const statusIcon = document.getElementById('deployment-status-icon');
    const statusTitle = document.getElementById('deployment-status-title');
    const subtitleContainer = document.getElementById('deployment-status-subtitle-container');

    setButtonState(deployButton, true, { loadingText: t('status_deploying', 'Deploying...') });
    logContainer.style.display = 'block';
    logOutput.innerHTML = '';
    if (wizardHeader) wizardHeader.innerHTML = '<strong>' + escapeHTML(t('wizard_header_deploying', 'Deploying Services')) + '</strong>';
    updateWizardFooter(t('wizard_footer_deploying', 'Deploying services...'), 'primary');
    if (statusIcon) statusIcon.innerHTML = '<i class="fa-solid fa-spinner fa-spin fa-3x text-primary mb-3"></i>';
    if (statusTitle) statusTitle.textContent = t('wizard_header_deploying', 'Deploying Services...');
    if (subtitleContainer) {
        subtitleContainer.innerHTML = `
            <div class="mx-auto mb-3" style="max-width: 500px;">
                <div class="progress" style="height: 20px;"><div id="deployment-progress-bar" class="progress-bar progress-bar-striped progress-bar-animated bg-success" role="progressbar" style="width: 0;" aria-valuenow="0" aria-valuemin="0" aria-valuemax="100">0%</div></div>
                <div id="deployment-playbook-step" class="text-muted small mt-2">${escapeHTML(t('wizard_step_initializing', 'Initializing deployment...'))}</div>
            </div>`;
    }
    toggleProgressBarVisibility(false, 0);

    try {
        const selectedComponentsData = wizardState.selectedComponentsCache
            .map((id) => wizardState.allSoftwareCache.find((c) => c.id === id) || wizardState.selectedNixosItemsMap.get(id) || { id, name: id })
            .filter(Boolean);
        const nixosTestOnly = Boolean(document.getElementById('nixos-test-only-checkbox')?.checked);
        const deployDevices = Object.values(wizardState.managedDeviceCache).map((dev) =>
            dev && dev.target_type === 'nixos' ? { ...dev, test_only: nixosTestOnly } : dev
        );
        const deployVars = nixosTestOnly
            ? { ...wizardState.finalVariablesCache, NIXOS_TEST_ONLY: 'true' }
            : wizardState.finalVariablesCache;

        const data = await fetchAPI('/deploy-configuration', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                output_path: outputPath,
                devices: deployDevices,
                components_to_clean: wizardState.componentsToCleanCache,
                components_to_restart: wizardState.componentsToRestartCache,
                analysis_results: wizardState.analysisResultsCache,
                selected_components_data: selectedComponentsData,
                global_vars: deployVars,
            }),
        });

        const taskId = data.task_id;
        const eventSource = new EventSource(`/stream-deployment/${taskId}`);
        let hasErrors = false;

        const watchdogTimer = setTimeout(() => {
            eventSource.close();
            logOutput.innerHTML += '\n<span class="text-danger fw-bold">[ERROR] Connection to server timed out.</span>\n';
            if (wizardHeader) wizardHeader.innerHTML = '<strong>Deployment Failed</strong>';
            updateWizardFooter('Connection timed out. Please check the backend console.', 'danger');
            setButtonState(deployButton, false, { text: '<i class="fa-solid fa-triangle-exclamation me-2"></i>Deployment Failed - Retry?' });
            if (statusIcon) statusIcon.innerHTML = '<i class="fa-solid fa-circle-xmark fa-3x text-danger mb-3"></i>';
            if (statusTitle) statusTitle.textContent = 'Deployment Failed';
            document.getElementById('deployment-progress-bar')?.classList.replace('bg-success', 'bg-danger');
            const stepEl = document.getElementById('deployment-playbook-step');
            if (stepEl) {
                stepEl.className = 'text-danger fw-bold mt-2';
                stepEl.textContent = 'Connection timed out.';
            }
        }, 30000);

        eventSource.onmessage = (event) => {
            clearTimeout(watchdogTimer);
            if (updateDeploymentProgressLine(event.data, logOutput, statusIcon, statusTitle)) hasErrors = true;
        };

        eventSource.onerror = async () => {
            clearTimeout(watchdogTimer);
            eventSource.close();
            if (hasErrors) {
                finalizeDeploymentErrors(taskId, deployButton, wizardHeader, statusIcon, statusTitle);
            } else {
                await finalizeDeploymentSuccess(taskId, outputPath, deployButton, wizardHeader, statusIcon, statusTitle);
            }
        };
    } catch (error) {
        console.error('Failed to start deployment:', error);
        logOutput.innerHTML += `<span class="text-danger fw-bold">ERROR: Failed to initiate deployment. ${escapeHTML(error.message)}\n</span>`;
        if (wizardHeader) wizardHeader.innerHTML = '<strong>Deployment Failed</strong>';
        setButtonState(deployButton, false, { text: '<i class="fa-solid fa-triangle-exclamation me-2"></i>Deployment Failed - Retry?' });
        updateWizardFooter('Could not start deployment process.', 'danger');
    }
}

function bindNixosPreviewButton() {
    const previewBtn = document.getElementById('preview-nixos-btn');
    if (!previewBtn) return;
    previewBtn.addEventListener('click', async () => {
        const container = document.getElementById('nixos-preview-container');
        const outputPre = document.getElementById('nixos-preview-output');
        const secretsDiv = document.getElementById('nixos-preview-secrets');
        setButtonState(previewBtn, true, { loadingText: 'Rendering...' });
        try {
            const previewData = await fetchAPI('/api/nixos/preview', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    selected_components: wizardState.selectedComponentsCache,
                    global_vars: wizardState.finalVariablesCache,
                }),
            });
            if (container) container.classList.remove('d-none');
            if (outputPre) outputPre.textContent = previewData.nix_content || '';
            if (secretsDiv) {
                const secPaths = Array.isArray(previewData.secret_paths) ? previewData.secret_paths : [];
                const warnings = Array.isArray(previewData.warnings) ? previewData.warnings : [];
                const secSummary = secPaths.length > 0
                    ? `SFTP Secrets (0600 root:root): ${secPaths.join(', ')}`
                    : 'No SFTP secret files required for current selection.';
                secretsDiv.textContent = warnings.length > 0 ? `WARNINGS: ${warnings.join(' | ')} — ${secSummary}` : secSummary;
            }
        } catch (err) {
            if (container) container.classList.remove('d-none');
            if (outputPre) outputPre.textContent = `Preview failed: ${err.message || 'Unknown error'}`;
        } finally {
            setButtonState(previewBtn, false, { text: '<i class="fa-solid fa-snowflake me-1"></i>Preview <code>njordnix-apps.nix</code>' });
        }
    });
}

function renderInstallFailure(error, wizardHeader, wizardBody, nav) {
    if (wizardHeader) wizardHeader.innerHTML = '<strong>Generation Failed</strong>';
    updateWizardFooter('The process could not be completed.', 'danger');
    let reportText = error.message || 'An unknown error occurred.';
    if (error.details && Array.isArray(error.details) && error.details.length > 0) {
        reportText = error.details[0].details || error.details[0].summary || error.message;
    }
    const repoUrl = 'https://github.com/HenkVanHoek/njord-deploy';
    const issueBody = encodeURIComponent(
        `**Error Details:**\n\n\`\`\`\n${reportText}\n\`\`\`\n\n**Context:**\n- Selected Components: ${wizardState.selectedComponentsCache.join(', ')}`
    );
    const issueUrl = `${repoUrl}/issues/new?title=${encodeURIComponent('Configurator UI Error Report')}&body=${issueBody}`;
    wizardBody.innerHTML = `
        <div class="text-center">
            <i class="fa-solid fa-circle-xmark fa-3x text-danger mb-3"></i>
            <h2 class="h4">File Generation Failed</h2>
            <p class="text-muted">An error occurred during the file generation process.</p>
            <div class="accordion my-3" id="errorAccordion"><div class="accordion-item">
                <h2 class="accordion-header"><button class="accordion-button collapsed" type="button" data-bs-toggle="collapse" data-bs-target="#collapseOne"><strong>Click to view detailed error report</strong></button></h2>
                <div id="collapseOne" class="accordion-collapse collapse" data-bs-parent="#errorAccordion"><div class="accordion-body text-start">
                    <p class="small text-muted">Please copy the full text below when reporting an issue.</p>
                    <textarea class="form-control" rows="8" readonly>**Error Details:**\n\n${escapeHTML(reportText)}</textarea>
                </div></div>
            </div></div>
            <p class="text-muted small mt-4">This may be a known issue. Please check the Q&A section.</p>
            <div class="d-grid gap-2 col-8 mx-auto mt-2">
                <a href="${repoUrl}/discussions" target="_blank" class="btn btn-info"><i class="fa-solid fa-comments me-2"></i>Check Q&A / Discussions</a>
                <a href="${issueUrl}" target="_blank" class="btn btn-outline-secondary"><i class="fa-brands fa-github me-2"></i>Report Issue on GitHub</a>
                <button id="start-over-fail-btn" class="btn btn-primary mt-2">Start Over</button>
            </div>
        </div>`;
    document.getElementById('start-over-fail-btn').addEventListener('click', () => nav.goStep1());
}

async function handleInstallation(nav) {
    const installBtn = document.getElementById('final-generate-btn');
    const { wizardHeader, wizardBody } = getWizardElements();
    setButtonState(installBtn, true, { loadingText: 'Generating files...' });

    try {
        const result = await fetchAPI('/start-installation', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                selected_components: wizardState.selectedComponentsCache,
                devices: Object.values(wizardState.managedDeviceCache),
                env_vars: wizardState.finalVariablesCache,
                components_to_clean: wizardState.componentsToCleanCache,
            }),
        });

        toggleProgressBarVisibility(false, 0);
        if (wizardHeader) wizardHeader.innerHTML = '<strong>' + escapeHTML(t('wizard_header_setup_complete', 'Setup Complete')) + '</strong>';
        updateWizardFooter(t('wizard_footer_ready_deploy', 'Ready for deployment.'));
        const hasNixos = Object.values(wizardState.managedDeviceCache).some((d) => d && d.target_type === 'nixos');
        const nixosControlsHtml = hasNixos
            ? `<div class="card border-info bg-light text-start mx-auto mb-3" style="max-width: 720px;"><div class="card-body py-2 px-3">
                    <div class="d-flex flex-wrap align-items-center justify-content-between gap-2">
                        <div class="form-check mb-0"><input class="form-check-input" type="checkbox" id="nixos-test-only-checkbox"><label class="form-check-label small fw-bold" for="nixos-test-only-checkbox">NixOS Dry-Run (<code>nixos-rebuild test</code> only, skip <code>switch</code>)</label></div>
                        <button type="button" id="preview-nixos-btn" class="btn btn-outline-info btn-sm"><i class="fa-solid fa-snowflake me-1"></i>Preview <code>njordnix-apps.nix</code></button>
                    </div>
                    <div id="nixos-preview-container" class="mt-2 d-none"><div id="nixos-preview-secrets" class="small text-muted mb-1"></div><pre id="nixos-preview-output" class="bg-dark text-light p-2 rounded small mb-0" style="max-height: 260px; overflow-y: auto;"></pre></div>
               </div></div>`
            : '';

        wizardBody.innerHTML = `
            <div class="text-center">
                <div id="deployment-status-icon"><i class="fa-solid fa-circle-check fa-3x text-success mb-3"></i></div>
                <h2 id="deployment-status-title" class="h4">${escapeHTML(t('wizard_files_generated_title', 'Files Generated Successfully!'))}</h2>
                <div id="deployment-status-subtitle-container"><p class="text-muted">${escapeHTML(t('wizard_files_generated_desc', 'Your configuration files are ready.'))}</p></div>
                <span id="output-path-display" class="d-none">${escapeHTML(result.output_path)}</span>
                ${nixosControlsHtml}
                <div id="final-actions-container"><div class="sticky-action-bar" id="deployment-actions">
                    <button id="deploy-button" class="btn btn-primary"><i class="fa-solid fa-rocket me-2"></i>${escapeHTML(t('btn_deploy_targets', 'Deploy to Target(s)'))}</button>
                    <button id="start-over-btn" class="btn btn-secondary">${escapeHTML(t('btn_start_over', 'Start Over'))}</button>
                </div></div>
                <div id="log-viewer-container" class="mt-4 text-start" style="display: none;">
                    <h3 class="h5 text-center">Deployment Progress</h3>
                    <div class="card"><div class="card-body bg-dark text-white rounded" style="font-family: monospace; font-size: 0.9em; max-height: 400px; overflow-y: auto;"><pre id="log-output" class="mb-0" style="white-space: pre-wrap;"></pre></div></div>
                </div>
            </div>`;
        document.getElementById('deploy-button').addEventListener('click', () => {
            handleDeployment(document.getElementById('output-path-display').textContent);
        });
        bindNixosPreviewButton();
        document.getElementById('start-over-btn').addEventListener('click', () => nav.goStep1());
    } catch (error) {
        console.error('Installation failed:', error);
        renderInstallFailure(error, wizardHeader, wizardBody, nav);
    }
}

export function renderStep5_Confirmation(nav) {
    toggleProgressBarVisibility(true, 100);
    const { wizardHeader, wizardBody } = getWizardElements();
    if (wizardHeader) wizardHeader.innerHTML = '<strong>' + escapeHTML(t('step_4_of_4', 'Step 4 of 4: Confirmation')) + '</strong>';
    updateWizardFooter(t('wizard_footer_confirmation', 'Please review your selections before generating files and deploying.'));

    const devicesHTML = Object.values(wizardState.managedDeviceCache)
        .map((d) => `<li><strong>${escapeHTML(d.hostname || 'Unknown Host')}</strong> (${escapeHTML(d.ip || '0.0.0.0')})</li>`)
        .join('');
    const softwareHTML = wizardState.selectedComponentsCache
        .map((compId) => {
            const comp = wizardState.allSoftwareCache.find((c) => c.id === compId) || wizardState.selectedNixosItemsMap.get(compId);
            return `<li><strong>${escapeHTML(comp?.name || compId || 'Unknown')}</strong>: ${escapeHTML(comp?.description || 'No description.')}</li>`;
        })
        .join('');

    wizardBody.innerHTML = `
        <div class="text-start">
            <h2 class="h4 text-center">Confirmation Summary</h2>
            <div class="card my-4"><div class="card-header">Target Devices</div><div class="card-body"><ul class="list-unstyled mb-0">${devicesHTML}</ul></div></div>
            <div class="card mb-4"><div class="card-header">Selected Software</div><div class="card-body"><ul class="mb-0">${softwareHTML}</ul></div></div>
            <div class="d-grid gap-2 col-8 mx-auto my-4" id="step5-action-area"></div>
        </div>`;

    const actionWrapper = document.createElement('div');
    actionWrapper.className = 'sticky-action-bar';
    const backBtn = document.createElement('button');
    backBtn.id = 'back-to-step4-btn';
    backBtn.className = 'btn btn-outline-secondary btn-lg';
    backBtn.innerHTML = '<i class="fa-solid fa-arrow-left me-2"></i>Back';
    backBtn.addEventListener('click', () => nav.goStep4());
    const finalBtn = document.createElement('button');
    finalBtn.id = 'final-generate-btn';
    finalBtn.className = 'btn btn-success btn-lg';
    finalBtn.innerHTML = '<i class="fa-solid fa-file-invoice me-2"></i>Generate Configuration Files';
    finalBtn.addEventListener('click', () => handleInstallation(nav));
    actionWrapper.append(backBtn, finalBtn);
    document.getElementById('step5-action-area')?.appendChild(actionWrapper);
}
