# src/cli/runner.py
"""Headless CLI runner for NjordDeploy.

Enables programmatic deployment orchestration, disaster recovery backups,
volume restoration, and stack inspection directly from the terminal or CI/CD.
"""

from __future__ import annotations

import logging
import sys
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from cli.ops_commands import (
    run_backup,
    run_inspect_stack,
    run_list_backups,
    run_restore,
    run_scan_stacks,
)
from cli.parser import parse_cli_args, run_cli
from managers.backup_manager import BackupManager
from managers.component_manager import ComponentManager
from managers.deployment_manager import DeploymentManager
from managers.setup_manager import SetupManager
from managers.ssh_manager import SSHManager
from utils.container_engine import get_configured_engine
from utils.resource_utils import (
    get_app_data_dir,
    get_components_paths,
    seed_user_components_if_needed,
)

logger = logging.getLogger("njorddeploy_cli")

__all__ = ["NjordCliRunner", "main", "parse_cli_args"]


class NjordCliRunner:
    """Headless CLI orchestration engine for NjordDeploy."""

    def __init__(self) -> None:
        """Initializes core managers."""
        seed_user_components_if_needed()
        metadata_path_obj, templates_path_obj = get_components_paths()
        self.component_mgr = ComponentManager(
            metadata_file_path=str(metadata_path_obj),
            templates_path=str(templates_path_obj),
        )
        output_dir = get_app_data_dir() / "output"
        self.setup_mgr = SetupManager(self.component_mgr.reader, output_dir=output_dir)
        self.deployment_mgr = DeploymentManager(component_manager=self.component_mgr)

    def _resolve_deploy_context(
        self, config: Dict[str, Any]
    ) -> Optional[
        Tuple[List[Dict[str, Any]], List[str], List[Dict[str, Any]], Dict[str, str]]
    ]:
        """Validate target devices, component IDs, and global vars for deployment."""
        devices: List[Dict[str, Any]] = []
        if "devices" in config and isinstance(config["devices"], list):
            devices = config["devices"]
        elif "target" in config and isinstance(config["target"], dict):
            devices = [config["target"]]

        if not devices:
            logger.error("No target device specified in configuration.")
            return None

        first_device = next(iter(devices), {})
        logger.info(
            "Target host for headless deployment: %s", first_device.get("ip", "unknown")
        )

        selected_ids: List[str] = (
            config.get("components") or config.get("selected_components") or []
        )
        if not selected_ids:
            logger.error("No components selected for deployment.")
            return None

        logger.info(
            "Selected components (%d): %s", len(selected_ids), ", ".join(selected_ids)
        )

        all_components = self.component_mgr.get_all_components()
        valid_ids = {c.get("id") for c in all_components if "id" in c}
        invalid_ids = [c for c in selected_ids if c not in valid_ids]
        if invalid_ids:
            logger.error("Unknown component IDs requested: %s", ", ".join(invalid_ids))
            return None

        selected_data = [c for c in all_components if c.get("id") in selected_ids]
        global_vars: Dict[str, str] = (
            config.get("env_vars") or config.get("global_vars") or {}
        )
        engine_type = (
            config.get("engine")
            or global_vars.get("CONTAINER_ENGINE")
            or get_configured_engine()
        )
        global_vars["CONTAINER_ENGINE"] = engine_type
        return devices, selected_ids, selected_data, global_vars

    def deploy(
        self,
        config: Dict[str, Any],
        stream_logs: bool = True,
        log_callback: Optional[Callable[[str], None]] = None,
    ) -> bool:
        """Executes a headless deployment from a configuration dictionary."""
        resolved = self._resolve_deploy_context(config)
        if resolved is None:
            return False
        devices, selected_ids, selected_data, global_vars = resolved
        first_device = next(iter(devices), {})
        target_ip = first_device.get("ip", "unknown")

        logger.info("Generating deployment templates and docker-compose.yml...")
        success, prep_errors = self.setup_mgr.prepare_deployment_package(
            selected_ids, global_vars, devices
        )
        if not success:
            logger.error("Deployment preparation failed: %s", prep_errors)
            return False

        output_path = Path(self.setup_mgr.output_dir)
        self.component_mgr.generate_deployment_artifacts(
            selected_components_data=selected_data,
            global_vars=global_vars,
            output_path=output_path,
        )

        task_id = uuid.uuid4().hex
        tasks: Dict[str, Any] = {
            task_id: {
                "status": "running",
                "logs": [f"Initializing headless deployment ({task_id})..."],
                "errors": [],
            }
        }
        logger.info("Starting Ansible deployment task: %s", task_id)
        self.deployment_mgr.start_deployment(
            task_id=task_id,
            tasks=tasks,
            output_path=str(output_path),
            devices=devices,
            components_to_clean=config.get("components_to_clean", []),
            components_to_restart=config.get("components_to_restart", []),
            selected_components_data=selected_data,
            global_vars=global_vars,
        )

        task_record = tasks.get(task_id, {})
        for log_line in task_record.get("logs", []):
            if stream_logs:
                print(f"[DEPLOY] {log_line}")
            if log_callback:
                log_callback(log_line)

        final_status = task_record.get("status")
        if final_status == "completed":
            logger.info("HEADLESS DEPLOYMENT COMPLETED SUCCESSFULLY!")
            logger.info("Target: %s | Components: %d", target_ip, len(selected_ids))
            return True

        logger.error("Deployment failed with status: %s", final_status)
        return False

    def inspect_stack(
        self,
        ip: str,
        username: str = "root",
        password: str = "",  # nosec B107
        port: int = 22,
        stack_dir: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Inspects docker-compose services and volume storage footprint."""
        return run_inspect_stack(
            SSHManager,
            BackupManager,
            ip=ip,
            username=username,
            password=password,
            port=port,
            stack_dir=stack_dir,
        )

    def backup(
        self,
        ip: str,
        username: str = "root",
        password: str = "",  # nosec B107
        port: int = 22,
        stack_dir: Optional[str] = None,
        components: Optional[List[str]] = None,
        pause_containers: bool = False,
    ) -> Dict[str, Any]:
        """Creates a timestamped point-in-time backup archive."""
        return run_backup(
            SSHManager,
            BackupManager,
            ip=ip,
            username=username,
            password=password,
            port=port,
            stack_dir=stack_dir,
            components=components,
            pause_containers=pause_containers,
        )

    def restore(
        self,
        ip: str,
        backup_filename: str,
        username: str = "root",
        password: str = "",  # nosec B107
        port: int = 22,
        stack_dir: Optional[str] = None,
        components: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Restores a backup archive onto the target server."""
        return run_restore(
            SSHManager,
            BackupManager,
            ip=ip,
            backup_filename=backup_filename,
            username=username,
            password=password,
            port=port,
            stack_dir=stack_dir,
            components=components,
        )

    def list_backups(
        self,
        ip: str,
        username: str = "root",
        password: str = "",  # nosec B107
        port: int = 22,
        stack_dir: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Lists available backup archives on target host."""
        return run_list_backups(
            SSHManager,
            BackupManager,
            ip=ip,
            username=username,
            password=password,
            port=port,
            stack_dir=stack_dir,
        )

    def scan_stacks(
        self,
        ip: str,
        username: str = "root",
        password: str = "",  # nosec B107
        port: int = 22,
    ) -> List[Dict[str, str]]:
        """Scans target host filesystem for existing docker-compose stacks."""
        return run_scan_stacks(
            SSHManager,
            BackupManager,
            ip=ip,
            username=username,
            password=password,
            port=port,
        )

    @staticmethod
    def get_example_config() -> Dict[str, Any]:
        """Generates a sample JSON configuration for headless deployment."""
        return {
            "target": {
                "ip": "192.168.178.31",
                "username": "root",
                "password": "",  # nosec B105
                "port": 22,
            },
            "components": ["uptime-kuma", "homarr", "portainer"],
            "env_vars": {
                "GLOBAL_DOMAIN": "local.home",
                "CONTAINER_ENGINE": "docker",
            },
            "engine": "docker",
            "components_to_clean": [],
            "components_to_restart": [],
        }


def main(args_list: Optional[List[str]] = None) -> int:
    """Main CLI execution router."""
    return run_cli(args_list, runner_cls=NjordCliRunner)


if __name__ == "__main__":
    sys.exit(main())
