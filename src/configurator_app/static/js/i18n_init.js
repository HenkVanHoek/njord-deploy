// src/configurator_app/static/js/i18n_init.js
(function () {
    "use strict";
    const dataEl = document.getElementById("njord-i18n-data");
    window.NJORD_LOCALE = dataEl ? dataEl.getAttribute("data-locale") || "en" : "en";
    try {
        window.NJORD_I18N = dataEl ? JSON.parse(dataEl.textContent || "{}") : {};
    } catch (_err) {
        window.NJORD_I18N = {};
    }
    window._t = function (key, fallback) {
        return (window.NJORD_I18N && window.NJORD_I18N[key]) || fallback || key;
    };
})();
