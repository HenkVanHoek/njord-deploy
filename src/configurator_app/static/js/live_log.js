// src/configurator_app/static/js/live_log.js
(function () {
    "use strict";
    document.addEventListener("DOMContentLoaded", () => {
        const logOutput = document.getElementById("log-output");
        const statusDiv = document.getElementById("status");
        if (!logOutput || !statusDiv) {
            return;
        }
        const streamUrl = logOutput.getAttribute("data-stream-url") || "/install-stream";
        let initialMessage = true;

        const eventSource = new EventSource(streamUrl);
        eventSource.onmessage = function (event) {
            if (initialMessage) {
                logOutput.textContent = "";
                initialMessage = false;
            }
            if (event.data.includes("--- SCRIPT FINISHED ---")) {
                logOutput.textContent += "\n" + event.data;
                statusDiv.textContent = "Status: Complete! You can now close this window.";
                eventSource.close();
            } else {
                logOutput.textContent += event.data + "\n";
                logOutput.scrollTop = logOutput.scrollHeight;
            }
        };

        eventSource.onerror = function (err) {
            console.error("EventSource failed:", err);
            statusDiv.textContent = "Status: Error! Connection to server lost.";
            logOutput.textContent += "\n--- CONNECTION ERROR ---";
            eventSource.close();
        };
    });
})();
