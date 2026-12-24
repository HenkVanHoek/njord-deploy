// src/configurator_app/static/js/wizard/state.js
// Shared wizard state, DOM helpers, i18n wrapper, and fetchAPI helper.

export const wizardState = {
    managedDeviceCache: {},
    selectedComponentsCache: [],
    defaultServicesInitialized: false,
    selectedNixosCatalogIds: new Set(),
    selectedNixosItemsMap: new Map(),
    allSoftwareCache: [],
    finalVariablesCache: {},
    componentsToCleanCache: [],
    componentsToRestartCache: [],
    analysisResultsCache: {},
    lastScanData: null,
    lastSubnetInput: '',
};

export function getWizardElements() {
    return {
        wizardHeader: document.getElementById('wizard-header'),
        wizardBody: document.getElementById('wizard-body'),
    };
}

export function clearAllWizardState() {
    wizardState.managedDeviceCache = {};
    wizardState.selectedComponentsCache = [];
    wizardState.defaultServicesInitialized = false;
    wizardState.selectedNixosCatalogIds = new Set();
    wizardState.selectedNixosItemsMap = new Map();
    wizardState.allSoftwareCache = [];
    wizardState.finalVariablesCache = {};
    wizardState.componentsToCleanCache = [];
    wizardState.componentsToRestartCache = [];
    wizardState.analysisResultsCache = {};
    wizardState.lastScanData = null;
    wizardState.lastSubnetInput = '';
}

export function escapeHTML(str) {
    if (!str) return '';
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#x27;');
}

export function t(key, fallback) {
    if (typeof window._t === 'function') {
        return window._t(key, fallback);
    }
    return fallback || key;
}

export async function fetchAPI(url, options = {}) {
    try {
        const response = await fetch(url, {
            credentials: 'same-origin',
            ...options,
        });
        if (!response.ok) {
            const errorData = await response.json().catch(() => ({}));
            const message =
                errorData.details ||
                errorData.error ||
                `Request failed with status ${response.status}`;
            return Promise.reject({ message, details: errorData.details });
        }
        return response.json();
    } catch (networkError) {
        return Promise.reject({
            message: networkError.message || 'Network error, please check the connection.',
        });
    }
}

export function setButtonState(
    button,
    isLoading,
    { text = '', loadingText = 'Loading...' } = {}
) {
    if (!button) return;
    if (!button.dataset.originalText) {
        button.dataset.originalText = button.innerHTML;
    }
    const originalText = text || button.dataset.originalText;
    button.disabled = isLoading;
    button.innerHTML = isLoading
        ? `<i class="fa-solid fa-spinner fa-spin me-2"></i>${loadingText}`
        : originalText;
}

export function updateWizardFooter(message, type = 'muted') {
    const wizardFooter = document.getElementById('wizard-footer');
    if (!wizardFooter) return;

    wizardFooter.textContent = '';
    const p = document.createElement('p');
    p.className = `text-${type} small mb-0`;

    if (message.includes('Warning:') && message.includes('troubleshooting guide')) {
        const strong = document.createElement('strong');
        strong.textContent = 'Warning:';
        p.appendChild(strong);
        p.appendChild(
            document.createTextNode(
                ' The scanner may not have required permissions. Please check our '
            )
        );
        const a = document.createElement('a');
        a.href =
            'https://github.com/HenkVanHoek/njord-deploy/blob/main/docs/TROUBLESHOOTING.md#network-scan-issues';
        a.target = '_blank';
        a.className = 'alert-link';
        a.textContent = 'troubleshooting guide';
        p.appendChild(a);
        p.appendChild(document.createTextNode('.'));
    } else if (message.includes('An error occurred:')) {
        const icon = document.createElement('i');
        icon.className = 'fa-solid fa-xmark me-2';
        p.appendChild(icon);
        p.appendChild(
            document.createTextNode(
                message.replace('<i class="fa-solid fa-xmark me-2"></i>', '')
            )
        );
    } else {
        p.textContent = message;
    }
    wizardFooter.appendChild(p);
}

export function updateLogoVisibility() {
    const logoLight = document.querySelector('.logo-light');
    const logoDark = document.querySelector('.logo-dark');
    if (!logoLight || !logoDark) return;

    const savedTheme = localStorage.getItem('user-theme-preference');
    const isDarkTheme = ['dark', 'futuristic-dark', 'high-contrast-dark'].includes(
        savedTheme
    );
    logoLight.style.setProperty('display', isDarkTheme ? 'none' : 'inline-block', 'important');
    logoDark.style.setProperty('display', isDarkTheme ? 'inline-block' : 'none', 'important');
}

export function toggleProgressBarVisibility(show, percentage = 0) {
    const stepsBar = document.querySelector(
        '.row.text-center.mb-4, .d-flex.align-items-center.mb-4'
    );
    if (stepsBar) {
        stepsBar.style.display = show ? '' : 'none';
    }
    const { wizardHeader } = getWizardElements();
    if (wizardHeader) {
        wizardHeader.style.display = show ? '' : 'none';
    }
    const progressBarContainer = document.querySelector('.card > .progress');
    if (progressBarContainer) {
        progressBarContainer.style.display = show ? '' : 'none';
    }
    const progressBar = document.getElementById('wizard-progress-bar');
    if (progressBar && show) {
        progressBar.style.width = `${percentage}%`;
    }
}
