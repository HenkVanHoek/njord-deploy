// src/editor_app/static/js/editor/modals_groups_packages.js
/* global bootstrap */
// Create Component, Manage Groups, Manage Packages, and Auth Hash Generator modals.

import { editorState, fetchJson, refreshSyncStatusBadge, showAlert } from './state.js';

export function setupCreateComponentModal(callbacks) {
    const createBtn = document.getElementById('create-new-btn');
    const modalElement = document.getElementById('create-component-modal');
    const form = document.getElementById('create-component-form');
    if (!createBtn || !modalElement || !form) return;

    const modal = new bootstrap.Modal(modalElement);
    const compIdInput = document.getElementById('new-component-id-input');
    const compNameInput = document.getElementById('new-component-name');

    createBtn.addEventListener('click', () => {
        form.reset();
        modal.show();
    });

    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        const componentId = compIdInput.value.trim();
        const componentName = compNameInput.value.trim();
        if (!/^[a-z0-9-]+$/.test(componentId)) {
            showAlert('Invalid ID. Use only lowercase letters, numbers, and hyphens.', 'warning');
            compIdInput.classList.add('is-invalid');
            return;
        }
        compIdInput.classList.remove('is-invalid');
        if (!componentName) {
            showAlert('Component Name is required.', 'warning');
            return;
        }
        try {
            await fetchJson('/api/components', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ id: componentId, meta: { name: componentName } }),
            });
            showAlert(`Component '${componentName}' created successfully!`, 'success');
            modal.hide();
            await callbacks.loadComponents();
            await callbacks.loadComponentDetails(componentId, false);
            await refreshSyncStatusBadge();
        } catch (error) {
            showAlert(`Error creating component: ${error.message}`, 'danger');
        }
    });
}

function buildGroupListItem(group) {
    const isUsed = group.components.length > 0;
    const listItem = document.createElement('li');
    listItem.className = 'list-group-item d-flex justify-content-between align-items-center';

    const textDiv = document.createElement('div');
    textDiv.className = 'flex-grow-1 me-2';
    const nameSpan = document.createElement('span');
    nameSpan.className = 'group-name-display';
    nameSpan.textContent = group.name;
    const nameInput = document.createElement('input');
    nameInput.type = 'text';
    nameInput.className = 'form-control d-none group-name-input';
    nameInput.value = group.name;
    textDiv.append(nameSpan, nameInput);

    const btnDiv = document.createElement('div');
    const mkBtn = (cls, action, iconCls) => {
        const b = document.createElement('button');
        b.className = cls;
        b.dataset.action = action;
        const ic = document.createElement('i');
        ic.className = iconCls;
        b.appendChild(ic);
        return b;
    };
    const editBtn = mkBtn('btn btn-sm btn-outline-primary me-1', 'edit', 'bi bi-pencil');
    const saveBtn = mkBtn('btn btn-sm btn-outline-success d-none me-1', 'save', 'bi bi-check-lg');
    const deleteBtn = mkBtn('btn btn-sm btn-outline-danger', 'delete', 'bi bi-trash');
    deleteBtn.dataset.groupId = group.id;
    if (isUsed) {
        deleteBtn.disabled = true;
        deleteBtn.title = 'Cannot delete a group containing components';
    }
    btnDiv.append(editBtn, saveBtn, deleteBtn);
    listItem.append(textDiv, btnDiv);
    return listItem;
}

export function setupManageGroupsModal(callbacks) {
    const manageBtn = document.getElementById('manage-groups-btn');
    const modalElement = document.getElementById('manage-groups-modal');
    const groupsList = document.getElementById('manage-groups-list');
    if (!manageBtn || !modalElement || !groupsList) return;

    const modal = new bootstrap.Modal(modalElement);
    manageBtn.addEventListener('click', () => {
        groupsList.innerHTML = '';
        if (!editorState.componentData?.groups) return;
        editorState.componentData.groups.forEach((g) => groupsList.appendChild(buildGroupListItem(g)));
        modal.show();
    });

    groupsList.addEventListener('click', async (e) => {
        const button = e.target.closest('button');
        if (!button) return;
        const action = button.dataset.action;
        const li = button.closest('li');
        const display = li.querySelector('.group-name-display');
        const input = li.querySelector('.group-name-input');
        const editBtn = li.querySelector('[data-action="edit"]');
        const saveBtn = li.querySelector('[data-action="save"]');
        const groupId = li.querySelector('[data-action="delete"]').dataset.groupId;

        if (action === 'edit') {
            display.classList.add('d-none');
            input.classList.remove('d-none');
            editBtn.classList.add('d-none');
            saveBtn.classList.remove('d-none');
            input.focus();
        } else if (action === 'save') {
            const newName = input.value.trim();
            if (newName && newName !== display.textContent) {
                try {
                    await fetchJson(`/api/groups/${groupId}/rename`, {
                        method: 'PUT',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ name: newName }),
                    });
                    showAlert(`Group renamed to '${newName}'!`, 'success');
                    modal.hide();
                    await callbacks.loadComponents();
                    await refreshSyncStatusBadge();
                } catch (error) {
                    showAlert(`Error renaming group: ${error.message}`, 'danger');
                }
            } else {
                display.classList.remove('d-none');
                input.classList.add('d-none');
                editBtn.classList.remove('d-none');
                saveBtn.classList.add('d-none');
            }
        } else if (action === 'delete' && !button.disabled) {
            if (!confirm(`Are you sure you want to delete group '${groupId}'?`)) return;
            try {
                await fetchJson(`/api/groups/${groupId}`, { method: 'DELETE' });
                showAlert(`Group '${groupId}' deleted!`, 'success');
                modal.hide();
                await callbacks.loadComponents();
                await refreshSyncStatusBadge();
            } catch (error) {
                showAlert(`Error deleting group: ${error.message}`, 'danger');
            }
        }
    });
}

function buildPackageCard(id, pkg, onUpdate, onDelete) {
    const div = document.createElement('div');
    div.className = 'card mb-2 p-2';
    const topDiv = document.createElement('div');
    topDiv.className = 'd-flex justify-content-between';
    const strongId = document.createElement('strong');
    strongId.textContent = id;
    const delBtn = document.createElement('button');
    delBtn.className = 'btn btn-sm btn-outline-danger';
    delBtn.textContent = 'Delete';
    delBtn.addEventListener('click', () => onDelete(id));
    topDiv.append(strongId, delBtn);

    const botDiv = document.createElement('div');
    botDiv.className = 'mt-2';
    const nameInp = document.createElement('input');
    nameInp.type = 'text';
    nameInp.className = 'form-control form-control-sm mb-1';
    nameInp.value = pkg.name;
    nameInp.addEventListener('change', (e) => onUpdate(id, { name: e.target.value }));
    const descText = document.createElement('textarea');
    descText.className = 'form-control form-control-sm';
    descText.placeholder = 'Description';
    descText.textContent = pkg.description || '';
    descText.addEventListener('change', (e) => onUpdate(id, { description: e.target.value }));
    botDiv.append(nameInp, descText);

    div.append(topDiv, botDiv);
    return div;
}

export function setupManagePackagesModal(callbacks) {
    const manageBtn = document.getElementById('manage-packages-btn');
    const modalElement = document.getElementById('manage-packages-modal');
    if (!manageBtn || !modalElement) return;

    const modal = new bootstrap.Modal(modalElement);
    const listContainer = document.getElementById('manage-packages-list');
    const newPkgIdInput = document.getElementById('new-pkg-id');
    const newPkgNameInput = document.getElementById('new-pkg-name');
    const createPkgSubmitBtn = document.getElementById('create-pkg-submit');

    const updatePackage = async (id, data) => {
        await fetchJson(`/api/packages/${id}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data),
        });
        showAlert('Package updated');
        await refreshSyncStatusBadge();
    };

    const deletePackage = async (id) => {
        if (!confirm('Delete package?')) return;
        try {
            await fetchJson(`/api/packages/${id}`, { method: 'DELETE' });
            await renderPackagesList();
            await callbacks.loadComponents();
            showAlert('Package deleted');
            await refreshSyncStatusBadge();
        } catch (e) {
            showAlert(e.message, 'danger');
        }
    };

    const renderPackagesList = async () => {
        const packages = await fetchJson('/api/packages');
        if (!listContainer) return;
        listContainer.innerHTML = '';
        Object.entries(packages).forEach(([id, pkg]) => {
            listContainer.appendChild(buildPackageCard(id, pkg, updatePackage, deletePackage));
        });
    };

    window.updatePackage = updatePackage;
    window.deletePackage = deletePackage;

    manageBtn.addEventListener('click', async () => {
        await renderPackagesList();
        modal.show();
    });

    if (createPkgSubmitBtn && newPkgIdInput && newPkgNameInput) {
        createPkgSubmitBtn.addEventListener('click', async () => {
            const pkgId = newPkgIdInput.value.trim();
            const pkgName = newPkgNameInput.value.trim();
            if (!pkgId || !/^[a-z0-9-]+$/.test(pkgId)) {
                showAlert('Invalid ID string.', 'warning');
                newPkgIdInput.classList.add('is-invalid');
                return;
            }
            newPkgIdInput.classList.remove('is-invalid');
            if (!pkgName) {
                showAlert('Package Display Name is required.', 'warning');
                newPkgNameInput.classList.add('is-invalid');
                return;
            }
            newPkgNameInput.classList.remove('is-invalid');
            try {
                await fetchJson(`/api/packages/${pkgId}`, {
                    method: 'PUT',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ name: pkgName }),
                });
                showAlert(`Package '${pkgName}' created!`, 'success');
                newPkgIdInput.value = '';
                newPkgNameInput.value = '';
                await renderPackagesList();
                await callbacks.loadComponents();
                await refreshSyncStatusBadge();
            } catch (error) {
                showAlert(`Error creating package: ${error.message}`, 'danger');
            }
        });
    }
}

export function setupHashGenerator() {
    const modalEl = document.getElementById('hashGeneratorModal');
    const generateHashBtn = document.getElementById('generate-hash-btn');
    if (!modalEl || !generateHashBtn) return;

    const modal = new bootstrap.Modal(modalEl);
    const form = document.getElementById('hash-generator-form');
    const userInput = document.getElementById('hash-username');
    const passInput = document.getElementById('hash-password');
    const confirmInput = document.getElementById('hash-password-confirm');
    const matchFeedback = document.getElementById('password-match-feedback');
    const submitBtn = document.getElementById('generate-hash-submit-btn');
    const resultArea = document.getElementById('hash-result-area');
    const outputInput = document.getElementById('hash-output');
    const copyBtn = document.getElementById('copy-hash-btn');

    generateHashBtn.addEventListener('click', () => {
        form.reset();
        passInput.classList.remove('is-invalid');
        confirmInput.classList.remove('is-invalid');
        resultArea.style.display = 'none';
        modal.show();
    });

    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        const username = userInput.value.trim();
        const password = passInput.value;
        if (password !== confirmInput.value) {
            passInput.classList.add('is-invalid');
            confirmInput.classList.add('is-invalid');
            matchFeedback.style.display = 'block';
            showAlert('Passwords do not match.', 'danger');
            return;
        }
        passInput.classList.remove('is-invalid');
        confirmInput.classList.remove('is-invalid');
        matchFeedback.style.display = 'none';
        if (!username || !password) {
            showAlert('Username and Password cannot be empty.', 'danger');
            return;
        }
        submitBtn.disabled = true;
        submitBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span> Generating...';
        try {
            const response = await fetchJson('/api/generate_auth_hash', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ username, password }),
            });
            outputInput.value = response.hashed_user_string;
            resultArea.style.display = 'block';
            showAlert('Secure hash generated successfully!', 'success');
        } catch (error) {
            showAlert(`Error generating hash: ${error.message}`, 'danger');
            resultArea.style.display = 'none';
        } finally {
            submitBtn.disabled = false;
            submitBtn.innerHTML = 'Generate Hash';
        }
    });

    copyBtn.addEventListener('click', async () => {
        try {
            await navigator.clipboard.writeText(outputInput.value);
            showAlert('Hash string copied to clipboard!', 'success');
        } catch (_err) {
            outputInput.select();
            document.execCommand('copy');
            showAlert('Hash string copied (Legacy fallback)!', 'success');
        }
    });
}
