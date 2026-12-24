// src/configurator_app/static/js/swagger_init.js
(function () {
    "use strict";
    document.addEventListener("DOMContentLoaded", () => {
        if (typeof window.SwaggerUIBundle !== "function") {
            return;
        }
        window.SwaggerUIBundle({
            url: "/api/openapi.json",
            dom_id: "#swagger-ui",
            deepLinking: true,
            presets: [
                window.SwaggerUIBundle.presets.apis,
                window.SwaggerUIStandalonePreset,
            ],
            plugins: [window.SwaggerUIBundle.plugins.DownloadUrl],
            layout: "BaseLayout",
            defaultModelsExpandDepth: -1,
            docExpansion: "list",
        });
    });
})();
