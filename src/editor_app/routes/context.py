# src/editor_app/routes/context.py
"""Shared dependency context injected into Editor route registrars."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(slots=True)
class EditorAppContext:
    """Service container shared across Editor route modules."""

    app_mod: Any
    component_manager: Any
    sync_manager: Any
    project_root: Path
