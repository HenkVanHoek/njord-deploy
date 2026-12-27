# src/cli/ops_commands.py
"""Target SSH inspection, backup, restore, and stack discovery CLI operations."""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger("njorddeploy_cli")


def _connect_target(
    ssh_factory: Callable[..., Any],
    ip: str,
    username: str,
    password: str,
    port: int,
) -> tuple[Optional[Any], str]:
    """Open an SSH session to a target host and return (ssh_or_None, message)."""
    ssh = ssh_factory(
        hostname=ip,
        username=username,
        password=password,
        port=port,
        allow_auto_add=True,
        load_system_keys=False,
    )
    connected, msg = ssh.connect()
    if not connected:
        logger.error("SSH connection failed: %s", msg)
        return None, str(msg)
    return ssh, str(msg)


def run_inspect_stack(
    ssh_factory: Callable[..., Any],
    backup_factory: Callable[..., Any],
    *,
    ip: str,
    username: str = "root",
    password: str = "",  # nosec B107
    port: int = 22,
    stack_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Inspect docker-compose services and volume storage footprint on target."""
    ssh, msg = _connect_target(ssh_factory, ip, username, password, port)
    if ssh is None:
        return {"status": "error", "message": msg}
    backup_mgr = backup_factory(project_config_dir=stack_dir or "/opt/njorddeploy")
    return backup_mgr.inspect_target(ssh, project_config_dir=stack_dir)


def run_backup(
    ssh_factory: Callable[..., Any],
    backup_factory: Callable[..., Any],
    *,
    ip: str,
    username: str = "root",
    password: str = "",  # nosec B107
    port: int = 22,
    stack_dir: Optional[str] = None,
    components: Optional[List[str]] = None,
    pause_containers: bool = False,
) -> Dict[str, Any]:
    """Create a timestamped point-in-time backup archive on target."""
    ssh, msg = _connect_target(ssh_factory, ip, username, password, port)
    if ssh is None:
        return {"status": "error", "message": msg}
    backup_mgr = backup_factory(project_config_dir=stack_dir or "/opt/njorddeploy")
    return backup_mgr.create_backup(
        ssh,
        selected_components=components,
        pause_containers=pause_containers,
        project_config_dir=stack_dir,
        log_callback=lambda m: logger.info("[BACKUP] %s", m.strip()),
    )


def run_restore(
    ssh_factory: Callable[..., Any],
    backup_factory: Callable[..., Any],
    *,
    ip: str,
    backup_filename: str,
    username: str = "root",
    password: str = "",  # nosec B107
    port: int = 22,
    stack_dir: Optional[str] = None,
    components: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Restore a backup archive onto the target server."""
    ssh, msg = _connect_target(ssh_factory, ip, username, password, port)
    if ssh is None:
        return {"status": "error", "message": msg}
    backup_mgr = backup_factory(project_config_dir=stack_dir or "/opt/njorddeploy")
    return backup_mgr.restore_backup(
        ssh,
        backup_filename=backup_filename,
        selected_components=components,
        restart_after=True,
        project_config_dir=stack_dir,
        log_callback=lambda m: logger.info("[RESTORE] %s", m.strip()),
    )


def run_list_backups(
    ssh_factory: Callable[..., Any],
    backup_factory: Callable[..., Any],
    *,
    ip: str,
    username: str = "root",
    password: str = "",  # nosec B107
    port: int = 22,
    stack_dir: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """List available backup archives on target host."""
    ssh, _ = _connect_target(ssh_factory, ip, username, password, port)
    if ssh is None:
        return []
    backup_mgr = backup_factory(project_config_dir=stack_dir or "/opt/njorddeploy")
    return backup_mgr.list_backups(ssh, project_config_dir=stack_dir)


def run_scan_stacks(
    ssh_factory: Callable[..., Any],
    backup_factory: Callable[..., Any],
    *,
    ip: str,
    username: str = "root",
    password: str = "",  # nosec B107
    port: int = 22,
) -> List[Dict[str, str]]:
    """Scan target host filesystem for existing docker-compose stacks."""
    ssh, _ = _connect_target(ssh_factory, ip, username, password, port)
    if ssh is None:
        return []
    backup_mgr = backup_factory()
    return backup_mgr.discover_compose_files(ssh)
