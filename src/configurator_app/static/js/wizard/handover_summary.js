// src/configurator_app/static/js/wizard/handover_summary.js
/* global bootstrap */
// Post-deployment error report, service URLs summary, printable Handover Dossier, and AI Health Evaluator.

import {
    escapeHTML,
    fetchAPI,
    setButtonState,
    updateWizardFooter,
    wizardState,
} from './state.js';

function getPrimaryTargetIp() {
    const managedIps = Object.keys(wizardState.managedDeviceCache);
    if (wizardState.finalVariablesCache['PISelfhosting_HOST_IP']) {
        return wizardState.finalVariablesCache['PISelfhosting_HOST_IP'];
    }
    return managedIps.length > 0 ? managedIps[0] : window.location.hostname;
}

function resolveComponentPort(comp) {
    if (!comp || !comp.ui_port_variable) return null;
    let port = wizardState.finalVariablesCache[comp.ui_port_variable];
    if (!port && comp.required_variables) {
        const varDef = comp.required_variables.find((v) => v.id === comp.ui_port_variable);
        if (varDef) port = varDef.default;
    }
    if (!port && /^\d+$/.test(String(comp.ui_port_variable).trim())) {
        port = String(comp.ui_port_variable).trim();
    }
    return port || null;
}

function buildComponentUrl(comp, piIp) {
    const port = resolveComponentPort(comp);
    if (!port) return null;
    const protocol = comp.protocol || 'http';
    const uiPath = comp.ui_path || (comp.id === 'pi-hole' ? '/admin' : '');
    const cleanPath = uiPath ? `/${uiPath.replace(/^\/+/, '')}` : '';
    return `${protocol}://${piIp}:${port}${cleanPath}`;
}

export async function showErrorSummary(taskId) {
    const errorBtn =
        document.getElementById('show-error-report-btn') ||
        document.getElementById('deploy-button');
    setButtonState(errorBtn, true, { loadingText: 'Fetching Report...' });
    try {
        const taskData = await fetchAPI(`/task-status/${taskId}`);
        const errorsHTML =
            taskData.errors && taskData.errors.length > 0
                ? taskData.errors
                    .map(
                        (err) => `
                        <div class="list-group-item">
                            <div class="d-flex w-100 justify-content-between">
                                <h6 class="mb-1">${escapeHTML(err.summary || '')}</h6>
                                <small class="text-muted">${escapeHTML(err.timestamp || '')}</small>
                            </div>
                            <p class="mb-1 small"><strong>Type:</strong> ${escapeHTML(err.type || '')}</p>
                            <p class="mb-1 small"><strong>Details:</strong> ${escapeHTML(err.details || '')}</p>
                            <small class="text-muted">Component: ${escapeHTML(err.component_id || '')}</small>
                        </div>`
                    )
                    .join('')
                : '<p class="text-center">No detailed error information was found for this task.</p>';

        document.getElementById('error-report-modal')?.remove();
        document.body.insertAdjacentHTML(
            'beforeend',
            `
            <div class="modal fade" id="error-report-modal" tabindex="-1" aria-labelledby="errorReportModalLabel" aria-hidden="true">
              <div class="modal-dialog modal-lg modal-dialog-centered modal-dialog-scrollable">
                <div class="modal-content">
                  <div class="modal-header">
                    <h5 class="modal-title" id="errorReportModalLabel">Deployment Error Report</h5>
                    <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
                  </div>
                  <div class="modal-body">
                    <p>The following errors occurred during the deployment process:</p>
                    <div class="list-group">${errorsHTML}</div>
                  </div>
                  <div class="modal-footer">
                    <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Close</button>
                  </div>
                </div>
              </div>
            </div>`
        );
        const errorModalEl = document.getElementById('error-report-modal');
        if (errorModalEl) new bootstrap.Modal(errorModalEl).show();
    } catch (error) {
        console.error('Failed to fetch error summary:', error);
        updateWizardFooter('Could not retrieve the error report.', 'danger');
    } finally {
        setButtonState(errorBtn, false, {
            text: '<i class="fa-solid fa-triangle-exclamation me-2"></i>Show Error Report',
        });
    }
}

export async function showServicesSummary(taskId) {
    const summaryBtn = document.getElementById('show-summary-btn');
    if (!summaryBtn) return;

    setButtonState(summaryBtn, true, { loadingText: 'Loading...' });
    try {
        const finalData = await fetchAPI(`/task-status/${taskId}`);
        const allLinks = [...(finalData.service_links || [])];
        const piIp = getPrimaryTargetIp();
        const nixSvcDefaults = { onlyoffice: { protocol: 'http', port: 80, path: '' } };

        wizardState.selectedComponentsCache.forEach((compId) => {
            if (compId.startsWith('nixsvc:')) {
                const svcId = compId.slice(7);
                const nixMeta = nixSvcDefaults[svcId];
                if (nixMeta) {
                    allLinks.push({
                        name: svcId,
                        url: `${nixMeta.protocol}://${piIp}:${nixMeta.port}${nixMeta.path}`,
                    });
                }
                return;
            }
            const comp = wizardState.allSoftwareCache.find((c) => c.id === compId);
            const url = buildComponentUrl(comp, piIp);
            if (comp && url) allLinks.push({ name: comp.name, url });
        });

        if (allLinks.length > 0) {
            const uniqueLinks = Array.from(new Set(allLinks.map((a) => a.url))).map((url) =>
                allLinks.find((a) => a.url === url)
            );
            const linksHTML = uniqueLinks
                .map(
                    (link) =>
                        `<li class="mb-2"><a href="${escapeHTML(link.url)}" target="_blank" class="fw-bold text-decoration-none">${escapeHTML(link.name)}</a><br><code class="text-muted">${escapeHTML(link.url)}</code></li>`
                )
                .join('');
            document.getElementById('service-links-summary')?.remove();
            document.getElementById('log-viewer-container').insertAdjacentHTML(
                'beforebegin',
                `
                <div id="service-links-summary" class="card mt-4 text-start shadow-sm border-success">
                    <div class="card-header bg-success text-white fw-bold"><i class="fa-solid fa-rocket me-2"></i>Access Your Services</div>
                    <div class="card-body"><ul class="list-unstyled mb-0">${linksHTML}</ul></div>
                </div>`
            );
            setButtonState(summaryBtn, false, {
                text: '<i class="fa-solid fa-check me-2"></i>Links Generated',
            });
        } else {
            setButtonState(summaryBtn, false, { text: 'No Web Interfaces Found' });
        }
    } catch (error) {
        console.error('Failed to show summary:', error);
        setButtonState(summaryBtn, false, { text: 'Error Loading Summary' });
    }
}

function buildDossierServiceCardHtml(svc) {
    const fri = svc.first_run_info || {};
    const authBadges = {
        log_token: '<span class="badge bg-warning text-dark"><i class="fa-solid fa-key me-1"></i>Setup Sleutel in Log</span>',
        wizard: '<span class="badge bg-info text-dark"><i class="fa-solid fa-wand-magic-sparkles me-1"></i>Eerste-Run Wizard</span>',
        preconfigured: '<span class="badge bg-success"><i class="fa-solid fa-lock me-1"></i>Voorgeconfigureerd Wachtwoord</span>',
    };
    const authBadge = authBadges[fri.auth_type] || '<span class="badge bg-secondary">Geen verificatie</span>';
    const tokenSection = svc.token
        ? `<div class="mt-2 p-2 bg-body-secondary rounded border"><div class="small fw-bold text-success"><i class="fa-solid fa-key me-1"></i>${escapeHTML(fri.token_label || 'Setup Key / Token')}:</div><code class="d-block p-1 bg-dark text-success rounded text-break fw-bold">${escapeHTML(svc.token)}</code></div>`
        : '';
    const urlSection = svc.url
        ? `<div><a href="${escapeHTML(svc.url)}" target="_blank" class="fw-bold text-decoration-none">${escapeHTML(svc.url)}</a></div>`
        : '<div class="text-muted small">Achtergrondservice / Geen directe web UI</div>';
    const userSection = fri.default_username
        ? `<div class="small mt-1"><strong>Standaard Gebruikersnaam:</strong> <code>${escapeHTML(fri.default_username)}</code></div>`
        : '';
    const docSection = fri.doc_url
        ? `<div class="small mt-1"><a href="${escapeHTML(fri.doc_url)}" target="_blank" class="text-decoration-none"><i class="fa-solid fa-arrow-up-right-from-square me-1"></i>Documentatie</a></div>`
        : '';

    return `
        <div class="card mb-3 border shadow-sm">
            <div class="card-header bg-body-tertiary d-flex justify-content-between align-items-center py-2">
                <div>
                    <strong class="text-primary fs-6">${escapeHTML(svc.name)}</strong>
                    ${svc.last_tested_version ? `<span class="badge bg-secondary ms-2" title="Geverifieerde upstream versie"><i class="fa-solid fa-tag me-1"></i>v${escapeHTML(svc.last_tested_version)}</span>` : ''}
                </div>
                <div>${authBadge}</div>
            </div>
            <div class="card-body py-2">
                ${urlSection}
                ${userSection}
                <div class="small text-muted mt-1"><strong>Instructie:</strong> ${escapeHTML(fri.onboarding_guide || 'Follow the on-screen configuration prompts.')}</div>
                ${tokenSection}
                ${docSection}
            </div>
        </div>`;
}

export async function showHandoverDossier(_taskId, extractedTokens = {}) {
    const modalEl = document.getElementById('handoverDossierModal');
    if (!modalEl) return;
    const modal = bootstrap.Modal.getOrCreateInstance(modalEl);

    const dateEl = document.getElementById('dossier-date');
    if (dateEl) {
        dateEl.textContent = new Date().toLocaleDateString(undefined, {
            year: 'numeric',
            month: 'long',
            day: 'numeric',
            hour: '2-digit',
            minute: '2-digit',
        });
    }
    const piIp = getPrimaryTargetIp();
    const targetNodeEl = document.getElementById('dossier-target-node');
    if (targetNodeEl) targetNodeEl.textContent = piIp || 'Localhost / Target Node';

    const servicesListEl = document.getElementById('dossier-services-list');
    if (servicesListEl) {
        const services = wizardState.selectedComponentsCache
            .map((compId) => wizardState.allSoftwareCache.find((c) => c.id === compId))
            .filter(Boolean)
            .map((comp) => ({
                id: comp.id,
                name: comp.name,
                description: comp.description || '',
                url: buildComponentUrl(comp, piIp),
                first_run_info: comp.first_run_info || null,
                token: extractedTokens[comp.name] || extractedTokens[comp.id] || null,
                last_tested_version: comp.last_tested_version || null,
            }));

        servicesListEl.innerHTML =
            services.length === 0
                ? '<div class="alert alert-secondary small">No specific services identified for this deployment.</div>'
                : services.map(buildDossierServiceCardHtml).join('');
    }
    modal.show();
}

function bindReplaceableClick(el, handler) {
    if (!el) return null;
    const fresh = el.cloneNode(true);
    el.replaceWith(fresh);
    fresh.addEventListener('click', handler);
    return fresh;
}

function applyEvalTokenCard(res, taskId, componentName, modal) {
    const evalTokenCard = document.getElementById('evalTokenCard');
    const evalTokenContainer = document.getElementById('evalTokenContainer');
    const evalTokenLabel = document.getElementById('evalTokenLabel');
    const evalTokenValue = document.getElementById('evalTokenValue');
    const evalGuidance = document.getElementById('evalFirstRunGuidanceText');

    bindReplaceableClick(document.getElementById('btn-open-dossier-from-eval'), () => {
        modal.hide();
        showHandoverDossier(taskId, res.extracted_token ? { [componentName]: res.extracted_token } : {});
    });

    if (!res.first_run_guidance && !res.extracted_token) {
        if (evalTokenCard) evalTokenCard.classList.add('d-none');
        return;
    }
    if (evalTokenCard) evalTokenCard.classList.remove('d-none');
    if (evalGuidance) {
        evalGuidance.textContent =
            res.first_run_guidance || 'First-run configuration needed for this service.';
    }
    if (res.extracted_token && evalTokenContainer && evalTokenValue) {
        evalTokenContainer.classList.remove('d-none');
        evalTokenValue.textContent = res.extracted_token;
        if (evalTokenLabel && res.token_label) evalTokenLabel.textContent = `${res.token_label}:`;
        const copyBtn = bindReplaceableClick(document.getElementById('btn-copy-eval-token'), async () => {
            try {
                await navigator.clipboard.writeText(res.extracted_token);
                if (copyBtn) {
                    copyBtn.innerHTML = '<i class="fa-solid fa-check me-1"></i>Copied!';
                    setTimeout(() => {
                        copyBtn.innerHTML = '<i class="fa-solid fa-copy me-1"></i>Copy Key';
                    }, 2000);
                }
            } catch (e) {
                console.warn('Clipboard write failed:', e);
            }
        });
    } else if (evalTokenContainer) {
        evalTokenContainer.classList.add('d-none');
    }
}

function applyEvalStatusOutcome(res, componentName, els) {
    if (res.status === 'GREEN') {
        if (els.banner) els.banner.className = 'alert alert-success d-flex align-items-center mb-3';
        if (els.icon) els.icon.innerHTML = '<i class="fa-solid fa-circle-check text-success"></i>';
        if (els.title) els.title.textContent = 'Deployment Healthy (Everything OK)';
    } else if (res.status === 'YELLOW') {
        if (els.banner) els.banner.className = 'alert alert-warning d-flex align-items-center mb-3';
        if (els.icon) els.icon.innerHTML = '<i class="fa-solid fa-triangle-exclamation text-warning"></i>';
        if (els.title) els.title.textContent = 'Configuration Tuning Recommended';
        if (els.actionCard) els.actionCard.classList.remove('d-none');
        const actionText = document.getElementById('evalActionText');
        if (actionText) actionText.textContent = res.user_action || 'Review configuration parameters.';
        if (res.doc_anchor) {
            document.getElementById('evalDocLinkContainer')?.classList.remove('d-none');
            const docLink = document.getElementById('evalDocLink');
            if (docLink) docLink.href = `https://github.com/HenkVanHoek/njord-deploy/blob/main/docs/${res.doc_anchor}`;
        }
    } else {
        if (els.banner) els.banner.className = 'alert alert-danger d-flex align-items-center mb-3';
        if (els.icon) els.icon.innerHTML = '<i class="fa-solid fa-circle-xmark text-danger"></i>';
        if (els.title) els.title.textContent = 'Showstopper / Bug Identified';
        if (els.bugCard) els.bugCard.classList.remove('d-none');
        const searchLink = document.getElementById('evalSearchGithubLink');
        if (searchLink) {
            searchLink.href = `https://github.com/HenkVanHoek/njord-deploy/issues?q=${encodeURIComponent(res.github_keywords || componentName)}`;
        }
        const reportLink = document.getElementById('evalReportGithubLink');
        if (reportLink) {
            const issueTitle = `[Bug] Deployment failure in ${componentName}`;
            const issueBody = `### Component\n${componentName}\n\n### Summary\n${res.summary}\n\n### Log Excerpt\n${res.user_action}`;
            reportLink.href = `https://github.com/HenkVanHoek/njord-deploy/issues/new?title=${encodeURIComponent(issueTitle)}&body=${encodeURIComponent(issueBody)}`;
        }
    }
}

export async function triggerDeploymentEvaluation(
    taskId,
    componentName = 'NjordDeploy Service Stack'
) {
    const modalEl = document.getElementById('deploymentEvalModal');
    if (!modalEl) return;
    const modal = bootstrap.Modal.getOrCreateInstance(modalEl);

    const els = {
        banner: document.getElementById('evalStatusBanner'),
        icon: document.getElementById('evalStatusIcon'),
        title: document.getElementById('evalStatusTitle'),
        summary: document.getElementById('evalSummaryText'),
        actionCard: document.getElementById('evalActionCard'),
        bugCard: document.getElementById('evalBugCard'),
    };
    if (els.banner) els.banner.className = 'alert alert-info d-flex align-items-center mb-3';
    if (els.icon) els.icon.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i>';
    if (els.title) els.title.textContent = 'Analyzing Deployment Log & Health Status...';
    if (els.summary) els.summary.textContent = 'Evaluating log output with AI provider...';
    if (els.actionCard) els.actionCard.classList.add('d-none');
    if (els.bugCard) els.bugCard.classList.add('d-none');
    modal.show();

    try {
        const response = await fetch(`/api/deployment/${taskId}/evaluate`, {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ component_name: componentName, use_ai: true }),
        });
        const res = await response.json();
        if (els.summary) els.summary.textContent = res.summary || 'No summary provided.';
        applyEvalTokenCard(res, taskId, componentName, modal);
        applyEvalStatusOutcome(res, componentName, els);
    } catch (err) {
        if (els.banner) els.banner.className = 'alert alert-danger d-flex align-items-center mb-3';
        if (els.icon) els.icon.innerHTML = '<i class="fa-solid fa-exclamation-circle text-danger"></i>';
        if (els.title) els.title.textContent = 'Evaluation Failed';
        if (els.summary) els.summary.textContent = 'Failed to analyze deployment logs: ' + err.message;
    }
}
