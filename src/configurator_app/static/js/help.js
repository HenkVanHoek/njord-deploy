// src/configurator_app/static/js/help.js
(function () {
    "use strict";

    const REMOTE_LOGO_URL =
        "https://github.com/HenkVanHoek/assets/63ed723a-578f-47f9-b40b-e241c4c5935b";

    document.addEventListener("DOMContentLoaded", () => {
        const tabList = document.getElementById("doc-tabs");
        const tabContent = document.getElementById("nav-tabContent");
        if (!tabList || !tabContent) {
            return;
        }

        const staticIconUrl =
            tabList.getAttribute("data-static-icon-url") ||
            "/static/images/njorddeploy-icon512x512.png";

        if (window.marked && typeof window.marked.setOptions === "function") {
            window.marked.setOptions({
                gfm: true,
                breaks: true,
            });
        }

        const renderMarkdownInto = (targetEl, rawMarkdown) => {
            if (!targetEl) return;
            const normalized = String(rawMarkdown || "").replace(
                REMOTE_LOGO_URL,
                staticIconUrl
            );
            if (window.marked && typeof window.marked.parse === "function") {
                targetEl.innerHTML = window.marked.parse(normalized);
            } else {
                targetEl.textContent = normalized;
            }
        };

        const renderLoadingState = (targetEl) => {
            targetEl.textContent = "";
            const wrap = document.createElement("div");
            wrap.className = "d-flex align-items-center text-muted py-4";
            const spinner = document.createElement("span");
            spinner.className = "spinner-border spinner-border-sm me-2";
            spinner.setAttribute("role", "status");
            spinner.setAttribute("aria-hidden", "true");
            wrap.appendChild(spinner);
            wrap.appendChild(document.createTextNode("Loading documentation..."));
            targetEl.appendChild(wrap);
        };

        const renderErrorState = (targetEl, slug, message) => {
            targetEl.textContent = "";
            const alert = document.createElement("div");
            alert.className = "alert alert-danger d-flex justify-content-between align-items-center";
            alert.setAttribute("role", "alert");

            const msgSpan = document.createElement("span");
            msgSpan.textContent = message;

            const retryBtn = document.createElement("button");
            retryBtn.type = "button";
            retryBtn.className = "btn btn-sm btn-outline-danger ms-3";
            retryBtn.setAttribute("data-action", "retry-help-doc");
            retryBtn.setAttribute("data-doc-slug", slug);
            retryBtn.textContent = "Retry";

            alert.appendChild(msgSpan);
            alert.appendChild(retryBtn);
            targetEl.appendChild(alert);
        };

        const loadHelpTopic = async (slug) => {
            const panel = document.getElementById(`panel-${slug}`);
            const targetEl = document.getElementById(`rendered-content-${slug}`);
            if (!panel || !targetEl || panel.getAttribute("data-loaded") === "true") {
                return;
            }

            renderLoadingState(targetEl);
            try {
                const resp = await fetch(`/api/help/${encodeURIComponent(slug)}`, {
                    method: "GET",
                    credentials: "same-origin",
                });
                const data = await resp.json();
                if (!resp.ok) {
                    renderErrorState(
                        targetEl,
                        slug,
                        data.error || `Failed to load documentation (HTTP ${resp.status}).`
                    );
                    return;
                }
                renderMarkdownInto(targetEl, data.content || "");
                panel.setAttribute("data-loaded", "true");
            } catch (err) {
                const msg = err instanceof Error ? err.message : "Network error";
                renderErrorState(targetEl, slug, `Network error: ${msg}`);
            }
        };

        // Render initially active tab immediately from preloaded data block
        tabContent.querySelectorAll("[data-doc-panel]").forEach((panel) => {
            if (panel.getAttribute("data-loaded") !== "true") {
                return;
            }
            const slug = panel.getAttribute("data-doc-slug");
            if (!slug) return;
            const rawEl = document.getElementById(`markdown-raw-${slug}`);
            const targetEl = document.getElementById(`rendered-content-${slug}`);
            if (rawEl && targetEl) {
                renderMarkdownInto(targetEl, rawEl.textContent || "");
            }
        });

        // Lazy AJAX load when switching to hidden tabs
        tabList.addEventListener("shown.bs.tab", (event) => {
            const trigger = event.target ? event.target.closest("[data-doc-slug]") : null;
            if (!trigger) return;
            const slug = trigger.getAttribute("data-doc-slug");
            if (slug) {
                loadHelpTopic(slug);
            }
        });

        // Delegated retry handler
        tabContent.addEventListener("click", (event) => {
            const retryBtn = event.target
                ? event.target.closest('[data-action="retry-help-doc"]')
                : null;
            if (!retryBtn) return;
            const slug = retryBtn.getAttribute("data-doc-slug");
            if (slug) {
                loadHelpTopic(slug);
            }
        });
    });
})();
