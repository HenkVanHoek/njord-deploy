// src/configurator_app/static/js/wizard/engine_and_tour.js
/* global bootstrap */
// Topbar Container Engine switcher, First-Run Onboarding modal, Quick Start modal, and Intro.js tour.

async function refreshEngineStatus() {
    const topbarBadge = document.getElementById('topbar-engine-badge');
    const topbarName = document.getElementById('topbar-engine-name');
    const topbarIcon = document.getElementById('topbar-engine-icon');
    try {
        const res = await fetch('/api/engine-status', { credentials: 'same-origin' });
        if (!res.ok) return;
        const data = await res.json();
        const isPodman = data.engine === 'podman';
        if (topbarName) topbarName.textContent = isPodman ? 'Podman' : 'Docker';
        if (topbarIcon) {
            topbarIcon.className = isPodman
                ? 'fa-solid fa-feather-pointed me-1'
                : 'fa-brands fa-docker me-1';
        }
        if (topbarBadge) {
            topbarBadge.className = isPodman
                ? 'badge bg-warning text-dark d-flex align-items-center me-1'
                : 'badge bg-primary text-white d-flex align-items-center me-1';
        }
    } catch (e) {
        console.warn('Could not refresh engine status:', e);
    }
}

function bindOnboardingSaveButton(onboardModalEl, radioPodman, repoPreset) {
    const saveBtn = document.getElementById('onboard-save-btn');
    saveBtn?.addEventListener('click', async () => {
        const chosenEngine = radioPodman && radioPodman.checked ? 'podman' : 'docker';
        const preset = repoPreset ? repoPreset.value : 'default';
        let repoUrl = 'HenkVanHoek/njord-deploy-components';
        let repoBranch = 'main';
        let repoToken = '';
        if (preset === 'local') {
            repoUrl = 'none';
        } else if (preset === 'custom') {
            repoUrl = document.getElementById('onboard-custom-url')?.value.trim() || '';
            repoBranch = document.getElementById('onboard-custom-branch')?.value.trim() || 'main';
            repoToken = document.getElementById('onboard-custom-token')?.value.trim() || '';
        }

        saveBtn.disabled = true;
        const origHtml = saveBtn.innerHTML;
        saveBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin me-1"></i> Saving...';
        try {
            await fetch('/api/settings', {
                method: 'POST',
                credentials: 'same-origin',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    mode: 'form',
                    settings: {
                        CONTAINER_ENGINE: chosenEngine,
                        COMPONENTS_REPO_URL: repoUrl,
                        COMPONENTS_REPO_BRANCH: repoBranch,
                        COMPONENTS_REPO_TOKEN: repoToken,
                    },
                }),
            });
            await fetch('/api/engine-switch', {
                method: 'POST',
                credentials: 'same-origin',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ engine: chosenEngine }),
            });
            await refreshEngineStatus();
            if (onboardModalEl) bootstrap.Modal.getInstance(onboardModalEl)?.hide();
        } catch (err) {
            alert('Failed to save settings: ' + err.message);
        } finally {
            saveBtn.disabled = false;
            saveBtn.innerHTML = origHtml;
        }
    });
}

function bindOnboardingRepoControls(onboardModalEl) {
    const radioDocker = document.getElementById('engine-radio-docker');
    const radioPodman = document.getElementById('engine-radio-podman');
    const cardDocker = document.getElementById('card-choice-docker');
    const cardPodman = document.getElementById('card-choice-podman');

    const updateCardSelection = () => {
        if (radioDocker && radioDocker.checked) {
            cardDocker?.classList.add('border-primary', 'bg-light');
            cardPodman?.classList.remove('border-primary', 'bg-light');
        } else if (radioPodman && radioPodman.checked) {
            cardPodman?.classList.add('border-primary', 'bg-light');
            cardDocker?.classList.remove('border-primary', 'bg-light');
        }
    };
    cardDocker?.addEventListener('click', () => { if (radioDocker) radioDocker.checked = true; updateCardSelection(); });
    cardPodman?.addEventListener('click', () => { if (radioPodman) radioPodman.checked = true; updateCardSelection(); });

    const repoPreset = document.getElementById('onboard-repo-preset');
    const customRepoGroup = document.getElementById('onboard-custom-repo-group');
    repoPreset?.addEventListener('change', () => {
        customRepoGroup?.classList.toggle('d-none', repoPreset.value !== 'custom');
    });

    const validateBtn = document.getElementById('onboard-validate-btn');
    const feedbackEl = document.getElementById('onboard-validation-feedback');
    validateBtn?.addEventListener('click', async () => {
        if (!feedbackEl) return;
        const url = document.getElementById('onboard-custom-url')?.value.trim() || '';
        const branch = document.getElementById('onboard-custom-branch')?.value.trim() || 'main';
        const token = document.getElementById('onboard-custom-token')?.value.trim() || '';
        if (!url) {
            feedbackEl.className = 'small mt-2 text-warning';
            feedbackEl.textContent = 'Please enter a repository URL.';
            return;
        }
        validateBtn.disabled = true;
        feedbackEl.className = 'small mt-2 text-info';
        feedbackEl.textContent = 'Testing connection...';
        try {
            const res = await fetch('/api/validate-repo', {
                method: 'POST',
                credentials: 'same-origin',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ url, branch, token }),
            });
            const data = await res.json();
            feedbackEl.className = res.ok && data.valid ? 'small mt-2 text-success' : 'small mt-2 text-danger';
            feedbackEl.textContent = res.ok && data.valid ? '✓ ' + data.message : '✗ ' + (data.message || 'Validation failed.');
        } catch (err) {
            feedbackEl.className = 'small mt-2 text-danger';
            feedbackEl.textContent = 'Error: ' + err.message;
        } finally {
            validateBtn.disabled = false;
        }
    });

    bindOnboardingSaveButton(onboardModalEl, radioPodman, repoPreset);
}

export function initEngineAndRepoManagement() {
    const openOnboardBtn = document.getElementById('btn-open-onboarding-modal');
    const onboardModalEl = document.getElementById('onboardingModal');

    document.querySelectorAll('.btn-switch-engine').forEach((btn) => {
        btn.addEventListener('click', async (e) => {
            const engine = e.currentTarget.getAttribute('data-engine');
            if (!engine) return;
            try {
                const res = await fetch('/api/engine-switch', {
                    method: 'POST',
                    credentials: 'same-origin',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ engine }),
                });
                const result = await res.json();
                if (res.ok) await refreshEngineStatus();
                else alert(result.error || 'Failed to switch engine.');
            } catch (err) {
                alert('Error switching container engine: ' + err.message);
            }
        });
    });

    if (openOnboardBtn && onboardModalEl) {
        openOnboardBtn.addEventListener('click', () => {
            bootstrap.Modal.getOrCreateInstance(onboardModalEl).show();
        });
    }

    bindOnboardingRepoControls(onboardModalEl);
    refreshEngineStatus();

    fetch('/api/first-run-status', { credentials: 'same-origin' })
        .then((res) => (res.ok ? res.json() : null))
        .then((data) => {
            if (data && data.first_run && onboardModalEl) {
                bootstrap.Modal.getOrCreateInstance(onboardModalEl).show();
            }
        })
        .catch((e) => console.warn('First run check failed:', e));
}

function buildTourSteps() {
    return [
        {
            title: 'Welcome to NjordDeploy',
            intro: 'Welcome to the <strong>NjordDeploy Deployment Wizard</strong>! This quick guided tour walks you through discovering devices, configuring stacks, and launching self-hosted services.',
        },
        {
            element: document.getElementById('prerequisites-banner-card'),
            title: 'Getting Started & Prerequisites',
            intro: 'Click this banner anytime to view target machine requirements, SSH setup hints, and direct links to get API keys for optional AI Failure Diagnosis & Generation.',
            position: 'bottom',
        },
        {
            element: document.getElementById('topbar-engine-badge') || document.getElementById('engineDropdown'),
            title: 'Active Container Engine',
            intro: 'NjordDeploy supports standard <strong>Docker CE</strong> and rootless <strong>Podman</strong>. Switch engines or configure your component template repository anytime.',
            position: 'bottom',
        },
        {
            element: document.getElementById('themeDropdown'),
            title: 'Themes & Accessibility',
            intro: 'Switch effortlessly between <strong>Futuristic Dark</strong>, <strong>Standard Light</strong>, and <strong>High-Contrast</strong> themes.',
            position: 'bottom',
        },
        {
            element: document.getElementById('discovery-methods-card'),
            title: 'Target Discovery Methods',
            intro: 'Select how to find your target machine: <strong>Auto-Detect</strong> via L2 ARP sweep, <strong>Manual CIDR</strong> subnet scan, <strong>Direct IP / Hostname / MAC</strong>, <strong>Tailscale mesh</strong>, or <strong>Proxmox LXC/VM</strong> provisioning.',
            position: 'top',
        },
        {
            element: document.getElementById('method-help-card'),
            title: 'Contextual Help & SSH Tip',
            intro: 'Get instant setup tips and 1-click <code>ssh-copy-id</code> snippets to authorize your SSH key on the target machine for secure, passwordless deployment.',
            position: 'top',
        },
        {
            element: document.getElementById('begin-scan-btn'),
            title: 'Start Discovery',
            intro: 'Click <strong>Begin Scan</strong> to find devices on your network, select your target single-board computer, and proceed to service selection.',
            position: 'top',
        },
        {
            element: document.getElementById('nav-backup-btn'),
            title: 'Backup & Disaster Recovery',
            intro: 'Create full archives of your stack configurations and volume data, or restore from previous backups directly from the navigation bar.',
            position: 'bottom',
        },
        {
            title: 'Ready to Deploy!',
            intro: "You're all set! Choose a discovery option and click <strong>Begin Scan</strong> to start deploying your self-hosted services.",
        },
    ];
}

export function initQuickStartAndTour() {
    const quickStartModalEl = document.getElementById('quickStartModal');
    const hideGuideCheckbox = document.getElementById('hide-quickstart-checkbox');
    const prereqCollapseEl = document.getElementById('prerequisitesCollapse');
    const prereqChevron = document.getElementById('prereq-chevron');

    if (prereqCollapseEl && prereqChevron) {
        prereqCollapseEl.addEventListener('show.bs.collapse', () => {
            prereqChevron.className = 'fa-solid fa-chevron-up text-primary transition-transform';
            localStorage.setItem('configurator_prerequisites_open', 'true');
        });
        prereqCollapseEl.addEventListener('hide.bs.collapse', () => {
            prereqChevron.className = 'fa-solid fa-chevron-down text-muted transition-transform';
            localStorage.setItem('configurator_prerequisites_open', 'false');
        });
        if (localStorage.getItem('configurator_prerequisites_open') === 'true') {
            bootstrap.Collapse.getOrCreateInstance(prereqCollapseEl, { toggle: false }).show();
        }
    }

    const startInteractiveTour = (e) => {
        if (e) e.preventDefault();
        localStorage.setItem('configurator_tour_shown', 'true');
        if (quickStartModalEl) bootstrap.Modal.getInstance(quickStartModalEl)?.hide();
        if (window.introJs) {
            window.introJs().setOptions({
                steps: buildTourSteps(),
                showProgress: true,
                showBullets: false,
                disableInteraction: false,
                nextLabel: 'Next &rarr;',
                prevLabel: '&larr; Back',
                doneLabel: 'Done',
            }).start();
        }
    };

    document.getElementById('nav-quick-start-btn')?.addEventListener('click', (e) => {
        e.preventDefault();
        if (quickStartModalEl) bootstrap.Modal.getOrCreateInstance(quickStartModalEl).show();
    });
    document.getElementById('nav-start-tour-btn')?.addEventListener('click', startInteractiveTour);
    document.getElementById('quickstart-tour-btn')?.addEventListener('click', startInteractiveTour);

    if (hideGuideCheckbox) {
        hideGuideCheckbox.checked = localStorage.getItem('configurator_hide_quickstart_guide') === 'true';
        hideGuideCheckbox.addEventListener('change', (e) => {
            if (e.target && e.target.checked) localStorage.setItem('configurator_hide_quickstart_guide', 'true');
            else localStorage.removeItem('configurator_hide_quickstart_guide');
        });
    }

    const guideHidden = localStorage.getItem('configurator_hide_quickstart_guide') === 'true';
    const guideShown = localStorage.getItem('configurator_quickstart_shown') === 'true';
    if (!guideHidden && !guideShown && quickStartModalEl) {
        localStorage.setItem('configurator_quickstart_shown', 'true');
        setTimeout(() => {
            const onboardModalEl = document.getElementById('onboardingModal');
            if (!onboardModalEl || !onboardModalEl.classList.contains('show')) {
                bootstrap.Modal.getOrCreateInstance(quickStartModalEl).show();
            }
        }, 600);
    }
}
