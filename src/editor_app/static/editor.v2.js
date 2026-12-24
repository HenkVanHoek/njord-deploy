// src/editor_app/static/editor.v2.js
// Thin ES module entrypoint for the NjordDeploy Component Editor.

import { setupAIComponentModal } from './js/editor/ai_generator_modal.js';
import { setupStatsModal } from './js/editor/ecosystem_stats.js';
import { setupGitSyncFeatures } from './js/editor/git_sync_modal.js';
import {
    setupCreateComponentModal,
    setupHashGenerator,
    setupManageGroupsModal,
    setupManagePackagesModal,
} from './js/editor/modals_groups_packages.js';
import { handleSaveChanges } from './js/editor/save_and_validation.js';
import {
    loadComponents,
    setupDirtyFormHandling,
    setupOnboardingGuide,
    setupResizableSidebar,
    setupSidebarCollapseActions,
    setupSortableGroups,
    setupThemeSelector,
} from './js/editor/sidebar_and_ui.js';
import {
    initUnsavedModal,
    refreshSyncStatusBadge,
    updateUiForDirtyState,
} from './js/editor/state.js';
import { loadComponentDetails } from './js/editor/workspace_render.js';

function bindPasswordVisibilityToggle() {
    document.addEventListener('click', (e) => {
        const target = e.target instanceof Element ? e.target : null;
        const btn = target ? target.closest('.toggle-password-btn') : null;
        if (!btn) return;
        e.preventDefault();
        const group = btn.closest('.input-group');
        const input = group ? group.querySelector('input') : null;
        if (!input) return;
        const isPassword = input.type === 'password';
        input.type = isPassword ? 'text' : 'password';
        const icon = btn.querySelector('i');
        if (icon) icon.className = isPassword ? 'fa-solid fa-eye-slash' : 'fa-solid fa-eye';
    });
}

document.addEventListener('DOMContentLoaded', async () => {
    initUnsavedModal();

    const callbacks = {
        loadComponents: () => loadComponents(callbacks),
        loadComponentDetails: (compId, force = false) =>
            loadComponentDetails(compId, force, callbacks),
        handleSaveChanges: (compId) => handleSaveChanges(compId, callbacks),
    };

    await callbacks.loadComponents();
    setupThemeSelector();
    setupResizableSidebar();
    setupSidebarCollapseActions();
    setupSortableGroups();
    setupCreateComponentModal(callbacks);
    setupAIComponentModal(callbacks);
    setupManageGroupsModal(callbacks);
    setupManagePackagesModal(callbacks);
    setupDirtyFormHandling(callbacks);
    setupHashGenerator();
    setupOnboardingGuide();
    setupStatsModal(callbacks);
    await setupGitSyncFeatures(callbacks);
    bindPasswordVisibilityToggle();
    updateUiForDirtyState();
    await refreshSyncStatusBadge();
});
