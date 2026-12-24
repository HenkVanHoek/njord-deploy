// src/editor_app/static/js/editor/ecosystem_stats.js
/* global bootstrap */
// Ecosystem Statistics modal: verification progress metrics, metadata quality counters, and drilldown list.

import { fetchJson } from './state.js';

function computeEcosystemCounts(components) {
    const counts = {
        tested: 0,
        inProgress: 0,
        untested: 0,
        missingDesc: 0,
        missingUiPort: 0,
        missingTraefikPort: 0,
    };
    components.forEach((comp) => {
        const status = (comp.test_status || 'untested').toLowerCase();
        if (status === 'tested') counts.tested += 1;
        else if (status === 'in_progress' || status === 'beta' || status === 'testing') counts.inProgress += 1;
        else counts.untested += 1;
        if (!comp.description || !comp.description.trim()) counts.missingDesc += 1;
        if (comp.has_ui && !comp.ui_port_variable) counts.missingUiPort += 1;
        if (comp.has_traefik_support && !comp.traefik_internal_port) counts.missingTraefikPort += 1;
    });
    return counts;
}

function buildStatsModalMarkup(totalComponents, totalGroups, totalPackages, counts) {
    const testedPercent = totalComponents > 0 ? Math.round((counts.tested / totalComponents) * 100) : 0;
    return `
        <div class="row text-center mb-3">
            <div class="col-md-3 col-6 mb-3"><div class="p-3 border rounded bg-glass shadow-sm stat-filter-card" data-filter="all" style="cursor: pointer;" title="Click to view all components"><div class="fs-3 fw-bold text-primary">${totalComponents}</div><div class="text-muted small">Total Components</div></div></div>
            <div class="col-md-3 col-6 mb-3"><div class="p-3 border rounded bg-glass shadow-sm stat-filter-card" data-filter="tested" style="cursor: pointer;" title="Click to view curated &amp; verified components"><div class="fs-3 fw-bold text-success">${counts.tested}</div><div class="text-muted small">Curated &amp; Verified</div></div></div>
            <div class="col-md-3 col-6 mb-3"><div class="p-3 border rounded bg-glass shadow-sm stat-filter-card" data-filter="in_progress" style="cursor: pointer;" title="Click to view components in verification"><div class="fs-3 fw-bold text-warning">${counts.inProgress}</div><div class="text-muted small">In Verification</div></div></div>
            <div class="col-md-3 col-6 mb-3"><div class="p-3 border rounded bg-glass shadow-sm stat-filter-card" data-filter="untested" style="cursor: pointer;" title="Click to view components pending verification"><div class="fs-3 fw-bold text-danger">${counts.untested}</div><div class="text-muted small">Pending Verification</div></div></div>
        </div>
        <h6 class="fw-bold mb-2"><i class="bi bi-shield-check me-1 text-success"></i> Curated &amp; Verified Progress (${testedPercent}%)</h6>
        <div class="progress mb-3" style="height: 20px;"><div class="progress-bar bg-success" role="progressbar" style="width: ${testedPercent}%" aria-valuenow="${testedPercent}" aria-valuemin="0" aria-valuemax="100">${testedPercent}%</div></div>
        <div id="stats-drilldown-section" class="mb-3 d-none">
            <div class="card bg-transparent border">
                <div class="card-header fw-bold bg-transparent d-flex justify-content-between align-items-center py-2">
                    <span id="drilldown-title"><i class="bi bi-list-task me-1"></i> Filtered Components</span>
                    <button type="button" class="btn-close btn-close-sm" id="close-drilldown-btn" aria-label="Close Drilldown"></button>
                </div>
                <div class="card-body p-0" style="max-height: 250px; overflow-y: auto;"><div class="list-group list-group-flush" id="drilldown-list"></div></div>
            </div>
        </div>
        <div class="row">
            <div class="col-md-6 mb-3"><div class="card bg-transparent border shadow-sm">
                <div class="card-header fw-bold bg-transparent"><i class="bi bi-layers me-1 text-info"></i> Architecture Totals</div>
                <ul class="list-group list-group-flush">
                    <li class="list-group-item d-flex justify-content-between align-items-center">Service Groups <span class="badge bg-info rounded-pill">${totalGroups}</span></li>
                    <li class="list-group-item d-flex justify-content-between align-items-center">Service Packages <span class="badge bg-primary rounded-pill">${totalPackages}</span></li>
                </ul>
            </div></div>
            <div class="col-md-6 mb-3"><div class="card bg-transparent border shadow-sm">
                <div class="card-header fw-bold bg-transparent"><i class="bi bi-clipboard-data me-1 text-warning"></i> Metadata Quality</div>
                <ul class="list-group list-group-flush">
                    <li class="list-group-item d-flex justify-content-between align-items-center stat-quality-card" data-filter="missing_desc" style="cursor: pointer;" title="Click to view components missing a description"><span><i class="bi bi-file-earmark-text me-2 text-warning"></i>Missing Description</span><span class="badge ${counts.missingDesc > 0 ? 'bg-warning text-dark' : 'bg-secondary'} rounded-pill">${counts.missingDesc}</span></li>
                    <li class="list-group-item d-flex justify-content-between align-items-center stat-quality-card" data-filter="missing_ui_port" style="cursor: pointer;" title="Click to view components with UI enabled but missing port variable"><span><i class="bi bi-window-sidebar me-2 text-danger"></i>UI Enabled (Missing Port Var)</span><span class="badge ${counts.missingUiPort > 0 ? 'bg-danger' : 'bg-secondary'} rounded-pill">${counts.missingUiPort}</span></li>
                    <li class="list-group-item d-flex justify-content-between align-items-center stat-quality-card" data-filter="missing_traefik_port" style="cursor: pointer;" title="Click to view components with Traefik enabled but missing internal port"><span><i class="bi bi-diagram-3 me-2 text-info"></i>Traefik Enabled (Missing Port)</span><span class="badge ${counts.missingTraefikPort > 0 ? 'bg-danger' : 'bg-secondary'} rounded-pill">${counts.missingTraefikPort}</span></li>
                </ul>
            </div></div>
        </div>`;
}

function filterComponentsForDrilldown(components, filterType) {
    const filters = {
        tested: [
            (c) => (c.test_status || '').toLowerCase() === 'tested',
            '<i class="bi bi-check-circle-fill me-1 text-success"></i> Curated &amp; Verified Components',
        ],
        in_progress: [
            (c) => ['in_progress', 'beta', 'testing'].includes((c.test_status || '').toLowerCase()),
            '<i class="bi bi-hourglass-split me-1 text-warning"></i> In Verification Components',
        ],
        untested: [
            (c) => { const st = (c.test_status || '').toLowerCase(); return st === 'untested' || !st; },
            '<i class="bi bi-exclamation-circle-fill me-1 text-danger"></i> Pending Verification Components',
        ],
        missing_desc: [
            (c) => !c.description || !c.description.trim(),
            '<i class="bi bi-file-earmark-text-fill me-1 text-warning"></i> Components Missing Description',
        ],
        missing_ui_port: [
            (c) => Boolean(c.has_ui && !c.ui_port_variable),
            '<i class="bi bi-exclamation-triangle-fill me-1 text-danger"></i> UI Enabled (Missing Port Var)',
        ],
        missing_traefik_port: [
            (c) => Boolean(c.has_traefik_support && !c.traefik_internal_port),
            '<i class="bi bi-diagram-3-fill me-1 text-danger"></i> Traefik Enabled (Missing Internal Port)',
        ],
    };
    const [predicate, prefix] = filters[filterType] || [() => true, '<i class="bi bi-collection-fill me-1 text-primary"></i> All Components'];
    const filtered = components.filter(predicate);
    return { filtered, titleHtml: `${prefix} (${filtered.length})` };
}

async function renderEcosystemStats(callbacks) {
    const modalBody = document.getElementById('stats-modal-body');
    if (!modalBody) return;

    try {
        const [rawData, groupsData, packagesData] = await Promise.all([
            fetchJson('/api/components'),
            fetchJson('/api/groups').catch(() => ({})),
            fetchJson('/api/packages').catch(() => ({})),
        ]);
        const components = Object.entries(rawData || {}).map(([id, comp]) => ({ ...comp, id: comp.id || id }));
        const counts = computeEcosystemCounts(components);
        modalBody.innerHTML = buildStatsModalMarkup(
            components.length,
            Object.keys(groupsData || {}).length,
            Object.keys(packagesData || {}).length,
            counts
        );

        const filterCards = modalBody.querySelectorAll('.stat-filter-card');
        const qualityCards = modalBody.querySelectorAll('.stat-quality-card');
        const drilldownSection = modalBody.querySelector('#stats-drilldown-section');
        const drilldownTitle = modalBody.querySelector('#drilldown-title');
        const drilldownList = modalBody.querySelector('#drilldown-list');

        const renderDrilldown = (filterType) => {
            filterCards.forEach((c) => c.classList.toggle('border-primary', c.dataset.filter === filterType));
            filterCards.forEach((c) => c.classList.toggle('shadow', c.dataset.filter === filterType));
            qualityCards.forEach((c) => {
                const match = c.dataset.filter === filterType;
                c.classList.toggle('bg-primary', match);
                c.classList.toggle('bg-opacity-25', match);
                c.classList.toggle('fw-bold', match);
            });

            const { filtered, titleHtml } = filterComponentsForDrilldown(components, filterType);
            drilldownTitle.innerHTML = titleHtml;
            drilldownList.innerHTML = '';

            if (filtered.length === 0) {
                drilldownList.innerHTML = '<div class="p-3 text-center text-muted small"><i class="bi bi-check-all me-1 text-success"></i> Great job! No components match this filter.</div>';
            } else {
                filtered.forEach((comp) => {
                    const item = document.createElement('div');
                    item.className = 'list-group-item d-flex justify-content-between align-items-center py-2';
                    const st = (comp.test_status || 'untested').toLowerCase();
                    const statusCls = st === 'tested' ? 'bg-success' : st === 'beta' || st === 'in_progress' ? 'bg-warning text-dark' : 'bg-danger';
                    const testedDate = comp.last_tested ? new Date(comp.last_tested).toLocaleDateString('nl-NL') : 'Nog niet geverifieerd';
                    item.innerHTML = `
                        <div>
                            <span class="fw-bold text-light">${comp.name || comp.id}</span>
                            <small class="text-muted ms-2">(${comp.group || 'general'})</small>
                            <span class="badge ${statusCls} ms-2" style="font-size: 0.75rem;">${st === 'tested' ? 'curated & verified' : comp.test_status || 'pending'}</span>
                            <small class="text-muted ms-2"><i class="bi bi-patch-check me-1"></i>Geverifieerd: ${testedDate}</small>
                        </div>
                        <button class="btn btn-sm btn-outline-primary navigate-comp-btn" data-comp-id="${comp.id}">Open <i class="bi bi-arrow-right-short"></i></button>`;
                    drilldownList.appendChild(item);
                });
                drilldownList.querySelectorAll('.navigate-comp-btn').forEach((btn) => {
                    btn.addEventListener('click', async (e) => {
                        const compId = e.currentTarget.dataset.compId;
                        if (!compId) return;
                        const modalEl = document.getElementById('statsModal');
                        if (modalEl) bootstrap.Modal.getInstance(modalEl)?.hide();
                        await callbacks.loadComponentDetails(compId, false);
                    });
                });
            }
            drilldownSection.classList.remove('d-none');
        };

        filterCards.forEach((c) => c.addEventListener('click', () => renderDrilldown(c.dataset.filter)));
        qualityCards.forEach((c) => c.addEventListener('click', () => renderDrilldown(c.dataset.filter)));
        modalBody.querySelector('#close-drilldown-btn')?.addEventListener('click', () => {
            drilldownSection.classList.add('d-none');
            filterCards.forEach((c) => c.classList.remove('border-primary', 'shadow'));
            qualityCards.forEach((c) => c.classList.remove('bg-primary', 'bg-opacity-25', 'fw-bold'));
        });
    } catch (err) {
        modalBody.innerHTML = `<div class="alert alert-danger mb-0">Failed to load statistics: ${err.message || err}</div>`;
    }
}

export function setupStatsModal(callbacks) {
    document.getElementById('statsModal')?.addEventListener('show.bs.modal', () => renderEcosystemStats(callbacks));
    document.getElementById('stats-btn')?.addEventListener('click', () => renderEcosystemStats(callbacks));
}
