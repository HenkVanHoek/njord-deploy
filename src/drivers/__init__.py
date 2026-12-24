# src/drivers/__init__.py
"""Target driver abstractions and NixOS remote target driver."""

from drivers.nixos_catalog import (
    NixOSCatalog,
    NixOSOption,
    NixOSPackage,
    NixOSServiceModule,
)
from drivers.nixos_driver import NixOSTargetDriver
from drivers.nixos_renderer import NixConfigRenderer, NixRenderResult, NixSecretFile
from drivers.nixos_schema import NixSchemaValidationError, NixSchemaValidator
from drivers.nixos_upstream_sync import resolve_catalog_db_path, sync_upstream_catalog
from drivers.target_driver import TargetDriver, get_target_driver

__all__ = [
    "NixConfigRenderer",
    "NixOSCatalog",
    "NixOSOption",
    "NixOSPackage",
    "NixOSServiceModule",
    "NixOSTargetDriver",
    "NixRenderResult",
    "NixSchemaValidationError",
    "NixSchemaValidator",
    "NixSecretFile",
    "TargetDriver",
    "get_target_driver",
    "resolve_catalog_db_path",
    "sync_upstream_catalog",
]
