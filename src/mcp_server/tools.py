# src/mcp_server/tools.py
"""Transport-agnostic handler facade for all 7 NjordDeploy local MCP tools."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from managers.backup_manager import BackupManager
from managers.ssh_manager import SSHManager
from mcp_server.component_tools import extract_header_fields as _extract_header_fields
from mcp_server.component_tools import (
    handle_create_component_draft,
    handle_get_component,
    handle_list_components,
    handle_validate_component,
)
from mcp_server.deploy_tools import extract_host_port as _extract_host_port
from mcp_server.deploy_tools import (
    handle_execute_deployment,
    handle_inspect_target,
    handle_plan_deployment,
)
from mcp_server.policy import E_NOT_FOUND, McpSecurityPolicy, PlanStore, error_response
from mcp_server.schemas import TOOL_DEFINITIONS

__all__ = ["NjordMcpToolset", "_extract_header_fields", "_extract_host_port"]


class NjordMcpToolset:
    """Handler registry dispatching all 7 NjordDeploy local MCP tools."""

    def __init__(
        self,
        component_manager: Any,
        setup_manager: Any,
        deployment_manager: Any,
        policy: Optional[McpSecurityPolicy] = None,
        plan_store: Optional[PlanStore] = None,
        *,
        ssh_factory: Callable[..., Any] = SSHManager,
        backup_factory: Callable[..., Any] = BackupManager,
        failed_doc_path: Optional[Path] = None,
    ) -> None:
        self.component_mgr = component_manager
        self.setup_mgr = setup_manager
        self.deployment_mgr = deployment_manager
        self.policy = policy or McpSecurityPolicy()
        self.plan_store = plan_store or PlanStore(
            ttl_seconds=self.policy.plan_ttl_seconds
        )
        self._ssh_factory = ssh_factory
        self._backup_factory = backup_factory
        self._failed_doc_path = failed_doc_path

        self._handlers: Dict[str, Callable[[Dict[str, Any]], Dict[str, Any]]] = {
            "njord_list_components": lambda a: handle_list_components(
                a,
                component_mgr=self.component_mgr,
                failed_doc_path=self._failed_doc_path,
            ),
            "njord_get_component": lambda a: handle_get_component(
                a, component_mgr=self.component_mgr
            ),
            "njord_inspect_target": lambda a: handle_inspect_target(
                a,
                policy=self.policy,
                ssh_factory=self._ssh_factory,
                backup_factory=self._backup_factory,
            ),
            "njord_plan_deployment": lambda a: handle_plan_deployment(
                a,
                component_mgr=self.component_mgr,
                policy=self.policy,
                plan_store=self.plan_store,
                ssh_factory=self._ssh_factory,
                backup_factory=self._backup_factory,
            ),
            "njord_execute_deployment": lambda a: handle_execute_deployment(
                a,
                component_mgr=self.component_mgr,
                setup_mgr=self.setup_mgr,
                deployment_mgr=self.deployment_mgr,
                policy=self.policy,
                plan_store=self.plan_store,
            ),
            "njord_validate_component": lambda a: handle_validate_component(
                a,
                component_mgr=self.component_mgr,
                failed_doc_path=self._failed_doc_path,
            ),
            "njord_create_component_draft": lambda a: handle_create_component_draft(
                a,
                component_mgr=self.component_mgr,
                policy=self.policy,
                failed_doc_path=self._failed_doc_path,
            ),
        }

    def list_tools(self) -> List[Dict[str, Any]]:
        """Return MCP tool definitions."""
        return TOOL_DEFINITIONS

    def dispatch_tool(
        self, name: str, arguments: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Dispatch a tool call by name and sanitize the returned envelope."""
        handler = self._handlers.get(name)
        if not handler:
            return error_response(E_NOT_FOUND, f"Unknown MCP tool: '{name}'.")
        args = arguments if isinstance(arguments, dict) else {}
        return self.policy.sanitize_output(handler(args))
