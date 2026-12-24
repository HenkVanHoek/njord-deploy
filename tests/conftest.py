# tests/conftest.py
"""Test configuration and module aliasing for unified test coverage."""

import sys

import pytest

import src.configurator_app.settings_help_routes as settings_help_routes_module

sys.modules["configurator_app.settings_help_routes"] = settings_help_routes_module

import src.configurator_app.app as configurator_app_module  # noqa: E402
import src.editor_app.app as editor_app_module  # noqa: E402

# Alias un-prefixed imports to the src.-prefixed modules so coverage and mocks
# are unified across all test files.
sys.modules["configurator_app.app"] = configurator_app_module
sys.modules["editor_app.app"] = editor_app_module


@pytest.fixture(autouse=True)
def _isolate_nixos_catalog_db(monkeypatch, tmp_path):
    """Isolates NixOS SQLite catalog DB path per test from host cache files."""
    monkeypatch.setenv(
        "NJORD_NIXOS_CATALOG_DB", str(tmp_path / "isolated_nixos_catalog.db")
    )
