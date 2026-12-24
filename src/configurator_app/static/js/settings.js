// src/configurator_app/static/js/settings.js
(function () {
    "use strict";

    const ENV_KEY_PATTERN = /^[A-Z0-9_]+$/;

    document.addEventListener("DOMContentLoaded", () => {
        const saveFormBtn = document.getElementById("save-form-btn");
        const saveRawBtn = document.getElementById("save-raw-btn");
        const alertBox = document.getElementById("feedback-alert");
        const rawTabBtn = document.getElementById("raw-tab");
        const rawInput = document.getElementById("raw_content_input");
        const rawStatusEl = document.getElementById("raw-loading-status");
        const testRepoBtn = document.getElementById("test-repo-btn");

        let rawLoaded = false;
        let alertTimer = null;

        const showAlert = (message, type = "success") => {
            if (!alertBox) return;
            alertBox.textContent = message;
            alertBox.className = `alert alert-${type} shadow-sm mb-4`;
            alertBox.classList.remove("d-none");
            window.scrollTo({ top: 0, behavior: "smooth" });
            if (alertTimer) {
                clearTimeout(alertTimer);
            }
            alertTimer = setTimeout(() => {
                alertBox.classList.add("d-none");
            }, 5000);
        };

        const setButtonLoading = (btn, isLoading, loadingText) => {
            if (!btn) return;
            if (!btn.dataset.originalHtml) {
                btn.dataset.originalHtml = btn.innerHTML;
            }
            btn.disabled = isLoading;
            if (isLoading) {
                btn.textContent = "";
                const spinner = document.createElement("i");
                spinner.className = "fa-solid fa-spinner fa-spin me-2";
                btn.appendChild(spinner);
                btn.appendChild(document.createTextNode(loadingText));
            } else {
                btn.innerHTML = btn.dataset.originalHtml;
            }
        };

        const syncFormInputsFromEnv = (envVars) => {
            if (!envVars || typeof envVars !== "object") return;
            const inputs = document.querySelectorAll("#settings-form input, #settings-form select");
            inputs.forEach((input) => {
                if (!input.id || !ENV_KEY_PATTERN.test(input.id)) {
                    return;
                }
                if (Object.prototype.hasOwnProperty.call(envVars, input.id)) {
                    input.value = String(envVars[input.id]);
                }
            });
        };

        const loadRawSettingsLazily = async (force = false) => {
            if (!rawInput || (rawLoaded && !force)) {
                return;
            }
            rawInput.disabled = true;
            if (rawStatusEl) {
                rawStatusEl.textContent = "Loading .env configuration...";
                rawStatusEl.className = "small text-muted mb-2";
                rawStatusEl.classList.remove("d-none");
            }
            try {
                const res = await fetch("/api/settings", {
                    method: "GET",
                    credentials: "same-origin",
                });
                const data = await res.json();
                if (!res.ok) {
                    const errMsg = data.error || "Failed to load .env configuration.";
                    if (rawStatusEl) {
                        rawStatusEl.textContent = errMsg;
                        rawStatusEl.className = "small text-danger mb-2";
                    }
                    showAlert(errMsg, "danger");
                    return;
                }
                rawInput.value = data.raw_content || "";
                syncFormInputsFromEnv(data.env_vars || {});
                rawLoaded = true;
                if (rawStatusEl) {
                    rawStatusEl.classList.add("d-none");
                }
            } catch (err) {
                const msg = err instanceof Error ? err.message : "Network error";
                if (rawStatusEl) {
                    rawStatusEl.textContent = `Error loading .env: ${msg}`;
                    rawStatusEl.className = "small text-danger mb-2";
                }
                showAlert(`Error loading settings: ${msg}`, "danger");
            } finally {
                rawInput.disabled = false;
            }
        };

        if (rawTabBtn) {
            rawTabBtn.addEventListener("shown.bs.tab", () => {
                loadRawSettingsLazily(false);
            });
        }

        if (testRepoBtn) {
            testRepoBtn.addEventListener("click", async () => {
                const urlEl = document.getElementById("COMPONENTS_REPO_URL");
                const branchEl = document.getElementById("COMPONENTS_REPO_BRANCH");
                const tokenEl = document.getElementById("COMPONENTS_REPO_TOKEN");

                const url = urlEl ? urlEl.value.trim() : "";
                const branch = branchEl ? branchEl.value.trim() || "main" : "main";
                const token = tokenEl ? tokenEl.value.trim() : "";

                if (!url) {
                    showAlert("Please specify a repository source to test.", "warning");
                    return;
                }

                setButtonLoading(testRepoBtn, true, "");
                try {
                    const res = await fetch("/api/validate-repo", {
                        method: "POST",
                        credentials: "same-origin",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ url, branch, token }),
                    });
                    const data = await res.json();
                    if (res.ok && data.valid) {
                        showAlert(`✓ ${data.message}`, "success");
                    } else {
                        showAlert(`✗ ${data.message || "Validation failed."}`, "danger");
                    }
                } catch (err) {
                    const msg = err instanceof Error ? err.message : "Network error";
                    showAlert(`Error validating repo: ${msg}`, "danger");
                } finally {
                    setButtonLoading(testRepoBtn, false, "");
                }
            });
        }

        if (saveFormBtn) {
            saveFormBtn.addEventListener("click", async () => {
                setButtonLoading(saveFormBtn, true, "Saving...");
                const payload = {};
                const inputs = document.querySelectorAll("#settings-form input, #settings-form select");
                inputs.forEach((input) => {
                    if (input.id && ENV_KEY_PATTERN.test(input.id) && input.value && input.value.trim()) {
                        payload[input.id] = input.value.trim();
                    }
                });

                try {
                    const response = await fetch("/api/settings", {
                        method: "POST",
                        credentials: "same-origin",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ mode: "form", settings: payload }),
                    });
                    const result = await response.json();

                    if (response.ok) {
                        if (rawInput && typeof result.raw_content === "string") {
                            rawInput.value = result.raw_content;
                            rawLoaded = true;
                        }
                        if (result.env_vars) {
                            syncFormInputsFromEnv(result.env_vars);
                        }
                        showAlert(result.message || "Settings updated successfully!");
                    } else {
                        showAlert(result.error || "Failed to save settings.", "danger");
                    }
                } catch (err) {
                    console.error(err);
                    showAlert("An unexpected network error occurred.", "danger");
                } finally {
                    setButtonLoading(saveFormBtn, false, "");
                }
            });
        }

        if (saveRawBtn && rawInput) {
            saveRawBtn.addEventListener("click", async () => {
                setButtonLoading(saveRawBtn, true, "Saving...");
                const rawVal = rawInput.value;

                try {
                    const response = await fetch("/api/settings", {
                        method: "POST",
                        credentials: "same-origin",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ mode: "raw", raw_content: rawVal }),
                    });
                    const result = await response.json();

                    if (response.ok) {
                        if (result.env_vars) {
                            syncFormInputsFromEnv(result.env_vars);
                        }
                        rawLoaded = true;
                        showAlert(result.message || "Raw .env file saved successfully!");
                    } else {
                        showAlert(result.error || "Failed to save raw .env.", "danger");
                    }
                } catch (err) {
                    console.error(err);
                    showAlert("An unexpected network error occurred.", "danger");
                } finally {
                    setButtonLoading(saveRawBtn, false, "");
                }
            });
        }
    });
})();
