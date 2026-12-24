// src/editor_app/static/js/editor/ai_provider_config.js
// AI provider registry, status probe, model selector, and localStorage persistence for AI Generator modal.

function applyModelSelection(provider, options, pInfo, modelsList, modelSelect, modelCustomInput) {
    const savedModel = localStorage.getItem(`njord_ai_model_${provider}`);
    const setOrCustom = (val) => {
        if (options.some((opt) => opt.value === val)) {
            modelSelect.value = val;
        } else {
            modelSelect.value = 'custom';
            modelCustomInput.value = val;
        }
    };
    if (savedModel) {
        setOrCustom(savedModel);
    } else if (pInfo.configured_model) {
        setOrCustom(pInfo.configured_model);
    } else if (provider === 'ollama' && modelsList.length > 0) {
        modelSelect.value = modelsList.find((m) => m.includes('qwen2.5-coder')) || modelsList[0];
    } else if (pInfo.default_model) {
        modelSelect.value = pInfo.default_model;
    }
}

function getAiProviderDom() {
    return {
        providerSelect: document.getElementById('ai-provider'),
        apiKeyGroup: document.getElementById('ai-api-key-group'),
        apiKeyInput: document.getElementById('ai-api-key'),
        baseUrlGroup: document.getElementById('ai-base-url-group'),
        baseUrlInput: document.getElementById('ai-base-url'),
        modelSelectGroup: document.getElementById('ai-model-select-group'),
        modelSelect: document.getElementById('ai-model-select'),
        modelCustomGroup: document.getElementById('ai-model-custom-group'),
        modelCustomInput: document.getElementById('ai-model-custom'),
        providerHelpGroup: document.getElementById('ai-provider-help'),
        providerHelpLink: document.getElementById('ai-provider-help-link'),
        providerHelpText: document.getElementById('ai-provider-help-text'),
        statusContainer: document.getElementById('ai-status-container'),
        statusBadge: document.getElementById('ai-status-badge'),
        statusDetails: document.getElementById('ai-status-details'),
    };
}

function handleModelSelect(dom) {
    const provider = dom.providerSelect.value;
    const isCustom = dom.modelSelect.value === 'custom';
    dom.modelCustomGroup.classList.toggle('d-none', !isCustom);
    dom.modelCustomInput.required = isCustom;
    const val = isCustom ? dom.modelCustomInput.value.trim() : dom.modelSelect.value;
    if (val && provider) localStorage.setItem(`njord_ai_model_${provider}`, val);
}

function populateModelsForProvider(dom, state, provider, modelsList = []) {
    dom.modelSelect.innerHTML = '';
    dom.providerHelpGroup?.classList.add('d-none');
    const pInfo = state.registry[provider] || {};

    let options = [];
    if (provider === 'ollama' && modelsList.length > 0) {
        options = modelsList.map((m) => ({ value: m, text: m }));
        options.push({ value: 'custom', text: 'Handmatig model invoeren...' });
    } else if (pInfo.models && pInfo.models.length > 0) {
        options = [...pInfo.models];
    } else {
        options = [{ value: 'custom', text: 'Handmatig model invoeren...' }];
    }

    options.forEach((opt) => {
        const el = document.createElement('option');
        el.value = opt.value;
        el.textContent = opt.text;
        dom.modelSelect.appendChild(el);
    });

    applyModelSelection(provider, options, pInfo, modelsList, dom.modelSelect, dom.modelCustomInput);
    if (pInfo.help_url && pInfo.help_text && dom.providerHelpGroup && dom.providerHelpLink && dom.providerHelpText) {
        dom.providerHelpLink.href = pInfo.help_url;
        dom.providerHelpText.textContent = pInfo.help_text;
        dom.providerHelpGroup.classList.remove('d-none');
    }
    handleModelSelect(dom);
}

async function checkAiProviderStatus(dom, state) {
    const provider = dom.providerSelect.value;
    const pInfo = state.registry[provider] || {};
    const baseUrl = pInfo.allow_custom_base_url ? dom.baseUrlInput.value.trim() : '';

    dom.statusContainer.classList.remove('d-none');
    dom.statusBadge.className = 'badge bg-secondary';
    dom.statusBadge.textContent = 'Checking status...';
    dom.statusDetails.textContent = '';

    try {
        const response = await fetch('/api/ai/status', {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ provider, base_url: baseUrl }),
        });
        if (!response.ok) {
            dom.statusBadge.className = 'badge bg-danger';
            dom.statusBadge.textContent = 'Error';
            dom.statusDetails.textContent = `Status endpoint returned ${response.status}`;
            return;
        }
        const data = await response.json();
        const badgeStyles = {
            online: ['badge bg-success', 'Online'],
            configured_locally_only: ['badge bg-info', 'Configured locally'],
            missing_key: ['badge bg-warning text-dark', 'Key missing'],
        };
        const [cls, text] = badgeStyles[data.status] || ['badge bg-danger', 'Offline'];
        dom.statusBadge.className = cls;
        dom.statusBadge.textContent = text;
        dom.statusDetails.textContent = data.details || '';
        if (data.status === 'online' && provider === 'ollama' && data.models) {
            state.installedOllamaModels = data.models;
            populateModelsForProvider(dom, state, 'ollama', state.installedOllamaModels);
        }
    } catch (e) {
        dom.statusBadge.className = 'badge bg-danger';
        dom.statusBadge.textContent = 'Error';
        dom.statusDetails.textContent = e.message || 'Network error checking status';
    }
}

function updateAiProviderFields(dom, state) {
    const provider = dom.providerSelect.value;
    const pInfo = state.registry[provider] || {};
    [dom.apiKeyGroup, dom.baseUrlGroup, dom.modelSelectGroup, dom.modelCustomGroup, dom.providerHelpGroup]
        .forEach((el) => el?.classList.add('d-none'));

    if (pInfo.requires_api_key !== false || pInfo.env_var) {
        dom.apiKeyGroup.classList.remove('d-none');
        const helpText = document.getElementById('ai-api-key-help');
        if (helpText && pInfo.env_var) {
            helpText.textContent = `The ${pInfo.env_var} from your .env file will be used if left blank.`;
            dom.apiKeyInput.placeholder = `Enter API key (leave blank to use ${pInfo.env_var})`;
        } else if (helpText) {
            helpText.textContent = 'API Key or Token for custom endpoint.';
            dom.apiKeyInput.placeholder = 'Enter API Key / Token';
        }
    }

    if (pInfo.allow_custom_base_url) {
        dom.baseUrlGroup.classList.remove('d-none');
        dom.baseUrlInput.placeholder = pInfo.default_base_url || 'http://localhost:11434/v1';
        const savedUrl = localStorage.getItem(`njord_ai_base_url_${provider}`);
        dom.baseUrlInput.value = savedUrl || pInfo.configured_base_url || pInfo.default_base_url || '';
    } else {
        dom.baseUrlInput.value = '';
    }

    if (provider === 'custom') {
        dom.modelCustomGroup.classList.remove('d-none');
        dom.modelCustomInput.placeholder = 'e.g., custom-model-name';
    } else {
        dom.modelSelectGroup.classList.remove('d-none');
        populateModelsForProvider(dom, state, provider, provider === 'ollama' ? state.installedOllamaModels : []);
    }
    checkAiProviderStatus(dom, state);
}

async function fetchAiProvidersRegistry(dom, state) {
    try {
        const response = await fetch('/api/ai/providers', { credentials: 'same-origin' });
        if (!response.ok) return;
        const data = await response.json();
        state.registry = data.providers || {};
        if (!dom.providerSelect || Object.keys(state.registry).length === 0) return;
        const saved = localStorage.getItem('njord_ai_provider') || dom.providerSelect.value;
        dom.providerSelect.innerHTML = '';
        Object.entries(state.registry).forEach(([key, p]) => {
            const option = document.createElement('option');
            option.value = key;
            option.textContent = p.name || key;
            if (key === saved) {
                option.selected = true;
                option.setAttribute('selected', 'selected');
            }
            dom.providerSelect.appendChild(option);
        });
        if (saved && dom.providerSelect.value !== saved) dom.providerSelect.value = saved;
    } catch (e) {
        console.error('Failed to fetch AI providers registry:', e);
    }
}

export function createAiProviderController() {
    const dom = getAiProviderDom();
    const state = { registry: {}, installedOllamaModels: [] };

    dom.modelSelect.addEventListener('change', () => handleModelSelect(dom));
    dom.modelCustomInput.addEventListener('input', () => {
        const p = dom.providerSelect.value;
        if (p && dom.modelCustomInput.value.trim()) localStorage.setItem(`njord_ai_model_${p}`, dom.modelCustomInput.value.trim());
    });
    dom.providerSelect.addEventListener('change', () => {
        if (dom.providerSelect.value) localStorage.setItem('njord_ai_provider', dom.providerSelect.value);
        dom.apiKeyInput.value = '';
        const saveKeyCb = document.getElementById('ai-save-key');
        if (saveKeyCb) saveKeyCb.checked = false;
        updateAiProviderFields(dom, state);
    });
    dom.baseUrlInput.addEventListener('input', () => {
        const p = dom.providerSelect.value;
        if (p && dom.baseUrlInput.value.trim()) localStorage.setItem(`njord_ai_base_url_${p}`, dom.baseUrlInput.value.trim());
    });
    dom.baseUrlInput.addEventListener('change', () => {
        const p = dom.providerSelect.value;
        if (p && dom.baseUrlInput.value.trim()) localStorage.setItem(`njord_ai_base_url_${p}`, dom.baseUrlInput.value.trim());
        checkAiProviderStatus(dom, state);
    });

    fetchAiProvidersRegistry(dom, state);

    return {
        getProviderConfig: () => {
            const provider = dom.providerSelect.value;
            const pInfo = state.registry[provider] || {};
            const baseUrl = pInfo.allow_custom_base_url ? dom.baseUrlInput.value.trim() : '';
            const modelOverride =
                provider === 'custom' || dom.modelSelect.value === 'custom'
                    ? dom.modelCustomInput.value.trim()
                    : dom.modelSelect.value;
            return { provider, baseUrl, modelOverride };
        },
        resetForModalOpen: () => {
            const saved = localStorage.getItem('njord_ai_provider') || dom.providerSelect.value;
            if (saved && dom.providerSelect.querySelector(`option[value="${saved}"]`)) {
                dom.providerSelect.value = saved;
            }
            state.installedOllamaModels = [];
            updateAiProviderFields(dom, state);
        },
        updateProviderFields: () => updateAiProviderFields(dom, state),
    };
}
