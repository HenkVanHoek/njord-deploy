# src/cli/parser.py
"""CLI argument parsing and command dispatch for NjordDeploy headless mode."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from typing import Any, Callable, Dict, List, Optional

from cli.agent_commands import plan_cli_deployment, validate_component_cli

logger = logging.getLogger("njorddeploy_cli")


def _add_action_arguments(parser: argparse.ArgumentParser) -> None:
    """Register primary CLI action mode flags."""
    action_group = parser.add_argument_group("CLI Action Modes")
    action_group.add_argument(
        "--deploy",
        nargs="?",
        const="DEFAULT",
        metavar="CONFIG_JSON",
        help="Execute deployment. Accepts a config JSON path or uses CLI flags.",
    )
    action_group.add_argument(
        "--inspect",
        action="store_true",
        help="Inspect target host stack, containers, and volume footprint.",
    )
    action_group.add_argument(
        "--backup",
        action="store_true",
        help="Create a point-in-time backup archive of managed volumes.",
    )
    action_group.add_argument(
        "--restore",
        metavar="ARCHIVE_FILENAME",
        help="Restore a backup snapshot archive onto target host.",
    )
    action_group.add_argument(
        "--list-backups",
        action="store_true",
        help="List available backup archives on target host.",
    )
    action_group.add_argument(
        "--scan-stacks",
        action="store_true",
        help="Auto-discover docker-compose stacks on target host filesystem.",
    )
    action_group.add_argument(
        "--example-config",
        action="store_true",
        help="Output sample JSON deployment configuration to stdout.",
    )
    action_group.add_argument(
        "--validate-component",
        metavar="COMPONENT_ID",
        help="Validate a component template, metadata, and Docker/Podman rendering.",
    )


def _add_connection_and_option_arguments(parser: argparse.ArgumentParser) -> None:
    """Register target host connection and deployment/output option flags."""
    conn_group = parser.add_argument_group("Target Host Parameters")
    conn_group.add_argument(
        "--ip", type=str, help="Target host IP address or hostname."
    )
    conn_group.add_argument(
        "--user", type=str, default="root", help="SSH username (default: root)."
    )
    conn_group.add_argument("--password", type=str, default="", help="SSH password.")
    conn_group.add_argument(
        "--port", type=int, default=22, help="SSH port (default: 22)."
    )
    conn_group.add_argument(
        "--stack-dir",
        type=str,
        default="/opt/njorddeploy",
        help="Stack directory (default: /opt/njorddeploy).",
    )

    opt_group = parser.add_argument_group("Deployment & Backup Options")
    opt_group.add_argument(
        "--components",
        type=str,
        help="Comma-separated component IDs (e.g. uptime-kuma,homarr).",
    )
    opt_group.add_argument(
        "--engine",
        type=str,
        choices=["docker", "podman"],
        default="docker",
        help="Container engine (default: docker).",
    )
    opt_group.add_argument(
        "--pause-containers",
        action="store_true",
        help="Pause containers during backup for database consistency.",
    )
    opt_group.add_argument(
        "--dry-run",
        action="store_true",
        help="Plan and validate deployment without modifying the target host.",
    )
    opt_group.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit machine-readable JSON to stdout and route logs to stderr.",
    )


def parse_cli_args(args_list: Optional[List[str]] = None) -> argparse.Namespace:
    """Parse command line arguments for headless CLI operations."""
    parser = argparse.ArgumentParser(
        description="NjordDeploy Headless CLI Runner for automated deployments & ops.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    _add_action_arguments(parser)
    _add_connection_and_option_arguments(parser)
    return parser.parse_args(args_list)


def _split_components(raw_components: Optional[str]) -> Optional[List[str]]:
    if not raw_components:
        return None
    return [c.strip() for c in raw_components.split(",") if c.strip()]


def _dispatch_deploy(runner: Any, args: argparse.Namespace) -> int:
    """Handle --deploy (file or flag-based) with optional --dry-run and --json."""
    config: Dict[str, Any] = {}
    if args.deploy != "DEFAULT" and os.path.exists(args.deploy):
        with open(args.deploy, "r", encoding="utf-8") as handle:
            config = json.load(handle)
    else:
        if not args.ip:
            logger.error("Missing target --ip for deployment.")
            return 1
        config = {
            "target": {
                "ip": args.ip,
                "username": args.user,
                "password": args.password,
                "port": args.port,
            },
            "components": _split_components(args.components) or [],
            "engine": args.engine,
        }

    if args.dry_run:
        plan_res = plan_cli_deployment(runner.component_mgr, config)
        print(json.dumps(plan_res, indent=2))
        return 0 if plan_res.get("ok") else 1

    success = runner.deploy(config, stream_logs=not args.json_output)
    if args.json_output:
        print(
            json.dumps(
                {
                    "ok": success,
                    "mode": "deploy",
                    "components": config.get("components", []),
                },
                indent=2,
            )
        )
    return 0 if success else 1


def _dispatch_target_ops(runner: Any, args: argparse.Namespace) -> Optional[int]:
    """Handle --inspect, --backup, --restore, --list-backups, and --scan-stacks."""
    if not (
        args.inspect
        or args.backup
        or args.restore
        or args.list_backups
        or args.scan_stacks
    ):
        return None

    if not args.ip:
        logger.error("Missing target --ip address.")
        return 1

    if args.inspect:
        res = runner.inspect_stack(
            ip=args.ip,
            username=args.user,
            password=args.password,
            port=args.port,
            stack_dir=args.stack_dir,
        )
        print(json.dumps(res, indent=2))
        return 0 if res.get("status") == "success" else 1

    if args.backup:
        res = runner.backup(
            ip=args.ip,
            username=args.user,
            password=args.password,
            port=args.port,
            stack_dir=args.stack_dir,
            components=_split_components(args.components),
            pause_containers=args.pause_containers,
        )
        print(json.dumps(res, indent=2))
        return 0 if res.get("status") == "success" else 1

    if args.restore:
        res = runner.restore(
            ip=args.ip,
            backup_filename=args.restore,
            username=args.user,
            password=args.password,
            port=args.port,
            stack_dir=args.stack_dir,
            components=_split_components(args.components),
        )
        print(json.dumps(res, indent=2))
        return 0 if res.get("status") == "success" else 1

    if args.list_backups:
        res_list = runner.list_backups(
            ip=args.ip,
            username=args.user,
            password=args.password,
            port=args.port,
            stack_dir=args.stack_dir,
        )
        print(json.dumps(res_list, indent=2))
        return 0

    found = runner.scan_stacks(
        ip=args.ip,
        username=args.user,
        password=args.password,
        port=args.port,
    )
    print(json.dumps(found, indent=2))
    return 0


def run_cli(
    args_list: Optional[List[str]],
    runner_cls: Callable[[], Any],
) -> int:
    """Parse arguments, configure logging, and route CLI actions."""
    args = parse_cli_args(args_list)
    log_stream = sys.stderr if args.json_output else None
    logging.basicConfig(
        stream=log_stream,
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    runner = runner_cls()

    if args.example_config:
        print(json.dumps(runner.get_example_config(), indent=2))
        return 0

    if args.validate_component:
        val_res = validate_component_cli(runner.component_mgr, args.validate_component)
        print(json.dumps(val_res, indent=2))
        return 0 if val_res.get("ok") else 1

    if args.deploy is not None:
        return _dispatch_deploy(runner, args)

    ops_code = _dispatch_target_ops(runner, args)
    if ops_code is not None:
        return ops_code

    logger.error(
        "No valid CLI action specified. Run with --help for usage instructions."
    )
    return 1
