# src/managers/deployment_manager.py
import logging
import os
import shutil
import socket
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from utils.resource_utils import get_ssh_key_path, resource_path

_NIXSVC_WEB_UI_DEFAULTS: Dict[str, Tuple[str, int, str]] = {
    "onlyoffice": ("http", 80, ""),
}

try:
    import ansible_runner
except ImportError:
    from unittest.mock import MagicMock

    ansible_runner = MagicMock()
    sys.modules["ansible_runner"] = ansible_runner

logger = logging.getLogger(__name__)


class DeploymentManager:
    """
    Orchestrates the deployment of components to target devices using Ansible.
    Uses the locally generated artifacts as the Single Source of Truth (SST).
    """

    def __init__(self, component_manager: Any):
        """
        Initialize the DeploymentManager.
        """
        self.reader = component_manager
        self.tasks: Dict[str, Any] = {}
        self._docker_prefix: str = "njorddeploy_"

    def start_deployment(
        self,
        task_id: str,
        tasks: Dict[str, Any],
        output_path: str,
        devices: List[Dict[str, Any]],
        components_to_clean: Optional[List[str]] = None,
        components_to_restart: Optional[List[str]] = None,
        selected_components_data: Optional[List[Dict[str, Any]]] = None,
        global_vars: Optional[Dict[str, str]] = None,
    ) -> None:
        """
        Executes the deployment by calling Ansible with the local artifact path.
        Now safely accepts additional configuration flags from the UI.
        """
        # Ensure default values if none are provided
        components_to_clean = components_to_clean or []
        components_to_restart = components_to_restart or []
        selected_components_data = selected_components_data or []
        global_vars = global_vars or {}

        runner: Any = None
        self.tasks[task_id] = tasks[task_id]
        self.tasks[task_id]["status"] = "running"

        # Base directory for Ansible execution (project root) resolved via resource path
        project_root = str(resource_path(""))
        playbook_path = str(resource_path("ansible/playbook.yml"))

        for device in devices:
            ip = device.get("ip", "unknown")
            ssh_user = device.get("username", os.getenv("SSH_USER", "admin"))
            ssh_password = device.get("password")

            self.tasks[task_id]["logs"].append(f"Deploying unified config to {ip}...")

            if components_to_clean:
                self.tasks[task_id]["logs"].append(
                    f"INFO: Scheduled for clean install: "
                    f"{', '.join(components_to_clean)}"
                )
            if components_to_restart:
                self.tasks[task_id]["logs"].append(
                    f"INFO: Scheduled for post-install restart: "
                    f"{', '.join(components_to_restart)}"
                )

            # noinspection PyBroadException
            try:
                target_type = (
                    str(
                        device.get("target_type")
                        or global_vars.get("TARGET_TYPE")
                        or ""
                    )
                    .strip()
                    .lower()
                )
                if target_type == "nixos":
                    from drivers.target_driver import get_target_driver

                    driver = get_target_driver("nixos", component_reader=self.reader)
                    ok = driver.deploy(
                        device=device,
                        selected_components_data=selected_components_data,
                        global_vars=global_vars,
                        log_callback=self.tasks[task_id]["logs"].append,
                        test_only=bool(
                            device.get("test_only")
                            or global_vars.get("NIXOS_TEST_ONLY")
                        ),
                    )
                    if ok:
                        self._populate_nixos_service_links(
                            task_id=task_id,
                            host_ip=str(ip),
                            selected_components_data=selected_components_data,
                            global_vars=global_vars,
                        )
                    else:
                        self.tasks[task_id]["status"] = "failed"
                    continue

                # Map component IDs to actual docker service names for Ansible tasks
                mapped_clean = []
                for c_id in components_to_clean:
                    if hasattr(self.reader, "get_docker_service_name"):
                        svc_name = self.reader.get_docker_service_name(c_id)
                        if isinstance(svc_name, str):
                            mapped_clean.append(svc_name)
                        else:
                            mapped_clean.append(c_id)
                    else:
                        mapped_clean.append(c_id)

                mapped_restart = []
                for c_id in components_to_restart:
                    if hasattr(self.reader, "get_docker_service_name"):
                        svc_name = self.reader.get_docker_service_name(c_id)
                        if isinstance(svc_name, str):
                            mapped_restart.append(svc_name)
                        else:
                            mapped_restart.append(c_id)
                    else:
                        mapped_restart.append(c_id)

                # Determine active container engine
                from utils.container_engine import get_configured_engine

                active_engine = (
                    global_vars.get("CONTAINER_ENGINE")
                    or device.get("container_engine")
                    or get_configured_engine()
                )

                # Check if any selected component requires root privileges under Podman
                is_rootful_req = any(
                    comp_data.get("requires_root") is True
                    or comp_data.get("podman_mode") == "rootful"
                    for comp_data in selected_components_data
                )
                podman_rootful = bool(
                    global_vars.get("PODMAN_ROOTFUL")
                    or device.get("podman_rootful")
                    or is_rootful_req
                )

                # Prepare extravars for Ansible
                extravars = {
                    "ansible_user": ssh_user,
                    "ansible_remote_tmp": "~/.ansible/tmp",
                    "local_output_path": str(Path(output_path).resolve()),
                    "components_to_clean": mapped_clean,
                    "components_to_restart": mapped_restart,
                    "selected_components_data": selected_components_data,
                    "global_vars": global_vars,
                    "container_engine": active_engine,
                    "podman_rootful": podman_rootful,
                    "skip_engine_provisioning": bool(
                        global_vars.get("SKIP_ENGINE_PROVISIONING")
                        or device.get("skip_engine_provisioning")
                    ),
                }

                rootful_suffix = (
                    " (Rootful mode)"
                    if (active_engine == "podman" and podman_rootful)
                    else ""
                )
                self.tasks[task_id]["logs"].append(
                    f"INFO: Using container engine: {active_engine.upper()}"
                    f"{rootful_suffix}"
                )

                key_file = get_ssh_key_path()
                if key_file.exists():
                    extravars["ansible_ssh_private_key_file"] = str(key_file)
                # Add password if we have it from the UI,
                # otherwise Ansible assumes SSH keys
                if ssh_password:
                    extravars["ansible_password"] = ssh_password
                    extravars["ansible_become_password"] = ssh_password

                # Prevent host key checking errors and handle transient drops
                extravars["ansible_ssh_retries"] = 3
                extravars["ansible_ssh_common_args"] = (
                    "-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null "
                    "-o GlobalKnownHostsFile=/dev/null -o IdentitiesOnly=yes "
                    "-o ControlMaster=auto -o ControlPersist=60s "
                    "-o ServerAliveInterval=15 -o ServerAliveCountMax=4 "
                    "-o ConnectTimeout=30"
                )

                # Private Container Registry credentials (GHCR / Forgejo)
                reg_server = (
                    global_vars.get("REGISTRY_SERVER")
                    or device.get("registry_server")
                    or os.environ.get("NJORD_REGISTRY_SERVER", "")
                )
                reg_user = (
                    global_vars.get("REGISTRY_USERNAME")
                    or device.get("registry_username")
                    or os.environ.get("NJORD_REGISTRY_USERNAME", "")
                )
                reg_pass = (
                    global_vars.get("REGISTRY_PASSWORD")
                    or device.get("registry_password")
                    or os.environ.get("NJORD_REGISTRY_PASSWORD", "")
                )
                if reg_server and reg_user and reg_pass:
                    extravars["registry_server"] = str(reg_server).strip()
                    extravars["registry_username"] = str(reg_user).strip()
                    extravars["registry_password"] = str(reg_pass).strip()
                    reg_ip = (
                        global_vars.get("REGISTRY_IP")
                        or device.get("registry_ip")
                        or os.environ.get("NJORD_REGISTRY_IP", "")
                    )
                    if not reg_ip:
                        # noinspection PyBroadException
                        try:
                            resolved = socket.gethostbyname(str(reg_server).strip())
                            if resolved and not resolved.startswith("127."):
                                reg_ip = resolved
                        except Exception:  # nosec B110
                            pass
                    if reg_ip:
                        extravars["registry_ip"] = str(reg_ip).strip()
                    self.tasks[task_id]["logs"].append(
                        f"INFO: Private registry auth configured for: {reg_server}"
                    )

                # Log deployment manifest and docker-compose.yml contents
                out_path_obj = Path(output_path)
                if out_path_obj.exists():
                    file_list = [
                        str(p.relative_to(out_path_obj))
                        for p in out_path_obj.rglob("*")
                        if p.is_file()
                    ]
                    self.tasks[task_id]["logs"].append(
                        f"MANIFEST: Transferring {len(file_list)} files to "
                        f"target /opt/njorddeploy: {', '.join(file_list)}"
                    )
                    compose_file = out_path_obj / "docker-compose.yml"
                    if compose_file.exists():
                        try:
                            compose_text = compose_file.read_text(encoding="utf-8")
                            self.tasks[task_id]["logs"].append(
                                "MANIFEST: Target docker-compose.yml contents:"
                            )
                            for line in compose_text.splitlines():
                                self.tasks[task_id]["logs"].append(f"  {line}")
                        except Exception as read_ex:
                            logger.warning(
                                f"Could not read compose file manifest: {read_ex}"
                            )

                processed_events: set[str] = set()

                def handle_single_event(evt: Dict[str, Any]) -> bool:
                    event_uuid = evt.get("uuid")
                    if not event_uuid:
                        event_uuid = str(len(processed_events))
                    if event_uuid in processed_events:
                        return True
                    processed_events.add(event_uuid)

                    event_name = evt.get("event")
                    event_data = evt.get("event_data", {})

                    if event_name == "runner_on_ok":
                        task_name = event_data.get("task", "Unknown Task")
                        self.tasks[task_id]["logs"].append(f"OK: {task_name}")

                        # Catch warnings embedded in the task result
                        res = event_data.get("res", {})
                        if isinstance(res, dict):
                            stdout_val = res.get("stdout")
                            if isinstance(stdout_val, str) and stdout_val.strip():
                                for line in stdout_val.strip().splitlines():
                                    self.tasks[task_id]["logs"].append(
                                        f"STDOUT [{task_name}]: {line}"
                                    )
                            if (
                                "msg" in res
                                and str(res["msg"]).strip()
                                # Filter out generic/expected non-error indicators
                                and str(res["msg"]) != "All items completed"
                                and "HTTP Error 304" not in str(res["msg"])
                                and "non-zero return code" not in str(res["msg"])
                            ):
                                self.tasks[task_id]["logs"].append(
                                    f"DEBUG: {res['msg']}"
                                )
                            for warning_msg in res.get("warnings", []):
                                self.tasks[task_id]["logs"].append(
                                    f"WARN: [{task_name}] {warning_msg}"
                                )

                    elif event_name == "runner_on_item_ok":
                        res = event_data.get("res", {})
                        if isinstance(res, dict):
                            if (
                                "msg" in res
                                and str(res["msg"]).strip()
                                and "HTTP Error 304" not in str(res["msg"])
                                and "non-zero return code" not in str(res["msg"])
                            ):
                                self.tasks[task_id]["logs"].append(
                                    f"DEBUG: {res['msg']}"
                                )

                    elif event_name in [
                        "runner_on_failed",
                        "runner_on_unreachable",
                        "runner_on_item_failed",
                    ]:
                        res = event_data.get("res", {})
                        err_msg = res.get("msg", "Unknown error")
                        self.tasks[task_id]["logs"].append(f"FAILED: {err_msg}")

                        # Catch detailed shell outputs or tracebacks
                        if isinstance(res, dict):
                            stderr = res.get("stderr")
                            if stderr:
                                self.tasks[task_id]["logs"].append(
                                    f"FAILED_STDERR: {stderr}"
                                )

                            module_stderr = res.get("module_stderr")
                            if module_stderr:
                                self.tasks[task_id]["logs"].append(
                                    f"MODULE_STDERR: {module_stderr}"
                                )

                            results = res.get("results")
                            if isinstance(results, list):
                                for r in results:
                                    if isinstance(r, dict) and r.get("failed", False):
                                        sub_msg = (
                                            r.get("msg")
                                            or r.get("stderr")
                                            or "Sub-task failed"
                                        )
                                        self.tasks[task_id]["logs"].append(
                                            f"SUB_FAILED: {sub_msg}"
                                        )

                        if "errors" not in self.tasks[task_id]:
                            self.tasks[task_id]["errors"] = []

                        task_name = event_data.get("task", "Unknown Task")
                        event_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

                        # Gather detailed reasons for failure
                        details_list = [err_msg]
                        if isinstance(res, dict):
                            stderr_val = res.get("stderr")
                            if stderr_val:
                                details_list.append(f"stderr: {stderr_val}")

                            m_stderr = res.get("module_stderr")
                            if m_stderr:
                                details_list.append(f"module_stderr: {m_stderr}")

                            results_val = res.get("results")
                            if isinstance(results_val, list):
                                for r in results_val:
                                    if isinstance(r, dict) and r.get("failed", False):
                                        sub_m = (
                                            r.get("msg")
                                            or r.get("stderr")
                                            or "Sub-task failed"
                                        )
                                        details_list.append(f"sub_failed: {sub_m}")

                        details_str = " | ".join(details_list)

                        # Try to identify related component
                        component_id = "N/A"
                        if selected_components_data:
                            for comp in selected_components_data:
                                comp_id = comp.get("id", "")
                                if comp_id and (
                                    comp_id in task_name
                                    or comp_id.lower() in task_name.lower()
                                ):
                                    component_id = comp_id
                                    break

                        err_type = (
                            f"Ansible:{event_name.replace('runner_on_', '').upper()}"
                        )
                        self.tasks[task_id]["errors"].append(
                            {
                                "type": err_type,
                                "summary": f"Ansible task failed: {task_name}",
                                "details": details_str,
                                "component_id": component_id,
                                "timestamp": event_ts,
                            }
                        )

                    # Catch standalone global warnings
                    elif event_name == "warning":
                        warn_msg = event_data.get("warning", "")
                        if warn_msg:
                            self.tasks[task_id]["logs"].append(f"WARN: {warn_msg}")
                    return True

                # Execute Ansible and pass the local path and new flags as variables
                try:

                    Path(project_root, "artifacts").mkdir(parents=True, exist_ok=True)

                    runner = ansible_runner.run(
                        private_data_dir=project_root,
                        playbook=playbook_path,
                        inventory={"all": {"hosts": {ip: {}}}},
                        extravars=extravars,
                        quiet=False,
                        event_handler=handle_single_event,
                    )

                    if hasattr(runner, "events") and runner.events:
                        for event in runner.events:
                            handle_single_event(event)

                    if runner.status == "successful":
                        self.tasks[task_id]["logs"].append(
                            f"SUCCESS: Node {ip} deployed successfully."
                        )
                    else:
                        self.tasks[task_id]["status"] = "failed"
                        self.tasks[task_id]["logs"].append(
                            f"ERROR: Deployment to {ip} did not complete successfully."
                        )

                        # Extract raw Ansible/runner stdout console to
                        # capture global crashes
                        # like Out of Memory (OOM) or syntax/process compilation issues.
                        if hasattr(runner, "stdout") and runner.stdout:
                            # noinspection PyBroadException
                            try:
                                runner.stdout.seek(0)
                                stdout_content = runner.stdout.read()
                                if stdout_content:
                                    self.tasks[task_id]["logs"].append(
                                        "--- GLOBAL ANSIBLE CONSOLE OUTPUT ---"
                                    )
                                    # Grab the last few lines of the raw process stdout
                                    raw_lines = stdout_content.splitlines()
                                    last_lines = (
                                        raw_lines[-20:]
                                        if len(raw_lines) > 20
                                        else raw_lines
                                    )
                                    for line in last_lines:
                                        clean_line = line.strip()
                                        if clean_line:
                                            self.tasks[task_id]["logs"].append(
                                                f"CONSOLE: {clean_line}"
                                            )
                            except Exception as read_err:
                                logger.error(
                                    f"Failed to read runner stdout: {read_err}"
                                )
                finally:
                    # Cleanup sensitive/temporary Ansible files from disk
                    p_root = Path(project_root)
                    extravars_file = p_root / "env" / "extravars"
                    hosts_file = p_root / "inventory" / "hosts.json"
                    artifacts_dir = p_root / "artifacts"

                    if extravars_file.exists():
                        # noinspection PyBroadException
                        try:
                            extravars_file.unlink()
                        except Exception as ex_vars:
                            logger.error(f"Failed to delete extravars: {ex_vars}")

                    if hosts_file.exists():
                        # noinspection PyBroadException
                        try:
                            hosts_file.unlink()
                        except Exception as ex_hosts:
                            logger.error(f"Failed to delete hosts: {ex_hosts}")

                    if runner:
                        config = getattr(runner, "config", None)
                        artifact_dir_path = getattr(config, "artifact_dir", None)
                        if isinstance(artifact_dir_path, str):
                            specific_artifact_dir = Path(artifact_dir_path)
                            if specific_artifact_dir.exists():
                                # noinspection PyBroadException
                                try:
                                    shutil.rmtree(specific_artifact_dir)
                                except Exception as ex_rm:
                                    logger.error(
                                        "Failed to delete specific artifacts: "
                                        f"{ex_rm}"
                                    )

                    if artifacts_dir.exists():
                        # noinspection PyBroadException
                        try:
                            # Only delete root artifacts directory if it is empty
                            if not any(artifacts_dir.iterdir()):
                                artifacts_dir.rmdir()
                        except Exception:  # nosec B110
                            pass

            except Exception as e:
                logger.error(f"Ansible execution error: {e}")
                self.tasks[task_id]["logs"].append(f"FATAL: {str(e)}")
                self.tasks[task_id]["status"] = "failed"

        if self.tasks[task_id]["status"] != "failed":
            self.tasks[task_id]["status"] = "completed"
            self.tasks[task_id]["logs"].append(
                "--- Global deployment sequence finished successfully ---"
            )
        else:
            if "errors" not in self.tasks[task_id]:
                self.tasks[task_id]["errors"] = []
            if not any(
                err.get("type", "").startswith("Ansible:")
                for err in self.tasks[task_id]["errors"]
            ):
                timestamp_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                self.tasks[task_id]["errors"].append(
                    {
                        "type": "Ansible:Deployment:Failure",
                        "summary": "Deployment failed",
                        "details": (
                            "The deployment sequence failed. See the console logs "
                            "for detailed execution output."
                        ),
                        "component_id": "N/A",
                        "timestamp": timestamp_str,
                    }
                )

        # Update the final status in the shared dictionary so the UI polling sees it
        tasks[task_id] = self.tasks[task_id]

    def _populate_nixos_service_links(
        self,
        task_id: str,
        host_ip: str,
        selected_components_data: List[Dict[str, Any]],
        global_vars: Dict[str, Any],
    ) -> None:
        """Builds Access Your Services links for deployed NixOS components."""
        links: List[Dict[str, str]] = list(
            self.tasks[task_id].get("service_links") or []
        )
        seen_urls = {entry.get("url") for entry in links if isinstance(entry, dict)}

        for comp in selected_components_data:
            if not isinstance(comp, dict) or not comp.get("id"):
                continue
            comp_id = str(comp["id"])
            if comp_id.startswith("nixpkg:"):
                continue

            if comp_id.startswith("nixsvc:"):
                svc_id = comp_id[len("nixsvc:") :].strip()
                nix_default = _NIXSVC_WEB_UI_DEFAULTS.get(svc_id)
                if nix_default is not None:
                    proto, default_port, ui_path = nix_default
                    url = f"{proto}://{host_ip}:{default_port}{ui_path}"
                    if url not in seen_urls:
                        seen_urls.add(url)
                        links.append(
                            {
                                "name": str(comp.get("name") or svc_id),
                                "url": url,
                            }
                        )
                continue

            details = (
                self.reader.get_component_details(comp_id)
                if hasattr(self.reader, "get_component_details")
                else None
            )
            meta = details if isinstance(details, dict) else {}
            ui_port_var = meta.get("ui_port_variable") or comp.get("ui_port_variable")
            port: Any = None
            if isinstance(ui_port_var, str) and ui_port_var:
                port = global_vars.get(ui_port_var)
                if not port and hasattr(self.reader, "get_component_variables"):
                    for vdef in self.reader.get_component_variables(comp_id):
                        if vdef.get("id") == ui_port_var:
                            port = vdef.get("default")
                            break
                if not port and ui_port_var.strip().isdigit():
                    port = ui_port_var.strip()
            if not port:
                continue

            proto = str(meta.get("protocol") or comp.get("protocol") or "http")
            raw_path = str(
                meta.get("ui_path")
                or comp.get("ui_path")
                or ("/admin" if comp_id == "pi-hole" else "")
            )
            clean_path = f"/{raw_path.lstrip('/')}" if raw_path else ""
            url = f"{proto}://{host_ip}:{port}{clean_path}"
            if url not in seen_urls:
                seen_urls.add(url)
                links.append(
                    {
                        "name": str(meta.get("name") or comp.get("name") or comp_id),
                        "url": url,
                    }
                )

        self.tasks[task_id]["service_links"] = links
