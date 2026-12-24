// src/configurator_app/static/js/wizard/step3_nixos_catalog.js
// Interactive NixOS Services (options.json) & Nixpkgs (100k+) search, filter, pagination, and sync panes.

import { escapeHTML, fetchAPI, setButtonState, wizardState } from './state.js';

export function updateNixosTabPills(syncStatus) {
    const ids = Array.from(wizardState.selectedNixosCatalogIds);
    const svcSel = ids.filter((id) => id.startsWith('nixsvc:')).length;
    const pkgSel = ids.filter((id) => id.startsWith('nixpkg:')).length;

    const svcSelPill = document.getElementById('catalog-nixsvc-sel-pill');
    const pkgSelPill = document.getElementById('catalog-nixpkg-sel-pill');
    if (svcSelPill) {
        svcSelPill.textContent = String(svcSel);
        svcSelPill.classList.toggle('d-none', svcSel === 0);
    }
    if (pkgSelPill) {
        pkgSelPill.textContent = String(pkgSel);
        pkgSelPill.classList.toggle('d-none', pkgSel === 0);
    }
    if (syncStatus) {
        const svcTot = document.getElementById('catalog-nixsvc-total-pill');
        const pkgTot = document.getElementById('catalog-nixpkg-total-pill');
        if (svcTot) svcTot.textContent = Number(syncStatus.service_modules_count || 0).toLocaleString();
        if (pkgTot) pkgTot.textContent = Number(syncStatus.packages_count || 0).toLocaleString();
    }
}

function renderNixosCards(grid, items, isPkg) {
    if (!grid) return;
    if (!Array.isArray(items) || items.length === 0) {
        const emptyMsg = isPkg
            ? 'No Nixpkgs packages found. Click <strong>Sync Upstream Catalog</strong> in NixOS Services or adjust your search.'
            : 'No NixOS service modules match your search filter.';
        grid.innerHTML = `<div class="col-12 text-center text-muted py-4">${emptyMsg}</div>`;
        return;
    }

    grid.innerHTML = items
        .map((item) => {
            const compId = isPkg ? `nixpkg:${item.attr_path}` : `nixsvc:${item.service_id}`;
            const isSelected = wizardState.selectedNixosCatalogIds.has(compId);
            const title = isPkg ? `pkgs.${item.attr_path}` : item.option_prefix || item.service_id;
            const desc = item.description || (isPkg ? 'Nixpkgs package' : 'NixOS service module');
            const cardCls = isSelected ? 'card h-100 nixos-item-card border-info shadow-sm' : 'card h-100 nixos-item-card';
            const btnCls = isSelected
                ? 'btn btn-info text-dark btn-sm w-100 mt-2 fw-semibold'
                : 'btn btn-outline-info btn-sm w-100 mt-2';
            const btnLabel = isSelected ? '<i class="fa-solid fa-check me-1"></i>Selected' : 'Select';
            const verifiedBadge = item.is_verified
                ? '<span class="badge bg-success-subtle text-success border border-success-subtle me-1">Verified</span>'
                : '';
            const hwBadge = item.is_hardware_dependent
                ? '<span class="badge bg-warning-subtle text-warning border border-warning-subtle me-1" title="May require physical hardware or host device support on VMs">Hardware/Host</span>'
                : '';
            const metaBadges = isPkg
                ? `<span class="badge bg-secondary bg-opacity-50 border border-secondary-subtle text-light me-1">${escapeHTML(item.version || 'nixpkgs')}</span>` +
                  `<span class="badge bg-primary-subtle text-primary border border-primary-subtle me-1">${escapeHTML(item.category || 'CLI')}</span>` +
                  (item.unfree ? '<span class="badge bg-warning-subtle text-warning border border-warning-subtle">Unfree</span>' : '')
                : verifiedBadge +
                  hwBadge +
                  `<span class="badge bg-primary-subtle text-primary border border-primary-subtle me-1">${escapeHTML(item.category || 'Other')}</span>` +
                  `<span class="badge bg-secondary bg-opacity-50 border border-secondary-subtle text-light">${Number(item.option_count || 0)} opts</span>`;

            return `
                <div class="col">
                    <div class="${cardCls}" style="cursor: pointer;" data-nix-comp-id="${escapeHTML(compId)}">
                        <div class="card-body d-flex flex-column p-3 text-start">
                            <div class="d-flex justify-content-between align-items-start gap-2 mb-1">
                                <code class="fw-bold text-info text-break small">${escapeHTML(title)}</code>
                                <i class="fa-solid ${isPkg ? 'fa-cube' : 'fa-snowflake'} text-info"></i>
                            </div>
                            <div class="mb-2">${metaBadges}</div>
                            <p class="card-text small text-muted flex-grow-1 mb-2">${escapeHTML(desc)}</p>
                            <button type="button" class="${btnCls}" style="pointer-events: none;">${btnLabel}</button>
                        </div>
                    </div>
                </div>`;
        })
        .join('');
}

function updatePaneMetadata(dom, nixState, data, isPkg) {
    if (dom.statusEl && data.sync_status) {
        const st = data.sync_status;
        const count = isPkg ? st.packages_count : st.service_modules_count;
        const label = isPkg ? 'Nixpkgs packages' : 'declarative NixOS service modules';
        dom.statusEl.innerHTML = st.synced
            ? `Indexed <strong>${Number(count || 0).toLocaleString()}</strong> ${label} (<code>${escapeHTML(st.channel || '')}</code>).`
            : isPkg
                ? 'Not synced yet. Use <strong>Sync Upstream Catalog</strong> in the NixOS Services tab to index 130,000+ Nixpkgs.'
                : `Using built-in <strong>${Number(st.service_modules_count || 0)}</strong>-module subset. Click <strong>Sync Upstream Catalog</strong> to load 1,100+ modules &amp; 130,000+ Nixpkgs.`;
    }
    if (dom.summaryEl) {
        dom.summaryEl.textContent = `${Number(data.total || 0).toLocaleString()} ${isPkg ? 'Nixpkgs packages' : 'NixOS modules'} (${data.source || 'catalog'})`;
    }
    if (dom.pageInfoEl) dom.pageInfoEl.textContent = `Page ${nixState.page} / ${nixState.totalPages}`;
    if (dom.prevBtn) dom.prevBtn.disabled = nixState.page <= 1;
    if (dom.nextBtn) dom.nextBtn.disabled = nixState.page >= nixState.totalPages;
    if (dom.catEl && data.categories) {
        const prevCat = nixState.category;
        const opts = ['<option value="all">All Categories</option>'];
        Object.entries(data.categories).forEach(([catName, cnt]) => {
            opts.push(`<option value="${escapeHTML(catName)}">${escapeHTML(catName)} (${cnt})</option>`);
        });
        dom.catEl.innerHTML = opts.join('');
        dom.catEl.value = prevCat === 'all' || data.categories[prevCat] ? prevCat : 'all';
        nixState.category = dom.catEl.value;
    }
}

function toggleNixosCardSelection(compId, items) {
    if (wizardState.selectedNixosCatalogIds.has(compId)) {
        wizardState.selectedNixosCatalogIds.delete(compId);
        wizardState.selectedNixosItemsMap.delete(compId);
        return;
    }
    wizardState.selectedNixosCatalogIds.add(compId);
    const matched = items.find(
        (it) => compId === `nixpkg:${it.attr_path}` || compId === `nixsvc:${it.service_id}`
    );
    wizardState.selectedNixosItemsMap.set(compId, {
        id: compId,
        name: matched
            ? compId.startsWith('nixpkg:')
                ? `pkgs.${matched.attr_path} (${matched.version || 'nixpkgs'})`
                : matched.option_prefix || matched.service_id
            : compId,
        description: matched?.description || 'NixOS catalog selection',
    });
}

function bindNixosPaneControls(dom, nixState, isPkg, loadPane, onSelectionChange) {
    let searchTimer = null;
    dom.searchEl?.addEventListener('input', () => {
        nixState.query = dom.searchEl.value;
        nixState.page = 1;
        if (searchTimer) clearTimeout(searchTimer);
        searchTimer = setTimeout(loadPane, 200);
    });
    dom.catEl?.addEventListener('change', () => { nixState.category = dom.catEl.value; nixState.page = 1; loadPane(); });
    dom.flagEl?.addEventListener('change', () => { nixState.flag = dom.flagEl.checked; nixState.page = 1; loadPane(); });
    dom.verifiedEl?.addEventListener('change', () => { nixState.verifiedOnly = dom.verifiedEl.checked; nixState.page = 1; loadPane(); });
    dom.prevBtn?.addEventListener('click', () => { if (nixState.page > 1) { nixState.page -= 1; loadPane(); } });
    dom.nextBtn?.addEventListener('click', () => { if (nixState.page < nixState.totalPages) { nixState.page += 1; loadPane(); } });

    dom.clearBtn?.addEventListener('click', () => {
        const prefix = isPkg ? 'nixpkg:' : 'nixsvc:';
        Array.from(wizardState.selectedNixosCatalogIds).forEach((id) => {
            if (id.startsWith(prefix)) {
                wizardState.selectedNixosCatalogIds.delete(id);
                wizardState.selectedNixosItemsMap.delete(id);
            }
        });
        renderNixosCards(dom.grid, nixState.items, isPkg);
        updateNixosTabPills(null);
        onSelectionChange();
    });

    dom.grid?.addEventListener('click', (evt) => {
        const card = evt.target instanceof Element ? evt.target.closest('.nixos-item-card') : null;
        const compId = card ? card.getAttribute('data-nix-comp-id') : null;
        if (!compId) return;
        toggleNixosCardSelection(compId, nixState.items);
        renderNixosCards(dom.grid, nixState.items, isPkg);
        updateNixosTabPills(null);
        onSelectionChange();
    });
}

export function initNixosCatalogPane(kind, { paneRefreshers, paneLoaders, onSelectionChange }) {
    const isPkg = kind === 'packages';
    const pfx = isPkg ? 'nixpkg' : 'nixsvc';
    const nixState = { query: '', category: 'all', flag: false, verifiedOnly: false, page: 1, totalPages: 1, items: [] };

    const dom = {
        grid: document.getElementById(`${pfx}-grid`),
        searchEl: document.getElementById(`${pfx}-search`),
        catEl: document.getElementById(`${pfx}-category`),
        flagEl: document.getElementById(`${pfx}-flag-toggle`),
        verifiedEl: document.getElementById(`${pfx}-verified-toggle`),
        summaryEl: document.getElementById(`${pfx}-summary`),
        statusEl: document.getElementById(`${pfx}-status-line`),
        pageInfoEl: document.getElementById(`${pfx}-page-info`),
        prevBtn: document.getElementById(`${pfx}-prev-btn`),
        nextBtn: document.getElementById(`${pfx}-next-btn`),
        clearBtn: document.getElementById(`${pfx}-clear-btn`),
    };

    const loadPane = async () => {
        if (!dom.grid) return;
        const params = new URLSearchParams({
            kind,
            q: nixState.query,
            category: nixState.category,
            page: String(nixState.page),
            page_size: '24',
        });
        if (isPkg) params.set('include_unfree', nixState.flag ? 'false' : 'true');
        else {
            params.set('include_system', nixState.flag ? 'true' : 'false');
            if (nixState.verifiedOnly) params.set('verified_only', 'true');
        }
        try {
            const data = await fetchAPI(`/api/nixos/catalog?${params.toString()}`);
            nixState.items = Array.isArray(data.items) ? data.items : [];
            nixState.page = data.page || 1;
            nixState.totalPages = data.total_pages || 1;
            updatePaneMetadata(dom, nixState, data, isPkg);
            renderNixosCards(dom.grid, nixState.items, isPkg);
            updateNixosTabPills(data.sync_status);
        } catch (err) {
            dom.grid.innerHTML = `<div class="col-12 text-center text-danger py-3">Failed to load NixOS catalog: ${escapeHTML(err.message || 'Unknown error')}</div>`;
        }
    };

    bindNixosPaneControls(dom, nixState, isPkg, loadPane, onSelectionChange);
    paneRefreshers.push(() => { renderNixosCards(dom.grid, nixState.items, isPkg); updateNixosTabPills(null); });
    paneLoaders.push(() => { nixState.page = 1; return loadPane(); });
    loadPane();
}

export function bindNixosSyncButton(paneLoaders) {
    const syncBtn = document.getElementById('nixsvc-sync-btn');
    const channelSel = document.getElementById('nixsvc-channel-select');
    if (!syncBtn) return;
    syncBtn.addEventListener('click', async () => {
        const channel = channelSel ? channelSel.value : 'nixos-25.11';
        setButtonState(syncBtn, true, { loadingText: 'Syncing upstream...' });
        try {
            await fetchAPI('/api/nixos/catalog/sync', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ channel, include_packages: true }),
            });
            await Promise.all(paneLoaders.map((fn) => fn()));
        } catch (err) {
            const statusEl = document.getElementById('nixsvc-status-line');
            if (statusEl) statusEl.textContent = `Sync failed: ${err.message || 'Unknown error'}`;
        } finally {
            setButtonState(syncBtn, false, {
                text: '<i class="fa-solid fa-rotate me-1"></i>Sync Upstream Catalog',
            });
        }
    });
}
