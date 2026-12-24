// src/editor_app/static/js/editor/sidebar_and_ui.js
/* global bootstrap, Sortable */
// Sidebar tree, drag-and-drop sorting, search/view switcher, theme sync, dirty-tab guard, and onboarding tour.

import {
    clearAllDirtyState,
    editorState,
    fetchJson,
    getEditorElements,
    refreshSyncStatusBadge,
    showAlert,
} from './state.js';

export function setupResizableSidebar() {
    const sidebar = document.getElementById('sidebar');
    const handle = document.getElementById('drag-handle');
    if (!sidebar || !handle) return;
    const savedWidth = localStorage.getItem('sidebarWidth');
    if (savedWidth) sidebar.style.width = `${savedWidth}px`;

    let isResizing = false;
    const onMouseMove = (e) => {
        if (!isResizing) return;
        const minW = parseInt(getComputedStyle(sidebar).minWidth, 10);
        const maxW = parseInt(getComputedStyle(sidebar).maxWidth, 10);
        const width = Math.min(maxW, Math.max(minW, e.clientX));
        sidebar.style.width = `${width}px`;
    };
    const onMouseUp = () => {
        isResizing = false;
        document.body.style.cursor = '';
        document.body.style.userSelect = '';
        localStorage.setItem('sidebarWidth', String(sidebar.offsetWidth));
        document.removeEventListener('mousemove', onMouseMove);
        document.removeEventListener('mouseup', onMouseUp);
    };
    handle.addEventListener('mousedown', () => {
        isResizing = true;
        document.body.style.cursor = 'col-resize';
        document.body.style.userSelect = 'none';
        document.addEventListener('mousemove', onMouseMove);
        document.addEventListener('mouseup', onMouseUp);
    });
}

export function setupSidebarCollapseActions() {
    const expandAllBtn = document.getElementById('expand-all-btn');
    const collapseAllBtn = document.getElementById('collapse-all-btn');
    if (!expandAllBtn || !collapseAllBtn) return;

    expandAllBtn.addEventListener('click', () => {
        document.querySelectorAll('.component-list-wrapper').forEach((w) => {
            bootstrap.Collapse.getOrCreateInstance(w)?.show();
        });
    });
    collapseAllBtn.addEventListener('click', () => {
        document.querySelectorAll('.component-list-wrapper').forEach((w) => {
            bootstrap.Collapse.getOrCreateInstance(w)?.hide();
        });
    });
}

export function setupThemeSelector() {
    const themeSelector = document.getElementById('theme-selector');
    const syncAllThemeControls = (themeName) => {
        if (themeSelector) themeSelector.value = themeName;
        const cmTheme =
            themeName === 'light' || themeName === 'high-contrast-light'
                ? 'default'
                : 'material-darker';
        editorState.codeEditor?.setOption('theme', cmTheme);
        editorState.configCodeEditor?.setOption('theme', cmTheme);
    };

    themeSelector?.addEventListener('change', (event) => {
        const newTheme = event.target.value;
        document.documentElement.setAttribute('data-theme', newTheme);
        localStorage.setItem('user-theme-preference', newTheme);
        document.dispatchEvent(new CustomEvent('themeChanged', { detail: { theme: newTheme } }));
    });
    document.addEventListener('themeChanged', (e) => {
        const themeName =
            (e.detail && e.detail.theme) ||
            document.documentElement.getAttribute('data-theme') ||
            'futuristic-dark';
        syncAllThemeControls(themeName);
    });
    syncAllThemeControls(document.documentElement.getAttribute('data-theme') || 'futuristic-dark');
}

export function setupDirtyFormHandling(callbacks) {
    const { editorTabs, discardChangesBtn } = getEditorElements();
    editorTabs.forEach((tab) => {
        tab.addEventListener('show.bs.tab', (event) => {
            if (editorState.dirtyTabs.size > 0) {
                event.preventDefault();
                editorState.nextTabTarget = event.target;
                editorState.unsavedChangesModal?.show();
            }
        });
    });

    document.getElementById('discard-and-continue-btn')?.addEventListener('click', () => {
        clearAllDirtyState();
        editorState.unsavedChangesModal?.hide();
        if (editorState.nextTabTarget) {
            new bootstrap.Tab(editorState.nextTabTarget).show();
            editorState.nextTabTarget = null;
        }
    });

    document.getElementById('save-and-continue-btn')?.addEventListener('click', async () => {
        const componentId = document.getElementById('comp-id').value;
        await callbacks.handleSaveChanges(componentId);
        editorState.unsavedChangesModal?.hide();
        if (editorState.dirtyTabs.size === 0 && editorState.nextTabTarget) {
            new bootstrap.Tab(editorState.nextTabTarget).show();
            editorState.nextTabTarget = null;
        }
    });

    discardChangesBtn?.addEventListener('click', async () => {
        const componentId = document.getElementById('comp-id').value;
        if (componentId) await callbacks.loadComponentDetails(componentId, true);
    });
}

export function setupOnboardingGuide() {
    const guideCheckbox = document.getElementById('hide-onboarding-checkbox');
    const showGuideLink = document.getElementById('show-onboarding-link');
    const detailedGuide = document.getElementById('welcome-detailed-guide');
    const minimalGuide = document.getElementById('welcome-minimal');
    if (!guideCheckbox || !showGuideLink || !detailedGuide || !minimalGuide) return;

    const startInteractiveTour = (e) => {
        if (e) e.preventDefault();
        localStorage.setItem('editor_tour_shown', 'true');
        if (!window.introJs) return;
        window.introJs().setOptions({
            steps: [
                { title: 'Welcome', intro: 'Welcome to the NjordDeploy Component Editor! Let us take a quick tour of the workspace.' },
                { element: document.getElementById('sidebar'), title: 'Sidebar Panel', intro: 'This panel contains all your configured components and software packages. Use the tabs above to toggle between Views.', position: 'right' },
                { element: document.getElementById('create-new-btn'), title: 'Create Component', intro: 'Click here to create a new component manually by entering its ID and Display Name.', position: 'bottom' },
                { element: document.getElementById('create-new-ai-btn'), title: 'Bootstrap with AI', intro: 'Click here to generate a component automatically using AI (Ollama, Gemini, OpenAI, HostYourAI)! Just provide a Git repository URL.', position: 'bottom' },
                { element: document.getElementById('git-sync-btn'), title: 'Git Sync Manager', intro: 'Check the synchronization status, pull updates from the repository, or upload your local changes.', position: 'bottom' },
                { element: document.getElementById('help-link'), title: 'Online Help', intro: 'Access the official online Wiki for in-depth documentation and design guidelines.', position: 'bottom' },
            ],
            showProgress: true,
            showBullets: false,
            disableInteraction: true,
        }).start();
    };

    const updateGuideVisibility = () => {
        const isHidden = localStorage.getItem('editor_hide_welcome_guide') === 'true';
        detailedGuide.classList.toggle('d-none', isHidden);
        minimalGuide.classList.toggle('d-none', !isHidden);
        guideCheckbox.checked = isHidden;
        if (!isHidden && localStorage.getItem('editor_tour_shown') !== 'true') {
            setTimeout(startInteractiveTour, 500);
        }
    };

    guideCheckbox.addEventListener('change', (e) => {
        if (e.target.checked) localStorage.setItem('editor_hide_welcome_guide', 'true');
        else localStorage.removeItem('editor_hide_welcome_guide');
        updateGuideVisibility();
    });
    showGuideLink.addEventListener('click', (e) => {
        e.preventDefault();
        localStorage.removeItem('editor_hide_welcome_guide');
        updateGuideVisibility();
    });
    ['start-tour-btn', 'start-tour-minimal-btn', 'nav-start-tour-btn'].forEach((id) => {
        document.getElementById(id)?.addEventListener('click', startInteractiveTour);
    });
    updateGuideVisibility();
}

export function setupSortableGroups() {
    const { componentList } = getEditorElements();
    if (typeof Sortable === 'undefined' || !componentList) return;
    new Sortable(componentList, {
        animation: 150,
        handle: '.group-drag-handle',
        onEnd: async () => {
            const newOrder = Array.from(componentList.querySelectorAll('.group-header')).map(
                (h) => h.dataset.groupId
            );
            try {
                await fetchJson('/api/groups/order', {
                    method: 'PUT',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(newOrder),
                });
                showAlert('Group order saved!');
                await refreshSyncStatusBadge();
            } catch (error) {
                showAlert(`Error saving group order: ${error.message}`, 'danger');
            }
        },
    });
}

function setupSortableComponents(callbacks) {
    if (typeof Sortable === 'undefined') return;
    document.querySelectorAll('.component-list-wrapper').forEach((wrapper) => {
        new Sortable(wrapper, {
            group: 'shared-components',
            animation: 150,
            ghostClass: 'sortable-ghost',
            onEnd: async (evt) => {
                const compId = evt.item.dataset.componentId;
                if (!compId) return;
                if (evt.from.dataset.groupId !== evt.to.dataset.groupId) {
                    try {
                        await fetchJson(`/api/components/${compId}/group`, {
                            method: 'PUT',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({ group: evt.to.dataset.groupId }),
                        });
                        showAlert(`Moved component to group '${evt.to.dataset.groupId}'`);
                    } catch (error) {
                        showAlert(`Failed to move component: ${error.message}`, 'danger');
                        await callbacks.loadComponents();
                        return;
                    }
                }
                const newOrder = Array.from(document.querySelectorAll('.component-list-item'))
                    .map((item) => item.dataset.componentId)
                    .filter(Boolean);
                try {
                    await fetchJson('/api/components/order', {
                        method: 'PUT',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify(newOrder),
                    });
                    await refreshSyncStatusBadge();
                } catch (error) {
                    showAlert(`Failed to save components order: ${error.message}`, 'danger');
                }
            },
        });
    });
}

function renderSection(id, name, isExclusive, components, createLinkFn) {
    const { componentList } = getEditorElements();
    const container = document.createElement('div');
    container.className = 'group-container mb-2';
    const collapseId = `collapse-${id.replace(/[^a-zA-Z0-9_-]/g, '-')}`;

    const header = document.createElement('a');
    header.className =
        'list-group-item list-group-item-secondary group-header d-flex justify-content-between align-items-center collapsed';
    header.href = `#${collapseId}`;
    header.dataset.bsToggle = 'collapse';
    header.dataset.groupId = id;
    header.setAttribute('role', 'button');
    header.setAttribute('aria-expanded', 'false');
    if (isExclusive) header.classList.add('group-header-exclusive');

    const leftDiv = document.createElement('div');
    leftDiv.className = 'd-flex align-items-center text-truncate';
    const dragHandle = document.createElement('i');
    dragHandle.className = 'fa-solid fa-grip-vertical group-drag-handle me-2 text-muted opacity-75';
    dragHandle.style.cursor = 'grab';
    const titleSpan = document.createElement('span');
    titleSpan.className = 'group-title text-truncate';
    titleSpan.textContent = name;
    leftDiv.append(dragHandle, titleSpan);

    const rightDiv = document.createElement('div');
    rightDiv.className = 'd-flex align-items-center flex-shrink-0 ms-2';
    const countBadge = document.createElement('span');
    countBadge.className = 'badge group-count-badge rounded-pill me-1 px-2';
    countBadge.style.fontSize = '0.7rem';
    countBadge.textContent = String(components.length);
    const chevron = document.createElement('i');
    chevron.className = 'bi bi-chevron-down';
    rightDiv.append(countBadge, chevron);
    header.append(leftDiv, rightDiv);

    const wrapper = document.createElement('div');
    wrapper.id = collapseId;
    wrapper.className = 'collapse component-list-wrapper';
    wrapper.dataset.groupId = id;
    if (components.length === 0) {
        const empty = document.createElement('div');
        empty.className = 'list-group-item small text-muted italic';
        empty.textContent = 'No components assigned';
        wrapper.appendChild(empty);
    } else {
        components.forEach((comp) => wrapper.appendChild(createLinkFn(comp)));
    }
    container.append(header, wrapper);
    componentList?.appendChild(container);
}

function renderPackagesView(createLinkFn) {
    if (!editorState.componentData?.packages) return;
    const members = {};
    Object.keys(editorState.componentData.packages).forEach((pkgId) => { members[pkgId] = []; });
    const allCompsMap = new Map();
    editorState.componentData.groups.forEach((group) => {
        group.components.forEach((comp) => {
            allCompsMap.set(comp.id, comp);
            if (comp.package_id && members[comp.package_id] && !members[comp.package_id].some((c) => c.id === comp.id)) {
                members[comp.package_id].push(comp);
            }
        });
    });
    Object.entries(editorState.componentData.packages).forEach(([pkgId, pkg]) => {
        if (Array.isArray(pkg?.components)) {
            pkg.components.forEach((cid) => {
                const comp = allCompsMap.get(cid);
                if (comp && !members[pkgId].some((c) => c.id === comp.id)) members[pkgId].push(comp);
            });
        }
        if (members[pkgId]?.length > 0) renderSection(`pkg-${pkgId}`, pkg.name, false, members[pkgId], createLinkFn);
    });
}

function ensureSidebarSearchAndTabs(callbacks) {
    if (!window.currentView) window.currentView = 'groups';
    const sidebarControls = document.getElementById('sidebar-controls');
    if (sidebarControls && !document.getElementById('component-search')) {
        const wrapper = document.createElement('div');
        const box = document.createElement('input');
        box.type = 'text';
        box.id = 'component-search';
        box.className = 'form-control';
        box.placeholder = 'Search components...';
        wrapper.appendChild(box);
        sidebarControls.appendChild(wrapper);
        box.addEventListener('input', (e) => {
            const term = e.target.value.toLowerCase();
            document.querySelectorAll('.group-container').forEach((container) => {
                const headerText = container.querySelector('.group-header').dataset.groupId.toLowerCase();
                const itemsText = Array.from(container.querySelectorAll('.component-list-item'))
                    .map((i) => i.textContent.toLowerCase())
                    .join(' ');
                container.style.display = headerText.includes(term) || itemsText.includes(term) ? '' : 'none';
            });
        });
    }
    const viewTabs = document.getElementById('view-tabs');
    if (viewTabs && !viewTabs.dataset.init) {
        viewTabs.dataset.init = 'true';
        viewTabs.addEventListener('click', async (e) => {
            const btn = e.target.closest('button');
            if (!btn) return;
            viewTabs.querySelectorAll('.nav-link').forEach((tab) => tab.classList.remove('active'));
            btn.classList.add('active');
            window.currentView = btn.dataset.view;
            await callbacks.loadComponents();
        });
    }
}

export async function loadComponents(callbacks) {
    const { componentList } = getEditorElements();
    try {
        const [rawData, groupRules, packagesData] = await Promise.all([
            fetchJson('/api/components'),
            fetchJson('/api/groups').catch(() => ({})),
            fetchJson('/api/packages').catch(() => ({})),
        ]);
        const groupsMap = new Map();
        const packagesMap = new Map();
        Object.entries(packagesData).forEach(([pkgId, pkg]) => {
            packagesMap.set(pkgId, { id: pkgId, name: pkg.name || pkgId, components: pkg.components });
        });
        Object.entries(rawData).forEach(([compId, comp]) => {
            if (!comp || typeof comp !== 'object') throw new Error(`Data corruption: Entry for '${compId}' is null.`);
            comp.id = compId;
            const gId = comp.group || 'general';
            const pId = comp.package_id || 'general-stack';
            if (!groupsMap.has(gId)) {
                const name = groupRules[gId]?.name || gId.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
                groupsMap.set(gId, { id: gId, name, is_exclusive: Boolean(groupRules[gId]?.is_exclusive), components: [] });
            }
            groupsMap.get(gId).components.push(comp);
            if (!packagesMap.has(pId)) packagesMap.set(pId, { id: pId, name: pId });
        });

        const sortedGroups = Array.from(groupsMap.values()).sort((a, b) =>
            a.name.localeCompare(b.name, undefined, { sensitivity: 'base' })
        );
        sortedGroups.forEach((g) => {
            g.components.sort((a, b) => (a.name || a.id).localeCompare(b.name || b.id, undefined, { sensitivity: 'base' }));
        });
        editorState.componentData = { groups: sortedGroups, packages: Object.fromEntries(packagesMap) };

        const setCount = (id, n) => { const el = document.getElementById(id); if (el) el.textContent = `(${n})`; };
        setCount('components-header-count', Object.keys(rawData).length);
        setCount('groups-tab-count', groupsMap.size);
        setCount('packages-tab-count', Object.keys(packagesData).length);

        ensureSidebarSearchAndTabs(callbacks);
        if (componentList) componentList.innerHTML = '';

        const createLink = (comp) => {
            const link = document.createElement('a');
            link.href = '#';
            link.className = 'list-group-item list-group-item-action component-list-item d-flex align-items-center';
            const icon = document.createElement('i');
            icon.className = 'bi bi-hdd-network me-2 text-info opacity-75';
            icon.style.fontSize = '0.75rem';
            const span = document.createElement('span');
            span.className = 'text-truncate';
            span.textContent = comp.name || comp.id;
            link.append(icon, span);
            link.dataset.componentId = comp.id;
            link.addEventListener('click', async (e) => {
                e.preventDefault();
                await callbacks.loadComponentDetails(comp.id, false);
            });
            return link;
        };

        if (window.currentView === 'groups') {
            sortedGroups.forEach((g) => renderSection(g.id, g.name, g.is_exclusive, g.components, createLink));
        } else {
            renderPackagesView(createLink);
        }
        setupSortableComponents(callbacks);
    } catch (error) {
        console.error('Error loading components:', error);
        if (componentList) {
            componentList.innerHTML = '';
            const errLi = document.createElement('li');
            errLi.className = 'list-group-item list-group-item-danger';
            errLi.textContent = 'Error loading components.';
            componentList.appendChild(errLi);
        }
    }
}
