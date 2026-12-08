import { test, expect } from '@playwright/test';

test.describe('NjordDeploy Configurator E2E', () => {
    test.beforeEach(async ({ page }) => {
        // Target the configurator app started on port 5001
        await page.goto('http://127.0.0.1:5001/');
    });

    test('should display Network Discovery page on startup', async ({ page }) => {
        await expect(page.locator('h2')).toHaveText('Network Discovery');
        await expect(page.locator('#autoDetectRadio')).toBeChecked();
        await expect(page.locator('#begin-scan-btn')).toBeVisible();
    });

    test('should show direct IP input when that option is selected', async ({ page }) => {
        const directRadio = page.locator('#method_direct_ip');
        await directRadio.click();

        const container = page.locator('#direct_ip_input_container');
        await expect(container).toBeVisible();
        await expect(container).not.toHaveClass(/d-none/);
        await expect(page.locator('#direct_target_ip')).toBeVisible();
    });

    test('should show manual subnet input when that option is selected', async ({ page }) => {
        const manualRadio = page.locator('#manualScanRadio');
        await manualRadio.click();

        await expect(page.locator('#manualSubnetInput')).toBeEnabled();
    });

    test('should organize discovery in tabs and show NixOS instance creation options', async ({ page }) => {
        await page.addInitScript(() => {
            localStorage.setItem('configurator_hide_quickstart_guide', 'true');
        });
        await page.goto('http://127.0.0.1:5001/');

        const errors = [];
        page.on('pageerror', (err) => errors.push(err.message));

        await expect(page.locator('#discovery-method-tabs')).toBeVisible();
        await page.locator('#tab-discovery-proxmox-new').click();
        await expect(page.locator('#method_proxmox_lxc')).toBeChecked();

        const nixosRadio = page.locator('#method_proxmox_nixos');
        await nixosRadio.click();
        await expect(page.locator('#proxmox_nixos_input_container')).toBeVisible();
        await expect(page.locator('#nixos_template_manual')).toHaveValue('915');
        await expect(page.locator('#nixos_username')).toHaveValue('root');

        await page.locator('#tab-discovery-proxmox-existing').click();
        await expect(page.locator('#method_proxmox_existing')).toBeChecked();
        await expect(page.locator('#proxmox_existing_container')).toBeVisible();
        expect(errors).toEqual([]);
    });
});
