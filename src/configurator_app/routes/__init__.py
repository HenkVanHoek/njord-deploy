# src/configurator_app/routes/__init__.py
"""Central registration entry point for all Configurator Flask routes."""

from __future__ import annotations

from flask import Flask

from configurator_app.routes.auth_routes import register_auth_routes
from configurator_app.routes.backup_routes import register_backup_routes
from configurator_app.routes.catalog_analysis_routes import (
    register_catalog_analysis_routes,
)
from configurator_app.routes.context import AppContext
from configurator_app.routes.core_engine_routes import register_core_engine_routes
from configurator_app.routes.deployment_routes import register_deployment_routes
from configurator_app.routes.proxmox_config_routes import register_proxmox_config_routes
from configurator_app.routes.proxmox_lxc_routes import register_proxmox_lxc_routes
from configurator_app.routes.proxmox_vm_routes import register_proxmox_vm_routes
from configurator_app.routes.saas_billing_routes import register_saas_billing_routes
from configurator_app.routes.scanner_routes import register_scanner_routes
from configurator_app.settings_help_routes import register_settings_help_routes


def register_all_routes(flask_app: Flask, ctx: AppContext) -> None:
    """Register every domain route module onto the Flask application instance."""
    register_auth_routes(flask_app, ctx)
    register_saas_billing_routes(flask_app, ctx)
    register_core_engine_routes(flask_app, ctx)
    register_settings_help_routes(flask_app)
    register_scanner_routes(flask_app, ctx)
    register_proxmox_config_routes(flask_app, ctx)
    register_proxmox_lxc_routes(flask_app, ctx)
    register_proxmox_vm_routes(flask_app, ctx)
    register_catalog_analysis_routes(flask_app, ctx)
    register_deployment_routes(flask_app, ctx)
    register_backup_routes(flask_app, ctx)
