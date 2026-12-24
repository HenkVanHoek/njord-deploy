// src/configurator_app/static/js/app.js
// Thin ES module entrypoint for the NjordDeploy Configurator Deployment Wizard.

import { initEngineAndRepoManagement, initQuickStartAndTour } from './wizard/engine_and_tour.js';
import { updateLogoVisibility } from './wizard/state.js';
import { renderStep1_Welcome } from './wizard/step1_discovery.js';
import { renderStep2_ConfigureDevices } from './wizard/step2_devices.js';
import { renderStep3_SelectSoftware } from './wizard/step3_software.js';
import { renderStep4_ConfigureServices } from './wizard/step4_config.js';
import { renderStep5_Confirmation } from './wizard/step5_deploy.js';

const nav = {
    goStep1: () => renderStep1_Welcome(nav),
    goStep2: (scanData) => renderStep2_ConfigureDevices(scanData, nav),
    goStep3: () => renderStep3_SelectSoftware(nav),
    goStep4: () => renderStep4_ConfigureServices(nav),
    goStep5: () => renderStep5_Confirmation(nav),
};

function bindGlobalDelegatedListeners() {
    document.querySelectorAll('[data-theme-value]').forEach((button) => {
        button.addEventListener('click', () => {
            setTimeout(updateLogoVisibility, 50);
        });
    });

    document.addEventListener('click', (e) => {
        const target = e.target instanceof Element ? e.target : null;
        if (!target) return;

        const toggleBtn = target.closest('.toggle-password-btn');
        if (toggleBtn) {
            e.preventDefault();
            const group = toggleBtn.closest('.input-group');
            const input = group ? group.querySelector('input') : null;
            if (!input) return;
            const isPassword = input.type === 'password';
            input.type = isPassword ? 'text' : 'password';
            const icon = toggleBtn.querySelector('i');
            if (icon) icon.className = isPassword ? 'fa-solid fa-eye-slash' : 'fa-solid fa-eye';
            return;
        }

        const printBtn = target.closest('[data-action="print"]');
        if (printBtn) {
            e.preventDefault();
            window.print();
        }
    });
}

function initWizardApp() {
    bindGlobalDelegatedListeners();
    nav.goStep1();
    initEngineAndRepoManagement();
    initQuickStartAndTour();
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initWizardApp);
} else {
    initWizardApp();
}
