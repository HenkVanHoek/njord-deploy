import { test, expect } from '@playwright/test';

test.describe('Lazy AJAX & Flicker-Free DOM E2E', () => {
    test('settings page lazy-loads raw .env and saves in-place without reload', async ({ page }) => {
        let navigationCount = 0;
        page.on('framenavigated', (frame) => {
            if (frame === page.mainFrame()) {
                navigationCount += 1;
            }
        });

        const errors = [];
        page.on('pageerror', (err) => errors.push(err.message));

        await page.route('**/api/settings', async (route) => {
            const req = route.request();
            if (req.method() === 'GET') {
                await route.fulfill({
                    status: 200,
                    contentType: 'application/json',
                    body: JSON.stringify({
                        status: 'success',
                        env_vars: {
                            DOMAIN: 'lazy-loaded.local',
                            TZ: 'Europe/Amsterdam',
                        },
                        raw_content: 'DOMAIN="lazy-loaded.local"\nTZ="Europe/Amsterdam"\n',
                    }),
                });
                return;
            }
            if (req.method() === 'POST') {
                const body = req.postDataJSON();
                if (body.mode === 'form') {
                    await route.fulfill({
                        status: 200,
                        contentType: 'application/json',
                        body: JSON.stringify({
                            status: 'success',
                            message: 'Settings updated successfully',
                            env_vars: body.settings,
                            raw_content: `DOMAIN="${body.settings.DOMAIN || 'updated.local'}"\n`,
                        }),
                    });
                    return;
                }
                await route.fulfill({
                    status: 200,
                    contentType: 'application/json',
                    body: JSON.stringify({
                        status: 'success',
                        message: 'Raw settings saved',
                        env_vars: { DOMAIN: 'from-raw.local' },
                        raw_content: body.raw_content,
                    }),
                });
            }
        });

        await page.goto('http://127.0.0.1:5001/settings');
        const initialNavCount = navigationCount;

        // Raw textarea must NOT be eagerly populated on initial load
        await expect(page.locator('#raw_content_input')).toHaveValue('');

        // Switch to Raw tab -> lazy GET /api/settings populates textarea without page reload
        const getPromise = page.waitForResponse(
            (res) => res.url().includes('/api/settings') && res.request().method() === 'GET'
        );
        await page.locator('#raw-tab').click();
        await getPromise;
        await expect(page.locator('#raw_content_input')).toHaveValue(/lazy-loaded\.local/);
        expect(navigationCount).toBe(initialNavCount);

        // Save raw -> updates form DOM in-place without reload
        await page.locator('#raw_content_input').fill('DOMAIN="from-raw.local"\n');
        const postRawPromise = page.waitForResponse(
            (res) => res.url().includes('/api/settings') && res.request().method() === 'POST'
        );
        await page.locator('#save-raw-btn').click();
        await postRawPromise;

        await expect(page.locator('#feedback-alert')).toBeVisible();
        await expect(page.locator('#DOMAIN')).toHaveValue('from-raw.local');
        expect(navigationCount).toBe(initialNavCount);

        // Switch to Form tab, update DOMAIN, save -> updates raw textarea in-place without reload
        await page.locator('#form-tab').click();
        await page.locator('#DOMAIN').fill('in-place-form.local');
        const postFormPromise = page.waitForResponse(
            (res) => res.url().includes('/api/settings') && res.request().method() === 'POST'
        );
        await page.locator('#save-form-btn').click();
        await postFormPromise;

        await expect(page.locator('#raw_content_input')).toHaveValue(/in-place-form\.local/);
        expect(navigationCount).toBe(initialNavCount);
        expect(errors).toEqual([]);
    });

    test('help page lazy-loads hidden documentation tabs via AJAX without reload', async ({ page }) => {
        let navigationCount = 0;
        page.on('framenavigated', (frame) => {
            if (frame === page.mainFrame()) {
                navigationCount += 1;
            }
        });

        const errors = [];
        page.on('pageerror', (err) => errors.push(err.message));

        await page.route('**/api/help/introduction', async (route) => {
            await route.fulfill({
                status: 200,
                contentType: 'application/json',
                body: JSON.stringify({
                    status: 'success',
                    slug: 'introduction',
                    title: 'Introduction',
                    content: '# Lazy Help Heading\n\nLoaded cleanly via AJAX.',
                }),
            });
        });

        await page.goto('http://127.0.0.1:5001/help');
        const initialNavCount = navigationCount;

        const introPanel = page.locator('#panel-introduction');
        await expect(introPanel).toHaveAttribute('data-loaded', 'false');

        const helpPromise = page.waitForResponse((res) =>
            res.url().includes('/api/help/introduction')
        );
        await page.locator('#tab-introduction').click();
        await helpPromise;

        await expect(introPanel).toHaveAttribute('data-loaded', 'true');
        await expect(page.locator('#rendered-content-introduction')).toContainText(
            'Loaded cleanly via AJAX.'
        );
        expect(navigationCount).toBe(initialNavCount);
        expect(errors).toEqual([]);
    });

    test('index page dossier print button uses CSP-safe data-action without onclick', async ({ page }) => {
        await page.goto('http://127.0.0.1:5001/');
        const printBtn = page.locator('#btn-print-dossier');
        await expect(printBtn).toHaveAttribute('data-action', 'print');
        const inlineOnclick = await printBtn.getAttribute('onclick');
        expect(inlineOnclick).toBeNull();
    });
});
