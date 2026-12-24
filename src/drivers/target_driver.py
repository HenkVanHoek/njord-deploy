# src/drivers/target_driver.py
"""Minimal target-driver abstraction and factory for non-Ansible targets."""

from abc import ABC, abstractmethod
from typing import Any, Callable, Dict, List


class TargetDriver(ABC):
    """Abstract base class for remote deployment target drivers."""

    @property
    @abstractmethod
    def driver_name(self) -> str:
        """Returns the unique identifier of this target driver."""

    @abstractmethod
    def deploy(
        self,
        device: Dict[str, Any],
        selected_components_data: List[Dict[str, Any]],
        global_vars: Dict[str, Any],
        log_callback: Callable[[str], None],
        test_only: bool = False,
    ) -> bool:
        """Deploys selected components to the target device."""


def get_target_driver(target_type: str, **kwargs: Any) -> TargetDriver:
    """Factory returning the target driver implementation for target_type."""
    normalized = str(target_type or "").strip().lower()
    if normalized == "nixos":
        from drivers.nixos_driver import NixOSTargetDriver

        return NixOSTargetDriver(**kwargs)
    raise ValueError(f"Unsupported target driver type: '{target_type}'")
