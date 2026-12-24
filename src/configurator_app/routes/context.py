# src/configurator_app/routes/context.py
"""Shared application context container for Configurator route modules."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(slots=True)
class AppContext:
    """Service container passed into Configurator route registrars."""

    app_mod: Any
    component_manager: Any
    setup_manager: Any
    deployment_manager: Any
    db_mgr: Any
    billing_mgr: Any
    agent_mgr: Any
    chatwoot_bot_mgr: Any
    templates_path_obj: Path
    output_dir: Path
    project_root: Path
