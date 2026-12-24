# src/editor_app/routes/__init__.py
"""Modular route registration package for the NjordDeploy Editor app."""

from flask import Flask

from .ai_generate_routes import register_ai_generate_routes
from .ai_save_routes import register_ai_save_routes
from .auth_routes import register_auth_routes
from .catalog_admin_routes import register_catalog_admin_routes
from .component_routes import register_component_routes
from .context import EditorAppContext
from .sync_git_routes import register_sync_git_routes


def register_all_editor_routes(flask_app: Flask, ctx: EditorAppContext) -> None:
    """Register all Editor domain routes directly on the Flask app instance."""
    register_auth_routes(flask_app, ctx)
    register_sync_git_routes(flask_app, ctx)
    register_component_routes(flask_app, ctx)
    register_catalog_admin_routes(flask_app, ctx)
    register_ai_generate_routes(flask_app, ctx)
    register_ai_save_routes(flask_app, ctx)


__all__ = ["EditorAppContext", "register_all_editor_routes"]
