// src/configurator_app/static/js/wizard/step3_catalog_cards.js
// Pure HTML builders for curated component cards, turnkey bundle cards, category tabs, and NixOS panes.

import { escapeHTML, wizardState } from './state.js';

function getComponentIconClass(compId) {
    const id = compId.toLowerCase();
    const iconRules = [
        [['nextcloud'], 'fa-solid fa-cloud text-primary'],
        [['vaultwarden', 'bitwarden'], 'fa-solid fa-key text-warning'],
        [['caddy'], 'fa-solid fa-network-wired text-info'],
        [['nginx'], 'fa-solid fa-server text-info'],
        [['pi-hole', 'adguard'], 'fa-solid fa-shield-halved text-danger'],
        [['gitea', 'git'], 'fa-brands fa-git-alt text-warning'],
        [['home-assistant', 'homeassistant'], 'fa-solid fa-house-laptop text-success'],
        [['portainer', 'dockhand', 'arcane'], 'fa-brands fa-docker text-primary'],
        [['filebrowser'], 'fa-solid fa-folder-open text-warning'],
        [['homarr'], 'fa-solid fa-table-columns text-info'],
        [['redis'], 'fa-solid fa-database text-danger'],
        [['mariadb', 'mysql', 'postgres'], 'fa-solid fa-database text-primary'],
        [['litellm', 'open-webui', 'ollama', 'qwen'], 'fa-solid fa-robot text-primary'],
    ];
    for (const [keywords, cls] of iconRules) {
        if (keywords.some((kw) => id.includes(kw))) return cls;
    }
    return 'fa-solid fa-cubes text-secondary';
}

function getGroupIconClass(groupName) {
    const g = groupName.toLowerCase();
    const rules = [
        [['database'], 'fa-solid fa-database'],
        [['productivity'], 'fa-solid fa-cubes'],
        [['network', 'dns'], 'fa-solid fa-circle-nodes'],
        [['security'], 'fa-solid fa-shield-halved'],
        [['ai', 'llm'], 'fa-solid fa-robot'],
        [['media'], 'fa-solid fa-photo-film'],
        [['home', 'iot', 'automation'], 'fa-solid fa-house-signal'],
        [['chat', 'message', 'communication'], 'fa-solid fa-comments'],
        [['system', 'tool', 'utilities'], 'fa-solid fa-toolbox'],
        [['dashboard'], 'fa-solid fa-gauge-high'],
    ];
    for (const [keywords, cls] of rules) {
        if (keywords.some((kw) => g.includes(kw))) return cls;
    }
    return 'fa-solid fa-shapes';
}

function buildMatrixBadgesHtml(supMatrix) {
    if (!supMatrix || typeof supMatrix !== 'object') return '';
    const engines = Array.isArray(supMatrix.engines) ? supMatrix.engines : ['docker', 'podman'];
    const modes = Array.isArray(supMatrix.modes) ? supMatrix.modes : ['lxc', 'vm'];
    let html = '';
    if (engines.length === 1 && engines[0] === 'docker') {
        html += '<span class="badge bg-primary-subtle text-primary border border-primary-subtle small me-1 mb-2"><i class="fa-brands fa-docker me-1"></i>Docker Only</span>';
    } else if (engines.length === 1 && engines[0] === 'podman') {
        html += '<span class="badge bg-warning-subtle text-warning border border-warning-subtle small me-1 mb-2"><i class="fa-solid fa-feather-pointed me-1"></i>Podman Only</span>';
    }
    if (modes.length === 1 && modes[0] === 'vm') {
        html += '<span class="badge bg-info-subtle text-info border border-info-subtle small me-1 mb-2"><i class="fa-solid fa-server me-1"></i>VM Only</span>';
    } else if (modes.length === 1 && modes[0] === 'lxc') {
        html += '<span class="badge bg-secondary-subtle text-secondary border border-secondary-subtle small me-1 mb-2"><i class="fa-solid fa-box me-1"></i>LXC Only</span>';
    }
    return html;
}

export function createComponentCard(component, groupName, isExclusive) {
    const escapedId = escapeHTML(component.id);
    const isChecked = wizardState.selectedComponentsCache.includes(component.id);
    const matrixBadgeHtml = buildMatrixBadgesHtml(component.supported_matrix);
    const cardClass = isChecked ? 'card h-100 component-card border-success' : 'card h-100 component-card';
    const btnClass = isChecked
        ? 'btn btn-success btn-select-software w-100'
        : 'btn btn-outline-primary btn-select-software w-100';
    const btnText = isChecked ? '<i class="fa-solid fa-check me-2"></i>Selected' : 'Select';
    const searchKeywords = [
        component.name || '',
        component.id || '',
        component.description || '',
        groupName || '',
        ...(Array.isArray(component.tags) ? component.tags : []),
    ]
        .join(' ')
        .toLowerCase();

    return `
        <div class="col">
            <div class="${cardClass}" style="cursor: pointer; transition: all 0.2s;" data-component-id="${escapedId}" data-group-name="${escapeHTML(groupName)}" data-exclusive="${isExclusive}" data-search-text="${escapeHTML(searchKeywords)}">
                <div class="card-body d-flex flex-column align-items-center text-center p-3">
                    <div class="mb-3 p-3 bg-light rounded-circle d-flex align-items-center justify-content-center" style="width: 70px; height: 70px; background-color: rgba(255,255,255,0.05) !important;">
                        <i class="${getComponentIconClass(component.id)} fa-2x"></i>
                    </div>
                    ${matrixBadgeHtml ? `<div>${matrixBadgeHtml}</div>` : ''}
                    <h5 class="card-title fw-bold mb-2">${escapeHTML(component.name)}</h5>
                    <p class="card-text small text-muted flex-grow-1">${escapeHTML(component.description)}</p>
                    <input type="checkbox" class="form-check-input d-none" id="comp-${escapedId}" value="${escapedId}" ${isChecked ? 'checked' : ''}>
                    <button class="${btnClass} mt-3" type="button" style="pointer-events: none;">${btnText}</button>
                </div>
            </div>
        </div>
    `;
}

function buildPackageCardHtml(pkgId, pkg) {
    const pkgComponents =
        pkg.components && Array.isArray(pkg.components)
            ? wizardState.allSoftwareCache.filter((c) => pkg.components.includes(c.id))
            : wizardState.allSoftwareCache.filter((c) => c.package_id === pkgId);
    const compNames = pkgComponents.map((c) => c.name).join(', ');
    const isMsp =
        (pkg.badge && pkg.badge.toLowerCase().includes('msp')) ||
        pkgId.includes('workplace') ||
        pkgId.includes('archive') ||
        pkgId.includes('agile') ||
        pkgId.includes('observability');
    const badgeClass = isMsp ? 'bg-primary text-white' : 'bg-secondary text-white';
    const badgeIcon = isMsp ? 'fa-solid fa-briefcase' : 'fa-solid fa-cubes';
    const badgeText = pkg.badge || (isMsp ? 'MSP Turnkey Bundle' : 'Curated Stack');
    const iconClass = pkg.icon || (isMsp ? 'fa-solid fa-briefcase' : 'fa-solid fa-layer-group');
    const searchText = [pkg.name || '', pkgId, pkg.description || '', badgeText, compNames]
        .join(' ')
        .toLowerCase();
    const pillsHtml = pkgComponents
        .map(
            (c) =>
                `<span class="badge bg-body-secondary text-body border small text-truncate" style="max-width: 140px;" title="${escapeHTML(c.name)}"><i class="fa-solid fa-cube text-primary me-1"></i>${escapeHTML(c.name)}</span>`
        )
        .join('');
    const escapedPkgId = escapeHTML(pkgId);

    return `
        <div class="col">
            <div class="card h-100 package-card border-primary shadow-sm" style="cursor: pointer; transition: all 0.25s ease;" data-package-id="${escapedPkgId}" data-components="${escapeHTML(JSON.stringify(pkgComponents.map((c) => c.id)))}" data-search-text="${escapeHTML(searchText)}">
                <div class="card-body d-flex flex-column align-items-center text-center p-3">
                    <div class="d-flex justify-content-between align-items-center w-100 mb-2">
                        <span class="badge ${badgeClass} shadow-sm"><i class="${badgeIcon} me-1"></i>${escapeHTML(badgeText)}</span>
                        <span class="badge bg-dark-subtle text-body-secondary small">${pkgComponents.length} Apps</span>
                    </div>
                    <div class="mb-2 p-3 bg-light rounded-circle d-flex align-items-center justify-content-center shadow-sm" style="width: 60px; height: 60px; background-color: rgba(255,255,255,0.05) !important;">
                        <i class="${escapeHTML(iconClass)} text-primary fa-xl"></i>
                    </div>
                    <h5 class="card-title fw-bold mb-1 fs-6">${escapeHTML(pkg.name)}</h5>
                    <p class="card-text small text-muted flex-grow-1 mb-2">${escapeHTML(pkg.description || 'A pre-configured turnkey stack of services.')}</p>
                    <div class="d-flex flex-wrap justify-content-center gap-1 my-2 w-100" style="max-height: 75px; overflow-y: auto;">${pillsHtml}</div>
                    <input type="checkbox" class="form-check-input package-checkbox d-none" id="pkg-${escapedPkgId}" value="${escapedPkgId}">
                    <button class="btn btn-outline-primary btn-select-package mt-2 w-100" type="button" style="pointer-events: none;">
                        <i class="fa-solid fa-wand-magic-sparkles me-1"></i>Select 1-Click Bundle
                    </button>
                </div>
            </div>
        </div>
    `;
}

export function buildCuratedTabsMarkup(packages, groups) {
    const allGrouped = new Set(Object.values(groups).flatMap((g) => (Array.isArray(g) ? g : g.components)));
    let tabNavHTML = '<div class="nav flex-column nav-pills" id="v-pills-tab" role="tablist" aria-orientation="vertical">';
    let tabContentHTML = '<div class="tab-content" id="v-pills-tabContent">';
    let active = 'active';

    if (Object.keys(packages).length > 0) {
        const activeClass = active ? 'show active' : '';
        tabNavHTML += `<button class="nav-link ${active}" id="v-pills-packages-tab" data-bs-toggle="pill" data-bs-target="#v-pills-packages" type="button" role="tab"><i class="fa-solid fa-layer-group me-2 text-warning"></i>Turnkey Stacks & Bundles</button>`;
        const pkgCards = Object.keys(packages).map((id) => buildPackageCardHtml(id, packages[id])).join('');
        tabContentHTML += `
            <div class="tab-pane fade ${activeClass}" id="v-pills-packages" role="tabpanel">
                <div class="d-flex flex-wrap justify-content-between align-items-center border-bottom pb-2 mb-3">
                    <div>
                        <h3 class="h5 mb-1"><i class="fa-solid fa-layer-group me-2 text-primary"></i>1-Click Turnkey Bundles & Stacks</h3>
                        <p class="text-muted small mb-0">Select an integrated, curated and verified bundle tailored for MSPs, enterprise workflows, or homelabs.</p>
                    </div>
                </div>
                <div class="row row-cols-1 row-cols-lg-2 row-cols-xl-3 g-3">${pkgCards}</div>
            </div>`;
        active = '';
    }

    Object.keys(groups).forEach((groupName) => {
        const groupInfo = groups[groupName];
        const isExclusive = Array.isArray(groupInfo) ? false : groupInfo.is_exclusive;
        const compList = Array.isArray(groupInfo) ? groupInfo : groupInfo.components;
        const tabId = `v-pills-${groupName.replace(/\s+/g, '-')}`;
        const activeClass = active ? 'show active' : '';
        const iconClass = getGroupIconClass(groupName);
        tabNavHTML += `<button class="nav-link ${active}" id="${tabId}-tab" data-bs-toggle="pill" data-bs-target="#${tabId}" type="button" role="tab"><i class="${iconClass} me-2"></i>${escapeHTML(groupName)}</button>`;
        const cards = compList
            .map((compId) => {
                const targetId = typeof compId === 'object' && compId ? compId.id : compId;
                const comp = wizardState.allSoftwareCache.find((c) => c.id === targetId);
                return comp ? createComponentCard(comp, groupName, isExclusive) : '';
            })
            .join('');
        tabContentHTML += `
            <div class="tab-pane fade ${activeClass}" id="${tabId}" role="tabpanel">
                <h3 class="h5 border-bottom pb-2 mb-3"><i class="${iconClass} me-2 text-primary"></i>${escapeHTML(groupName)}</h3>
                <div class="row row-cols-1 row-cols-lg-2 row-cols-xl-3 g-3">${cards}</div>
            </div>`;
        active = '';
    });

    const standaloneCards = wizardState.allSoftwareCache
        .filter((c) => !allGrouped.has(c.id))
        .map((c) => createComponentCard(c, 'standalone', false))
        .join('');
    if (standaloneCards) {
        const activeClass = active ? 'show active' : '';
        tabNavHTML += `<button class="nav-link ${active}" id="v-pills-standalone-tab" data-bs-toggle="pill" data-bs-target="#v-pills-standalone" type="button" role="tab"><i class="fa-solid fa-box-open me-2"></i>Standalone</button>`;
        tabContentHTML += `
            <div class="tab-pane fade ${activeClass}" id="v-pills-standalone" role="tabpanel">
                <h3 class="h5 border-bottom pb-2 mb-3"><i class="fa-solid fa-box-open me-2 text-primary"></i>Standalone Applications</h3>
                <div class="row row-cols-1 row-cols-lg-2 row-cols-xl-3 g-3">${standaloneCards}</div>
            </div>`;
    }

    return { tabNavHTML: `${tabNavHTML}</div>`, tabContentHTML: `${tabContentHTML}</div>` };
}

export function buildNixosPaneHtml(kind) {
    const isPkg = kind === 'packages';
    const pfx = isPkg ? 'nixpkg' : 'nixsvc';
    const heading = isPkg
        ? '<i class="fa-solid fa-cubes me-2 text-info"></i>Nixpkgs Library (100,000+ Packages)'
        : '<i class="fa-solid fa-snowflake me-2 text-info"></i>NixOS Services Library (options.json)';
    const subline = isPkg
        ? 'Search 130,000+ reproducible Nixpkgs packages installed via <code>environment.systemPackages</code>.'
        : 'Search declarative NixOS <code>services.*</code> system modules configured in <code>njordnix-apps.nix</code>.';
    const placeholder = isPkg
        ? 'Search 130,000+ pkgs (e.g. ripgrep, htop, ffmpeg)...'
        : 'Search services.* (e.g. caddy, postgresql, forgejo)...';
    const syncControls = isPkg
        ? '<span class="badge bg-info-subtle text-info">packages.json (SQLite FTS5)</span>'
        : `<select id="${pfx}-channel-select" class="form-select form-select-sm" style="width: auto;" aria-label="NixOS Channel">
                <option value="nixos-25.11" selected>nixos-25.11</option>
                <option value="nixos-24.11">nixos-24.11</option>
                <option value="nixos-unstable">nixos-unstable</option>
           </select>
           <button type="button" id="${pfx}-sync-btn" class="btn btn-outline-info btn-sm text-nowrap">
               <i class="fa-solid fa-rotate me-1"></i>Sync Upstream Catalog
           </button>`;

    return `
        <div class="d-flex flex-wrap justify-content-between align-items-center border-bottom pb-2 mb-3 gap-2">
            <div><h3 class="h5 mb-1">${heading}</h3><p class="text-muted small mb-0" id="${pfx}-status-line">${subline}</p></div>
            <div class="d-flex align-items-center gap-2">${syncControls}</div>
        </div>
        <div class="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-3">
            <input type="text" class="form-control form-control-sm" id="${pfx}-search" style="max-width: 320px;" placeholder="${placeholder}" autocomplete="off">
            <div class="d-flex flex-wrap align-items-center gap-2">
                <select id="${pfx}-category" class="form-select form-select-sm" style="max-width: 200px;" aria-label="NixOS Category"><option value="all">All Categories</option></select>
                <div class="form-check form-check-inline mb-0 small"><input class="form-check-input" type="checkbox" id="${pfx}-flag-toggle"><label class="form-check-label" for="${pfx}-flag-toggle">${isPkg ? 'FOSS licenses only' : 'System services'}</label></div>
                ${!isPkg ? `<div class="form-check form-check-inline mb-0 small"><input class="form-check-input" type="checkbox" id="${pfx}-verified-toggle"><label class="form-check-label" for="${pfx}-verified-toggle">Verified only</label></div>` : ''}
            </div>
        </div>
        <div class="card p-2 mb-3"><div class="d-flex flex-wrap justify-content-between align-items-center gap-2 small">
            <span id="${pfx}-summary" class="fw-semibold">Loading catalog...</span>
            <div class="d-flex align-items-center gap-2">
                <button type="button" id="${pfx}-prev-btn" class="btn btn-outline-info btn-sm">Prev</button>
                <span id="${pfx}-page-info" class="px-1">Page 1 / 1</span>
                <button type="button" id="${pfx}-next-btn" class="btn btn-outline-info btn-sm">Next</button>
                <button type="button" id="${pfx}-clear-btn" class="btn btn-outline-danger btn-sm">Clear Selected</button>
            </div>
        </div></div>
        <div id="${pfx}-grid" class="row row-cols-1 row-cols-lg-2 row-cols-xl-3 g-3"></div>`;
}
