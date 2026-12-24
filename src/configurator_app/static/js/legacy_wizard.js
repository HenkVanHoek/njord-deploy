// src/configurator_app/static/js/legacy_wizard.js
(function () {
    "use strict";

    document.addEventListener("DOMContentLoaded", () => {
        const componentForm = document.getElementById("component-form");
        if (componentForm) {
            const checkboxes = componentForm.querySelectorAll(
                'input[type="checkbox"][data-uniqueness-group]'
            );
            checkboxes.forEach((checkbox) => {
                checkbox.addEventListener("change", (event) => {
                    const target = event.target;
                    if (!target || !target.checked) {
                        return;
                    }
                    const uniquenessGroup = target.getAttribute("data-uniqueness-group");
                    if (!uniquenessGroup) {
                        return;
                    }
                    checkboxes.forEach((otherCheckbox) => {
                        if (
                            otherCheckbox !== target &&
                            otherCheckbox.getAttribute("data-uniqueness-group") ===
                                uniquenessGroup
                        ) {
                            otherCheckbox.checked = false;
                        }
                    });
                });
            });

            componentForm.addEventListener("submit", async (event) => {
                event.preventDefault();
                const endpoint =
                    componentForm.getAttribute("data-ajax-action") || "/save-and-install";
                const formData = new FormData(componentForm);
                const payload = {
                    components: formData.getAll("components"),
                    ssh_user: formData.get("ssh_user"),
                    ssh_pass: formData.get("ssh_pass"),
                };
                const feedback = document.getElementById("component-form-feedback");
                try {
                    const resp = await fetch(endpoint, {
                        method: "POST",
                        credentials: "same-origin",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify(payload),
                    });
                    const result = await resp.json().catch(() => ({}));
                    if (feedback) {
                        feedback.className = resp.ok
                            ? "alert alert-success mt-3"
                            : "alert alert-danger mt-3";
                        feedback.textContent = resp.ok
                            ? result.message || "Configuration saved."
                            : result.error || `Request failed (${resp.status}).`;
                    }
                } catch (err) {
                    if (feedback) {
                        feedback.className = "alert alert-danger mt-3";
                        feedback.textContent =
                            err instanceof Error ? err.message : "Network error.";
                    }
                }
            });
        }

        const scanForm = document.getElementById("scan-form");
        if (scanForm) {
            const loadingDiv = document.getElementById("loading");
            const resultsDiv = document.getElementById("results");
            const debugOutputDiv = document.getElementById("debug-output");
            const nmapStdoutPre = document.getElementById("nmap-stdout");
            const nmapStderrPre = document.getElementById("nmap-stderr");

            const renderScanResults = (data) => {
                if (!resultsDiv) return;
                resultsDiv.textContent = "";
                const heading = document.createElement("h2");
                heading.textContent = "Scan Results";
                resultsDiv.appendChild(heading);

                const hasSuccess = data.success && Object.keys(data.success).length > 0;
                const hasFailed = data.failed && data.failed.length > 0;

                if (!hasSuccess && !hasFailed) {
                    const emptyMsg = document.createElement("p");
                    emptyMsg.textContent =
                        "No devices found on the specified subnet. Check the debug output below for details.";
                    resultsDiv.appendChild(emptyMsg);
                    return;
                }

                if (hasSuccess) {
                    const subHeading = document.createElement("h3");
                    subHeading.textContent = "✔️ Devices Ready to Configure";
                    resultsDiv.appendChild(subHeading);

                    Object.keys(data.success).forEach((serial) => {
                        const device = data.success[serial];
                        const item = document.createElement("div");
                        item.className = "pi-item";

                        const conn =
                            Array.isArray(device.connections) && device.connections.length > 0
                                ? device.connections[0]
                                : {};
                        const fields = [
                            ["Model", device.model || ""],
                            ["IP Address", conn.ip || ""],
                            ["MAC Address", conn.mac || ""],
                            ["Serial", device.serial || ""],
                        ];
                        fields.forEach(([label, val]) => {
                            const p = document.createElement("p");
                            const strong = document.createElement("strong");
                            strong.textContent = `${label}: `;
                            p.appendChild(strong);
                            p.appendChild(document.createTextNode(String(val)));
                            item.appendChild(p);
                        });

                        const selectBtn = document.createElement("button");
                        selectBtn.type = "button";
                        selectBtn.className = "btn-select-pi";
                        selectBtn.setAttribute("data-action", "select-pi");
                        selectBtn.setAttribute("data-pi-ip", String(conn.ip || ""));
                        selectBtn.textContent = "Select this Pi";
                        item.appendChild(selectBtn);

                        resultsDiv.appendChild(item);
                    });
                }

                if (hasFailed) {
                    const failHeading = document.createElement("h3");
                    failHeading.textContent = "⚠️ Devices Found (Authentication Failed)";
                    resultsDiv.appendChild(failHeading);

                    data.failed.forEach((device) => {
                        const item = document.createElement("div");
                        item.className = "pi-item";

                        [
                            ["IP Address", device.ip || ""],
                            ["MAC Address", device.mac || ""],
                        ].forEach(([label, val]) => {
                            const p = document.createElement("p");
                            const strong = document.createElement("strong");
                            strong.textContent = `${label}: `;
                            p.appendChild(strong);
                            p.appendChild(document.createTextNode(String(val)));
                            item.appendChild(p);
                        });

                        const errP = document.createElement("p");
                        errP.className = "error";
                        errP.textContent =
                            "Could not connect via SSH. Please check username/password and network connectivity.";
                        item.appendChild(errP);
                        resultsDiv.appendChild(item);
                    });
                }
            };

            if (resultsDiv) {
                resultsDiv.addEventListener("click", async (event) => {
                    const btn = event.target
                        ? event.target.closest('[data-action="select-pi"]')
                        : null;
                    if (!btn) return;
                    const piIp = btn.getAttribute("data-pi-ip") || "";
                    btn.disabled = true;
                    try {
                        const resp = await fetch("/select-pi", {
                            method: "POST",
                            credentials: "same-origin",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({ pi_ip: piIp }),
                        });
                        const data = await resp.json().catch(() => ({}));
                        if (resp.ok) {
                            btn.textContent = "Selected";
                        } else {
                            btn.disabled = false;
                            btn.textContent = data.error || "Selection failed";
                        }
                    } catch (_err) {
                        btn.disabled = false;
                    }
                });
            }

            scanForm.addEventListener("submit", async (event) => {
                event.preventDefault();
                if (loadingDiv) loadingDiv.style.display = "block";
                if (resultsDiv) resultsDiv.textContent = "";
                if (debugOutputDiv) debugOutputDiv.style.display = "none";
                if (nmapStdoutPre) nmapStdoutPre.textContent = "";
                if (nmapStderrPre) nmapStderrPre.textContent = "";

                const formData = new FormData(scanForm);
                const data = Object.fromEntries(formData.entries());

                try {
                    const response = await fetch("/scan", {
                        method: "POST",
                        credentials: "same-origin",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify(data),
                    });

                    if (!response.ok) {
                        if (resultsDiv) {
                            resultsDiv.textContent = "";
                            const p = document.createElement("p");
                            p.className = "error";
                            p.textContent = `An unexpected error occurred: HTTP error! Status: ${response.status}`;
                            resultsDiv.appendChild(p);
                        }
                        return;
                    }

                    const resultData = await response.json();
                    renderScanResults(resultData);

                    if (resultData.debug && debugOutputDiv && nmapStdoutPre && nmapStderrPre) {
                        const stdout = resultData.debug.stdout;
                        const stderr = resultData.debug.stderr;
                        if (stdout || stderr) {
                            nmapStdoutPre.textContent = stdout || "(No standard output captured)";
                            nmapStderrPre.textContent = stderr || "(No standard error captured)";
                            debugOutputDiv.style.display = "block";
                        }
                    }
                } catch (error) {
                    if (resultsDiv) {
                        resultsDiv.textContent = "";
                        const p = document.createElement("p");
                        p.className = "error";
                        const msg = error instanceof Error ? error.message : String(error);
                        p.textContent = `An unexpected error occurred: ${msg}`;
                        resultsDiv.appendChild(p);
                    }
                } finally {
                    if (loadingDiv) loadingDiv.style.display = "none";
                }
            });
        }
    });
})();
