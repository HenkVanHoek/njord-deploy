// src/editor_app/static/js/editor/git_sync_modal.js
/* global bootstrap, CodeMirror */
// Git Sync modal, CodeMirror MergeView diff viewer, permission checks, and upload actions.

import { fetchJson, refreshSyncStatusBadge, showAlert } from './state.js';

function renderMetadataDiff(diffMetaComparison, localMeta, remoteMeta, differingFiles) {
    if (!diffMetaComparison) return;
    const keys = new Set([...Object.keys(localMeta || {}), ...Object.keys(remoteMeta || {})]);
    let rowsHtml = '';
    keys.forEach((key) => {
        const valLoc = localMeta ? localMeta[key] : undefined;
        const valRem = remoteMeta ? remoteMeta[key] : undefined;
        const strLoc = typeof valLoc === 'object' ? JSON.stringify(valLoc) : String(valLoc || '');
        const strRem = typeof valRem === 'object' ? JSON.stringify(valRem) : String(valRem || '');
        if (strLoc !== strRem) {
            rowsHtml += `<tr><td><strong>${key}</strong></td><td class="text-danger">${strLoc || '<em>None</em>'}</td><td class="text-success">${strRem || '<em>None</em>'}</td></tr>`;
        }
    });

    if (rowsHtml) {
        diffMetaComparison.innerHTML = `
            <div class="card mb-3">
                <div class="card-header bg-light py-1"><strong>Metadata Differences</strong></div>
                <table class="table table-sm table-bordered mb-0 small">
                    <thead><tr><th>Field</th><th>Local</th><th>Remote (Git)</th></tr></thead>
                    <tbody>${rowsHtml}</tbody>
                </table>
            </div>`;
    } else if (differingFiles && differingFiles.length > 0) {
        diffMetaComparison.innerHTML = '<div class="alert alert-warning small py-1 mb-3">Metadata is identical. Only template differs.</div>';
    } else {
        diffMetaComparison.innerHTML = '<div class="alert alert-success small py-1 mb-3">Metadata and templates are fully synchronized!</div>';
    }
}

function renderFilesDiff(diffMetaComparison, diffViewContainer, differingFiles) {
    let fileAlert = document.getElementById('diff-files-list-alert');
    if (!fileAlert) {
        fileAlert = document.createElement('div');
        fileAlert.id = 'diff-files-list-alert';
        diffMetaComparison.parentNode.insertBefore(fileAlert, diffViewContainer);
    }
    fileAlert.innerHTML = '';
    if (differingFiles && differingFiles.length > 0) {
        fileAlert.className = 'alert alert-warning small py-2 mb-2';
        const fileList = differingFiles.map((f) => `<li><code>${f}</code></li>`).join('');
        fileAlert.innerHTML = `<i class="bi bi-exclamation-triangle-fill"></i> <strong>Verschillen gedetecteerd in de bestanden:</strong><ul class="mb-0 mt-1">${fileList}</ul>`;
    } else {
        fileAlert.className = 'd-none';
    }
}

function updateBtnTooltip(el, titleText, isWritable) {
    if (!el) return;
    if (typeof bootstrap !== 'undefined' && bootstrap.Tooltip) {
        bootstrap.Tooltip.getInstance(el)?.dispose();
    }
    el.setAttribute('title', titleText);
    el.removeAttribute('data-bs-original-title');
    if (isWritable) {
        el.classList.remove('disabled');
        el.removeAttribute('style');
        el.disabled = false;
    } else {
        el.classList.add('disabled');
        el.style.pointerEvents = 'none';
        el.style.opacity = '0.5';
        el.disabled = true;
    }
    if (typeof bootstrap !== 'undefined' && bootstrap.Tooltip) new bootstrap.Tooltip(el);
}

async function checkGitPermissions(uploadButtons) {
    const applyAll = (msg, writable) => uploadButtons.forEach((btn) => updateBtnTooltip(btn, msg, writable));
    try {
        const data = await fetchJson('/api/git/check_permission');
        if (data.has_write_access) {
            updateBtnTooltip(uploadButtons[0], 'Upload active component to repository', true);
            updateBtnTooltip(uploadButtons[1], 'Upload active component to repository', true);
            updateBtnTooltip(uploadButtons[2], 'Upload all local components to repository', true);
        } else {
            const msg = data.details ? `Read-only: ${data.details}` : 'Read-only: No write permissions for this repository.';
            applyAll(msg, false);
        }
    } catch (err) {
        console.error('Failed to check git write permissions:', err);
        applyAll(`Read-only: Permission check failed (${err.message || 'Network error'})`, false);
    }
}

function bindGitUploadButtons(gitSyncModal) {
    const gitUploadBtn = document.getElementById('git-upload-btn');
    const gitUploadSidebarBtn = document.getElementById('git-upload-sidebar-btn');
    const gitUploadAllBtn = document.getElementById('git-upload-all-btn');

    const handleUploadAction = async (e) => {
        if (e) e.preventDefault();
        const compId = document.getElementById('comp-id')?.value;
        if (!compId) {
            showAlert('Please select a component first.', 'warning');
            return;
        }
        const origNav = gitUploadBtn ? gitUploadBtn.innerHTML : '';
        const origSide = gitUploadSidebarBtn ? gitUploadSidebarBtn.innerHTML : '';
        if (gitUploadBtn) {
            gitUploadBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Uploading...';
            gitUploadBtn.style.pointerEvents = 'none';
        }
        if (gitUploadSidebarBtn) {
            gitUploadSidebarBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Uploading...';
            gitUploadSidebarBtn.disabled = true;
        }
        try {
            const response = await fetch(`/api/git/upload/${compId}`, { method: 'POST', credentials: 'same-origin' });
            const resJson = await response.json();
            if (response.ok) {
                showAlert(resJson.message || `Component ${compId} successfully uploaded!`, 'success');
                await refreshSyncStatusBadge(false);
            } else {
                showAlert(resJson.error || 'Upload failed.', 'danger');
            }
        } catch (err) {
            showAlert(`Upload failed: ${err.message}`, 'danger');
        } finally {
            if (gitUploadBtn) { gitUploadBtn.innerHTML = origNav; gitUploadBtn.style.pointerEvents = ''; }
            if (gitUploadSidebarBtn) { gitUploadSidebarBtn.innerHTML = origSide; gitUploadSidebarBtn.disabled = false; }
        }
    };

    gitUploadBtn?.addEventListener('click', handleUploadAction);
    gitUploadSidebarBtn?.addEventListener('click', handleUploadAction);
    gitUploadAllBtn?.addEventListener('click', async (e) => {
        e.preventDefault();
        if (!confirm('Are you sure you want to upload all local components and metadata to the remote repository?')) return;
        const origHtml = gitUploadAllBtn.innerHTML;
        gitUploadAllBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Uploading all...';
        gitUploadAllBtn.disabled = true;
        try {
            const response = await fetch('/api/git/upload_all', { method: 'POST', credentials: 'same-origin' });
            const resJson = await response.json();
            if (response.ok) {
                showAlert(resJson.message || 'All components successfully uploaded!', 'success');
                gitSyncModal?.hide();
                await refreshSyncStatusBadge(false);
            } else {
                showAlert(resJson.error || 'Bulk upload failed.', 'danger');
            }
        } catch (err) {
            showAlert(`Bulk upload failed: ${err.message}`, 'danger');
        } finally {
            gitUploadAllBtn.innerHTML = origHtml;
            gitUploadAllBtn.disabled = false;
        }
    });

    return [gitUploadBtn, gitUploadSidebarBtn, gitUploadAllBtn];
}

function renderSyncStatusRows(gitSyncList, gitSyncAllBtn, statusData, onShowDiff) {
    if (!gitSyncList) return;
    gitSyncList.innerHTML = '';
    const components = statusData.components || {};
    const keys = Object.keys(components);
    if (keys.length === 0) {
        gitSyncList.innerHTML = '<tr><td colspan="3" class="text-center py-3">No components found.</td></tr>';
        if (gitSyncAllBtn) gitSyncAllBtn.disabled = true;
        return;
    }

    const styles = {
        synced: ['bg-success', 'Synced', false],
        modified: ['bg-warning text-dark', 'Modified', true],
        remote_only: ['bg-info text-dark', 'New in Repo', true],
        local_only: ['bg-secondary', 'Local Only', false],
    };
    let canSyncAll = false;
    keys.forEach((compId) => {
        const status = components[compId];
        const [badgeCls, statusText, syncable] = styles[status] || ['bg-secondary', status, false];
        if (syncable) canSyncAll = true;
        const tr = document.createElement('tr');
        const tdId = document.createElement('td');
        tdId.textContent = compId;
        const tdStatus = document.createElement('td');
        const badge = document.createElement('span');
        badge.className = `badge ${badgeCls}`;
        badge.textContent = statusText;
        tdStatus.appendChild(badge);
        const tdActions = document.createElement('td');
        tdActions.className = 'text-end';
        if (syncable) {
            const diffBtn = document.createElement('button');
            diffBtn.className = 'btn btn-xs btn-outline-primary me-1 py-0 px-2';
            diffBtn.textContent = 'Diff & Sync';
            diffBtn.addEventListener('click', () => onShowDiff(compId));
            tdActions.appendChild(diffBtn);
        }
        tr.append(tdId, tdStatus, tdActions);
        gitSyncList.appendChild(tr);
    });
    if (gitSyncAllBtn) gitSyncAllBtn.disabled = !canSyncAll;
}

async function showDiffModalForComponent(compId, diffEls, gitDiffModal) {
    if (!diffEls.viewContainer) return;
    diffEls.viewContainer.innerHTML = '<div class="text-center text-muted p-5"><span class="spinner-border spinner-border-sm me-1"></span>Loading diff...</div>';
    if (diffEls.metaComparison) diffEls.metaComparison.innerHTML = '';
    gitDiffModal?.show();
    try {
        const diffData = await fetchJson(`/api/sync/diff/${compId}`);
        renderMetadataDiff(diffEls.metaComparison, diffData.local_meta, diffData.remote_meta, diffData.differing_files || []);
        renderFilesDiff(diffEls.metaComparison, diffEls.viewContainer, diffData.differing_files || []);
        setTimeout(() => {
            diffEls.viewContainer.innerHTML = '';
            const mv = CodeMirror.MergeView(diffEls.viewContainer, {
                value: diffData.local_template || '',
                origLeft: null,
                orig: diffData.remote_template || '',
                lineNumbers: true,
                mode: 'yaml',
                theme: 'material-darker',
                readOnly: true,
                revertButtons: false,
                connect: 'align',
                collapseIdentical: false,
            });
            if (window.ResizeObserver) {
                const ro = new ResizeObserver(() => {
                    mv.edit.refresh();
                    if (mv.right) mv.right.orig.refresh();
                });
                ro.observe(diffEls.viewContainer);
                diffEls.viewContainer.resizeObserver = ro;
            }
        }, 200);
    } catch (err) {
        diffEls.viewContainer.innerHTML = `<div class="alert alert-danger m-3">Error loading diff: ${err.message}</div>`;
    }
}

function bindGitSyncActionButtons(ctx, loadSyncStatus, callbacks) {
    ctx.diffSyncActionBtn?.addEventListener('click', async () => {
        if (!ctx.activeDiffCompId) return;
        const compId = ctx.activeDiffCompId;
        ctx.diffSyncActionBtn.disabled = true;
        ctx.diffSyncActionBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Syncing...';
        try {
            await fetchJson(`/api/sync/component/${compId}`, { method: 'POST' });
            showAlert(`Component ${compId} successfully synchronized!`, 'success');
            ctx.gitDiffModal?.hide();
            await callbacks.loadComponents();
            if (document.getElementById('comp-id')?.value === compId) await callbacks.loadComponentDetails(compId, true);
        } catch (err) {
            showAlert(`Sync failed: ${err.message}`, 'danger');
        } finally {
            ctx.diffSyncActionBtn.disabled = false;
            ctx.diffSyncActionBtn.innerHTML = '<i class="bi bi-cloud-arrow-down"></i> Sync This Component';
        }
    });

    ctx.gitFetchBtn?.addEventListener('click', async () => {
        ctx.gitFetchBtn.disabled = true;
        ctx.gitFetchBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Fetching...';
        try {
            await fetchJson('/api/sync/fetch', { method: 'POST' });
            showAlert('Successfully fetched latest templates from Git repository', 'success');
            await loadSyncStatus();
        } catch (err) {
            showAlert(`Failed to fetch from remote: ${err.message}`, 'danger');
        } finally {
            ctx.gitFetchBtn.disabled = false;
            ctx.gitFetchBtn.innerHTML = '<i class="bi bi-arrow-clockwise"></i> Fetch / Check Status';
        }
    });

    ctx.gitSyncAllBtn?.addEventListener('click', async () => {
        if (!confirm('Are you sure you want to synchronize all components from remote repository? Local-only components will be safely preserved.')) return;
        ctx.gitSyncAllBtn.disabled = true;
        ctx.gitSyncAllBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Syncing all...';
        try {
            await fetchJson('/api/sync/all', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ preserve_local: true, force: false }),
            });
            showAlert('All components successfully synchronized (local-only components safely preserved)!', 'success');
            ctx.gitSyncModal?.hide();
            await callbacks.loadComponents();
            const curId = document.getElementById('comp-id')?.value;
            if (curId) await callbacks.loadComponentDetails(curId, true);
        } catch (err) {
            showAlert(`Failed to sync all: ${err.message}`, 'danger');
        } finally {
            ctx.gitSyncAllBtn.disabled = false;
            ctx.gitSyncAllBtn.innerHTML = '<i class="bi bi-check-all"></i> Sync All to Local';
        }
    });
}

export async function setupGitSyncFeatures(callbacks) {
    const gitSyncModalEl = document.getElementById('git-sync-modal');
    const gitDiffModalEl = document.getElementById('git-diff-modal');
    const ctx = {
        gitSyncModal: gitSyncModalEl ? new bootstrap.Modal(gitSyncModalEl) : null,
        gitDiffModal: gitDiffModalEl ? new bootstrap.Modal(gitDiffModalEl) : null,
        gitFetchBtn: document.getElementById('git-fetch-btn'),
        gitSyncAllBtn: document.getElementById('git-sync-all-btn'),
        gitSyncList: document.getElementById('git-sync-list'),
        gitSyncInfoAlert: document.getElementById('git-sync-info-alert'),
        diffSyncActionBtn: document.getElementById('diff-sync-action-btn'),
        diffEls: {
            metaComparison: document.getElementById('diff-meta-comparison'),
            viewContainer: document.getElementById('diff-view-container'),
        },
        activeDiffCompId: null,
    };

    const showDiffForComponent = async (compId) => {
        ctx.activeDiffCompId = compId;
        await showDiffModalForComponent(compId, ctx.diffEls, ctx.gitDiffModal);
    };

    const loadSyncStatus = async () => {
        try {
            const statusData = await fetchJson('/api/sync/status');
            renderSyncStatusRows(ctx.gitSyncList, ctx.gitSyncAllBtn, statusData, async (compId) => {
                ctx.gitSyncModal?.hide();
                await showDiffForComponent(compId);
            });
            if (statusData.remote_fetched && ctx.gitSyncInfoAlert) {
                ctx.gitSyncInfoAlert.className = 'alert alert-info small py-2 mb-3';
                ctx.gitSyncInfoAlert.textContent = 'Remote cache loaded. Check status below.';
            }
            document.getElementById('git-sync-badge')?.classList.toggle('d-none', !statusData.global_metadata_out_of_sync);
            document.getElementById('git-global-warning-alert')?.classList.toggle('d-none', !statusData.global_metadata_out_of_sync);
        } catch (err) {
            showAlert(`Failed to load sync status: ${err.message}`, 'danger');
        }
    };

    bindGitSyncActionButtons(ctx, loadSyncStatus, callbacks);

    document.getElementById('git-sync-btn')?.addEventListener('click', async (e) => {
        e.preventDefault();
        ctx.gitSyncModal?.show();
        await loadSyncStatus();
    });
    document.getElementById('component-sync-btn')?.addEventListener('click', async () => {
        const compId = document.getElementById('comp-id')?.value;
        if (compId) await showDiffForComponent(compId);
    });

    const uploadButtons = bindGitUploadButtons(ctx.gitSyncModal);
    await checkGitPermissions(uploadButtons);
}
