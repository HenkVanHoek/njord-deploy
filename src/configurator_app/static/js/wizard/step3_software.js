// src/configurator_app/static/js/wizard/step3_software.js
/* global bootstrap */
// Step 3: Applications Marketplace rendering, card/bundle selection, search filter, and NixOS tabs.

import {
    escapeHTML,
    fetchAPI,
    getWizardElements,
    t,
    toggleProgressBarVisibility,
    updateWizardFooter,
    wizardState,
} from './state.js';
import { buildCuratedTabsMarkup, buildNixosPaneHtml } from './step3_catalog_cards.js';
import { bindNixosSyncButton, initNixosCatalogPane } from './step3_nixos_catalog.js';

function setCuratedCardVisual(compId, isSelected) {
    const cb = document.getElementById(`comp-${compId}`);
    const card = document.querySelector(`.component-card[data-component-id="${compId}"]`);
    if (cb) cb.checked = isSelected;
    if (!card) return;
    const btn = card.querySelector('.btn-select-software');
    card.classList.toggle('border-success', isSelected);
    if (btn) {
        btn.className = isSelected
            ? 'btn btn-success btn-select-software mt-3 w-100'
            : 'btn btn-outline-primary btn-select-software mt-3 w-100';
        btn.innerHTML = isSelected ? '<i class="fa-solid fa-check me-2"></i>Selected' : 'Select';
    }
}

function updatePackageCheckboxes() {
    document.querySelectorAll('.package-card').forEach((card) => {
        const pkgId = card.dataset.packageId;
        const checkbox = document.getElementById(`pkg-${pkgId}`);
        const button = card.querySelector('.btn-select-package');
        const compIds = JSON.parse(card.dataset.components || '[]');
        if (compIds.length === 0) return;

        const checkedCount = compIds.filter((id) => {
            const inp = document.getElementById(`comp-${id}`);
            return inp && inp.checked;
        }).length;
        const allChecked = checkedCount === compIds.length;
        if (checkbox) checkbox.checked = allChecked;

        card.classList.remove('border-primary', 'border-info', 'border-success');
        card.classList.add(allChecked ? 'border-success' : 'border-primary');
        if (button) {
            button.className = allChecked
                ? 'btn btn-success btn-select-package mt-2 w-100'
                : 'btn btn-outline-primary btn-select-package mt-2 w-100';
            button.innerHTML = allChecked
                ? `<i class="fa-solid fa-check me-2"></i>Bundle Selected (${compIds.length} Apps)`
                : '<i class="fa-solid fa-wand-magic-sparkles me-1"></i>Select 1-Click Bundle';
        }
    });
}

function updateCuratedSelectionPill() {
    const pill = document.getElementById('catalog-curated-sel-pill');
    if (!pill) return;
    const count = document.querySelectorAll(
        '#v-pills-tabContent .form-check-input:not(.package-checkbox):checked'
    ).length;
    pill.textContent = String(count);
    pill.classList.toggle('d-none', count === 0);
}

function syncStep2SummaryBar(defaultCompIds) {
    const curatedIds = Array.from(
        document.querySelectorAll('#v-pills-tabContent .form-check-input:not(.package-checkbox):checked')
    ).map((el) => el.value);
    wizardState.selectedComponentsCache = Array.from(
        new Set([...curatedIds, ...Array.from(wizardState.selectedNixosCatalogIds)])
    );

    const defaultSwitch = document.getElementById('toggle-default-services-switch');
    if (defaultSwitch && defaultCompIds.length > 0) {
        defaultSwitch.checked = defaultCompIds.every((id) =>
            wizardState.selectedComponentsCache.includes(id)
        );
    }

    const chipsEl = document.getElementById('step2-selected-chips');
    if (!chipsEl) return;
    if (wizardState.selectedComponentsCache.length === 0) {
        chipsEl.innerHTML =
            '<span class="small text-muted"><i class="fa-solid fa-circle-info me-1"></i>No services selected yet.</span>';
        return;
    }
    const chipsHtml = wizardState.selectedComponentsCache
        .map((cid) => {
            const meta =
                wizardState.allSoftwareCache.find((c) => c.id === cid) ||
                wizardState.selectedNixosItemsMap.get(cid);
            const label = meta ? meta.name : cid;
            const badgeCls =
                cid.startsWith('nixsvc:') || cid.startsWith('nixpkg:')
                    ? 'badge bg-info text-dark d-inline-flex align-items-center gap-1'
                    : 'badge bg-success text-white d-inline-flex align-items-center gap-1';
            return `<span class="${badgeCls}" style="cursor: pointer;" data-remove-comp-id="${escapeHTML(cid)}" title="Click to skip/remove from this deployment">${escapeHTML(label)} <i class="fa-solid fa-xmark"></i></span>`;
        })
        .join('');
    chipsEl.innerHTML = '<span class="small fw-semibold text-muted me-1">Selected:</span>' + chipsHtml;
}

function bindCuratedCardSelection(onChange) {
    document.querySelectorAll('.component-card').forEach((card) => {
        card.addEventListener('click', () => {
            const compId = card.dataset.componentId;
            const checkbox = document.getElementById(`comp-${compId}`);
            if (!checkbox) return;
            const nextState = !checkbox.checked;
            if (card.dataset.exclusive === 'true' && nextState) {
                document
                    .querySelectorAll(`.component-card[data-group-name="${card.dataset.groupName}"]`)
                    .forEach((other) => {
                        if (other !== card) setCuratedCardVisual(other.dataset.componentId, false);
                    });
            }
            setCuratedCardVisual(compId, nextState);
            updatePackageCheckboxes();
            onChange();
        });
    });

    document.querySelectorAll('.package-card').forEach((card) => {
        card.addEventListener('click', () => {
            const checkbox = document.getElementById(`pkg-${card.dataset.packageId}`);
            if (!checkbox) return;
            checkbox.checked = !checkbox.checked;
            const compIds = JSON.parse(card.dataset.components || '[]');
            compIds.forEach((id) => setCuratedCardVisual(id, checkbox.checked));
            updatePackageCheckboxes();
            onChange();
        });
    });
}

function bindCatalogSearch() {
    const searchInput = document.getElementById('component-search-input');
    const clearSearchBtn = document.getElementById('clear-component-search-btn');
    if (!searchInput) return;

    const handleSearch = () => {
        const query = searchInput.value.trim().toLowerCase();
        if (clearSearchBtn) clearSearchBtn.classList.toggle('d-none', !query);
        let firstTabWithMatches = null;

        document.querySelectorAll('#v-pills-tabContent > .tab-pane').forEach((tabPane) => {
            let visibleCount = 0;
            tabPane.querySelectorAll('.row > .col').forEach((col) => {
                const card = col.querySelector('.component-card, .package-card');
                if (!card) return;
                const text = (card.getAttribute('data-search-text') || '').toLowerCase();
                const matches = !query || text.includes(query);
                col.classList.toggle('d-none', !matches);
                if (matches) visibleCount += 1;
            });

            const existingNoRes = tabPane.querySelector('.no-search-results-msg');
            if (query && visibleCount === 0 && !existingNoRes) {
                const row = tabPane.querySelector('.row');
                if (row) {
                    const msgDiv = document.createElement('div');
                    msgDiv.className = 'col-12 text-center text-muted py-4 no-search-results-msg';
                    msgDiv.innerHTML = `<i class="fa-solid fa-filter-circle-xmark me-2"></i>No applications matching "<strong>${escapeHTML(query)}</strong>" in this category.`;
                    row.appendChild(msgDiv);
                }
            } else if ((!query || visibleCount > 0) && existingNoRes) {
                existingNoRes.remove();
            }

            const tabBtn = document.querySelector(`button[data-bs-target="#${tabPane.id}"]`);
            if (!tabBtn) return;
            const badge = tabBtn.querySelector('.search-match-badge');
            if (query) {
                if (!badge) {
                    const span = document.createElement('span');
                    span.className = 'badge rounded-pill bg-primary-subtle text-primary ms-auto search-match-badge';
                    span.textContent = String(visibleCount);
                    tabBtn.appendChild(span);
                } else {
                    badge.textContent = String(visibleCount);
                }
                if (visibleCount > 0 && !firstTabWithMatches) firstTabWithMatches = tabBtn;
            } else if (badge) {
                badge.remove();
            }
        });

        const activePane = document.querySelector('#v-pills-tabContent > .tab-pane.active');
        if (query && activePane && activePane.querySelectorAll('.row > .col:not(.d-none)').length === 0 && firstTabWithMatches) {
            bootstrap.Tab.getOrCreateInstance(firstTabWithMatches).show();
        }
    };

    searchInput.addEventListener('input', handleSearch);
    if (clearSearchBtn) {
        clearSearchBtn.addEventListener('click', () => {
            searchInput.value = '';
            handleSearch();
            searchInput.focus();
        });
    }
}

function buildMarketplaceShellHtml(tabNavHTML, tabContentHTML, hasNixosTarget, defaultCompIds) {
    const curatedHtml = `
        <div class="d-flex flex-wrap justify-content-between align-items-center mb-4 gap-3">
            <div><h3 class="h5 mb-1"><i class="fa-solid fa-shield-check me-2 text-primary"></i>Curated &amp; Verified Catalog</h3><p class="text-muted small mb-0">Browse categories or search across all curated NjordDeploy applications and turnkey stacks.</p></div>
            <div class="input-group" style="max-width: 340px;">
                <span class="input-group-text bg-white border-end-0 text-muted"><i class="fa-solid fa-magnifying-glass"></i></span>
                <input type="text" class="form-control border-start-0 ps-0" id="component-search-input" placeholder="Search applications, tags..." autocomplete="off">
                <button class="btn btn-outline-secondary d-none" type="button" id="clear-component-search-btn" title="Clear search"><i class="fa-solid fa-xmark"></i></button>
            </div>
        </div>
        <div class="row">
            <div class="col-md-3 mb-4"><div class="card p-2 border-0 bg-transparent">${tabNavHTML}</div></div>
            <div class="col-md-9"><div id="marketplace-container" class="mb-4">${tabContentHTML}</div></div>
        </div>
        <div class="alert alert-info mt-4 p-3 text-start" role="alert">
            <i class="fa-solid fa-circle-info me-2 text-primary"></i>
            <strong>Recommended Utilities:</strong> For a complete management experience, we highly recommend selecting
            <strong>Arcane</strong> (open-source) / <strong>Dockhand</strong> / <strong>Portainer</strong> (for container management),
            <strong>FileBrowser</strong> (for visual file editing), and <strong>Homarr</strong> (as a central dashboard for all your services).
        </div>`;

    const catalogBody = hasNixosTarget
        ? `<div class="card p-2 mb-4"><ul class="nav nav-pills nav-fill gap-2 mb-0" id="wizard-catalog-tabs" role="tablist">
                <li class="nav-item" role="presentation"><button class="nav-link text-center mb-0 fw-semibold" id="catalog-tab-curated" data-bs-toggle="pill" data-bs-target="#catalog-pane-curated" type="button" role="tab" aria-selected="false"><i class="fa-solid fa-shield-halved me-1"></i>Curated &amp; Verified <span id="catalog-curated-sel-pill" class="badge rounded-pill bg-primary text-white ms-1 d-none">0</span></button></li>
                <li class="nav-item" role="presentation"><button class="nav-link active text-center mb-0 fw-semibold" id="catalog-tab-nixsvc" data-bs-toggle="pill" data-bs-target="#catalog-pane-nixsvc" type="button" role="tab" aria-selected="true"><i class="fa-solid fa-snowflake me-1"></i>NixOS Services <span class="small opacity-75">(options.json)</span> <span id="catalog-nixsvc-total-pill" class="badge rounded-pill bg-dark text-info border border-info-subtle ms-1">...</span> <span id="catalog-nixsvc-sel-pill" class="badge rounded-pill bg-success text-white ms-1 d-none">0</span></button></li>
                <li class="nav-item" role="presentation"><button class="nav-link text-center mb-0 fw-semibold" id="catalog-tab-nixpkg" data-bs-toggle="pill" data-bs-target="#catalog-pane-nixpkg" type="button" role="tab" aria-selected="false"><i class="fa-solid fa-cubes me-1"></i>Nixpkgs Library <span class="small opacity-75">(100k+)</span> <span id="catalog-nixpkg-total-pill" class="badge rounded-pill bg-dark text-info border border-info-subtle ms-1">...</span> <span id="catalog-nixpkg-sel-pill" class="badge rounded-pill bg-success text-white ms-1 d-none">0</span></button></li>
           </ul></div>
           <div class="tab-content" id="wizard-catalog-tab-content">
                <div class="tab-pane fade" id="catalog-pane-curated" role="tabpanel">${curatedHtml}</div>
                <div class="tab-pane fade show active" id="catalog-pane-nixsvc" role="tabpanel">${buildNixosPaneHtml('services')}</div>
                <div class="tab-pane fade" id="catalog-pane-nixpkg" role="tabpanel">${buildNixosPaneHtml('packages')}</div>
           </div>`
        : curatedHtml;

    const defaultLabels = escapeHTML(
        defaultCompIds.map((id) => wizardState.allSoftwareCache.find((c) => c.id === id)?.name || id).join(' & ')
    );
    const defaultToggleHtml = defaultCompIds.length > 0
        ? `<div class="form-check form-switch mb-0 small"><input class="form-check-input" type="checkbox" id="toggle-default-services-switch" style="cursor: pointer;"><label class="form-check-label fw-semibold" for="toggle-default-services-switch" style="cursor: pointer;">Pre-select Default Utilities (${defaultLabels})</label><span class="text-muted d-block" style="font-size: 0.75rem;">Disable when installing onto an existing server where these already run.</span></div>`
        : '';

    return `
        <div class="text-start">
            <div class="mb-3">
                <h2 class="h4 mb-1"><i class="fa-solid fa-store me-2 text-primary"></i>Applications Marketplace</h2>
                <p class="text-muted small mb-0">${hasNixosTarget ? 'Choose from NjordDeploy Curated &amp; Verified stacks, declarative NixOS Services, or 130,000+ Nixpkgs packages.' : 'Browse categories or search across all available services and stacks.'}</p>
            </div>
            <div class="card p-2 px-3 mb-3 border-secondary" id="step2-selection-summary-card">
                <div class="d-flex flex-wrap justify-content-between align-items-center gap-2">
                    <div class="d-flex flex-wrap align-items-center gap-1" id="step2-selected-chips"></div>
                    ${defaultToggleHtml}
                </div>
            </div>
            ${catalogBody}
            <div id="step3-action-area"></div>
        </div>`;
}

export async function renderStep3_SelectSoftware(nav) {
    toggleProgressBarVisibility(true, 50);
    const { wizardHeader, wizardBody } = getWizardElements();
    if (wizardHeader) {
        wizardHeader.innerHTML = '<strong>' + escapeHTML(t('step_2_of_4', 'Step 2 of 4: Select Software')) + '</strong>';
    }
    updateWizardFooter(t('wizard_footer_select_software', 'Choose software to install. Selections in a category are mutually exclusive.'));

    try {
        const [softwareData, groupsData] = await Promise.all([
            fetchAPI('/get-available-software', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ devices: Object.values(wizardState.managedDeviceCache) }),
            }),
            fetchAPI('/get-software-groups'),
        ]);

        wizardState.allSoftwareCache = softwareData.available_software;
        const isExisting = Object.values(wizardState.managedDeviceCache).some((d) => d && d.existing_target === true);
        const defaultCompIds = wizardState.allSoftwareCache.filter((c) => c.default).map((c) => c.id);
        if (!wizardState.defaultServicesInitialized) {
            wizardState.defaultServicesInitialized = true;
            if (!isExisting) {
                defaultCompIds.forEach((id) => {
                    if (!wizardState.selectedComponentsCache.includes(id)) wizardState.selectedComponentsCache.push(id);
                });
            }
        }

        const { tabNavHTML, tabContentHTML } = buildCuratedTabsMarkup(softwareData.available_packages || {}, groupsData.groups);
        const hasNixosTarget = Object.values(wizardState.managedDeviceCache).some((d) => d && d.target_type === 'nixos');
        wizardBody.innerHTML = buildMarketplaceShellHtml(tabNavHTML, tabContentHTML, hasNixosTarget, defaultCompIds);

        const paneRefreshers = [];
        const onChange = () => {
            if (hasNixosTarget) updateCuratedSelectionPill();
            syncStep2SummaryBar(defaultCompIds);
        };

        bindCuratedCardSelection(onChange);
        bindCatalogSearch();
        updatePackageCheckboxes();

        const defaultToggle = document.getElementById('toggle-default-services-switch');
        if (defaultToggle) {
            defaultToggle.addEventListener('change', () => {
                defaultCompIds.forEach((cid) => setCuratedCardVisual(cid, defaultToggle.checked));
                updatePackageCheckboxes();
                onChange();
            });
        }

        const chipsContainer = document.getElementById('step2-selected-chips');
        if (chipsContainer) {
            chipsContainer.addEventListener('click', (evt) => {
                const chip = evt.target instanceof Element ? evt.target.closest('[data-remove-comp-id]') : null;
                const compId = chip ? chip.getAttribute('data-remove-comp-id') : null;
                if (!compId) return;
                if (compId.startsWith('nixsvc:') || compId.startsWith('nixpkg:')) {
                    wizardState.selectedNixosCatalogIds.delete(compId);
                    wizardState.selectedNixosItemsMap.delete(compId);
                    paneRefreshers.forEach((fn) => fn());
                } else {
                    setCuratedCardVisual(compId, false);
                    updatePackageCheckboxes();
                }
                onChange();
            });
        }
        onChange();

        if (hasNixosTarget) {
            const paneLoaders = [];
            initNixosCatalogPane('services', { paneRefreshers, paneLoaders, onSelectionChange: onChange });
            initNixosCatalogPane('packages', { paneRefreshers, paneLoaders, onSelectionChange: onChange });
            bindNixosSyncButton(paneLoaders);
        }

        const actionWrapper = document.createElement('div');
        actionWrapper.className = 'sticky-action-bar';
        const backBtn = document.createElement('button');
        backBtn.id = 'back-to-step2-btn';
        backBtn.className = 'btn btn-outline-secondary btn-lg';
        backBtn.innerHTML = '<i class="fa-solid fa-arrow-left me-2"></i>Back';
        backBtn.addEventListener('click', () => { if (wizardState.lastScanData) nav.goStep2(wizardState.lastScanData); });
        const proceedBtn = document.createElement('button');
        proceedBtn.id = 'proceed-to-step4-btn';
        proceedBtn.className = 'btn btn-primary btn-lg';
        proceedBtn.innerHTML = '<i class="fa-solid fa-sliders me-2"></i>Configure Services';
        proceedBtn.addEventListener('click', () => nav.goStep4());
        actionWrapper.append(backBtn, proceedBtn);
        document.getElementById('step3-action-area')?.appendChild(actionWrapper);
    } catch (error) {
        console.error('Error fetching software list:', error);
        wizardBody.innerHTML = `<p class="text-center text-danger">An error occurred while loading the software list: ${escapeHTML(error.message)}</p>`;
    }
}
