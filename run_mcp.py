#!/usr/bin/env python3
# run_mcp.py
"""Local stdio MCP server entrypoint for NjordDeploy.

Usage:
    python3 run_mcp.py
    python3 run_mcp.py --allow-deploy
    python3 run_mcp.py --allow-component-write

By default, all mutating tools (deployment execution and component draft writes)
are disabled (fail-closed). Logs are routed strictly to stderr so stdout remains
clean for JSON-RPC 2.0 MCP frames.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import List, Optional

_src_dir = str(Path(__file__).resolve().parent / "src")
if _src_dir not in sys.path:
    sys.path.insert(0, _src_dir)

from managers.component_manager import ComponentManager  # noqa: E402
from managers.deployment_manager import DeploymentManager  # noqa: E402
from managers.setup_manager import SetupManager  # noqa: E402
from mcp_server.policy import McpSecurityPolicy  # noqa: E402
from mcp_server.server import NjordMcpServer  # noqa: E402
from mcp_server.tools import NjordMcpToolset  # noqa: E402
from utils.resource_utils import (  # noqa: E402
    get_app_data_dir,
    get_components_paths,
    get_project_version,
    seed_user_components_if_needed,
)


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    """Parse CLI arguments for the local stdio MCP server."""
    parser = argparse.ArgumentParser(
        description="NjordDeploy local stdio MCP server (fail-closed by default)."
    )
    parser.add_argument(
        "--allow-deploy",
        action="store_true",
        default=None,
        help="Opt-in to enable njord_execute_deployment after plan confirmation.",
    )
    parser.add_argument(
        "--allow-component-write",
        action="store_true",
        default=None,
        help="Opt-in to enable njord_create_component_draft local writes.",
    )
    parser.add_argument(
        "--plan-ttl",
        type=int,
        default=600,
        help="Deployment plan validity in seconds (default: 600).",
    )
    return parser.parse_args(argv)


def build_server(argv: Optional[List[str]] = None) -> NjordMcpServer:
    """Instantiate managers, policy, toolset, and MCP server."""
    args = parse_args(argv)
    seed_user_components_if_needed()
    metadata_path, templates_path = get_components_paths()
    component_mgr = ComponentManager(
        metadata_file_path=str(metadata_path),
        templates_path=str(templates_path),
    )
    setup_mgr = SetupManager(
        component_mgr.reader, output_dir=get_app_data_dir() / "output"
    )
    deployment_mgr = DeploymentManager(component_manager=component_mgr)
    policy = McpSecurityPolicy.from_env(
        allow_deploy=args.allow_deploy,
        allow_component_write=args.allow_component_write,
        plan_ttl_seconds=args.plan_ttl,
    )
    toolset = NjordMcpToolset(
        component_manager=component_mgr,
        setup_manager=setup_mgr,
        deployment_manager=deployment_mgr,
        policy=policy,
    )
    return NjordMcpServer(toolset=toolset, server_version=get_project_version())


def main(argv: Optional[List[str]] = None) -> int:
    """Run the local stdio MCP server until EOF."""
    logging.basicConfig(
        stream=sys.stderr,
        level=logging.WARNING,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    server = build_server(argv)
    server.serve_stdio()
    return 0


if __name__ == "__main__":
    sys.exit(main())
