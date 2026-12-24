# src/configurator_app/routes/deployment_routes.py
"""Deployment packaging, async execution, SSE log streaming, evaluation, and logs."""

from __future__ import annotations

import logging
import os
import re
import shlex
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from flask import Flask, Response, jsonify, request

from configurator_app.routes.context import AppContext

ANSI_ESCAPE_RE = re.compile(r"(?:\x1B[@-_]|[\x80-\x9F])[0-?]*[ -/]*[@-~]")
BLOCKING_CONFLICT_TYPES = (
    "Validation:PortConflict:DANGEROUS_NATIVE_PROCESS_CONFLICT",
    "Validation:VolumeConflict:EXISTING_VOLUME_CONFLICT",
    "Validation:PortConflict:UNEXPECTED_DOCKER_CONFLICT",
)


def _handle_start_installation(ctx: AppContext) -> Any:
    """Prepare deployment package and generate unified compose/.env artifacts."""
    # noinspection PyBroadException
    try:
        data = request.get_json(force=True) or {}
        selected_components = data.get("selected_components")
        managed_devices = data.get("devices")
        user_variables = data.get("env_vars", {})

        if not isinstance(selected_components, list) or not isinstance(
            managed_devices, list
        ):
            return jsonify({"error": "Missing or invalid selection or devices"}), 400
        if not isinstance(user_variables, dict):
            user_variables = {}

        success, errors = ctx.setup_manager.prepare_deployment_package(
            selected_components, user_variables, managed_devices
        )
        if not success:
            logging.error(f"Installation preparation failed: {errors}")
            return jsonify({"error": "File generation failed."}), 400

        all_comps = ctx.component_manager.get_all_components()
        selected_data = [c for c in all_comps if c.get("id") in selected_components]
        ctx.component_manager.generate_deployment_artifacts(
            selected_components_data=selected_data,
            global_vars=user_variables,
            output_path=Path(ctx.setup_manager.output_dir),
        )
        return (
            jsonify(
                {
                    "message": "Configuration files generated.",
                    "output_path": str(ctx.setup_manager.output_dir),
                }
            ),
            200,
        )
    except Exception as exc:
        logging.error(f"Installation failed: {exc}", exc_info=True)
        return (
            jsonify({"error": "An unexpected deployment packaging error occurred."}),
            500,
        )


def _handle_deploy_configuration(flask_app: Flask, ctx: AppContext) -> Any:
    """Validate pre-deploy conflicts and launch background deployment thread."""
    data = request.get_json(force=True) or {}
    output_path = data.get("output_path")
    managed_devices = data.get("devices", [])
    if not isinstance(output_path, str) or not isinstance(managed_devices, list):
        return jsonify({"error": "Missing or invalid output_path or devices"}), 400

    components_to_clean = (
        data["components_to_clean"]
        if isinstance(data.get("components_to_clean"), list)
        else []
    )
    components_to_restart = (
        data["components_to_restart"]
        if isinstance(data.get("components_to_restart"), list)
        else []
    )
    analysis_results = (
        data["analysis_results"]
        if isinstance(data.get("analysis_results"), dict)
        else {}
    )
    selected_components_data = (
        data["selected_components_data"]
        if isinstance(data.get("selected_components_data"), list)
        else []
    )
    global_vars = (
        data["global_vars"] if isinstance(data.get("global_vars"), dict) else {}
    )

    first_device: dict[str, Any] = next(iter(managed_devices), {})
    if not first_device:
        return jsonify({"error": "No target device provided for deployment"}), 400

    target_ip = first_device.get("ip", "unknown")
    all_errors = flask_app.map_analysis_to_report_errors(  # type: ignore[attr-defined]
        analysis_results, target_ip
    )
    blocking_errors = [
        err for err in all_errors if err["type"] in BLOCKING_CONFLICT_TYPES
    ]
    if blocking_errors:
        logging.error(
            f"Blocking pre-deployment conflicts: {len(blocking_errors)} errors."
        )
        return (
            jsonify(
                {
                    "error": "Pre-deployment conflicts detected.",
                    "details": "Critical conflicts must be resolved first.",
                    "errors": blocking_errors,
                }
            ),
            400,
        )

    task_id = uuid.uuid4().hex
    non_blocking = [
        err for err in all_errors if err["type"] not in BLOCKING_CONFLICT_TYPES
    ]
    logs_start = [
        f"WARNING/INFO: {err['summary']}. See task status for details."
        for err in non_blocking
    ]
    logs_start.append("Starting deployment process...")

    tasks: dict[str, Any] = flask_app.deployment_tasks  # type: ignore[attr-defined]
    tasks[task_id] = {
        "status": "running",
        "logs": logs_start,
        "errors": non_blocking,
    }

    thread = threading.Thread(
        target=ctx.deployment_manager.start_deployment,
        args=(
            task_id,
            tasks,
            output_path,
            managed_devices,
            components_to_clean,
            components_to_restart,
            selected_components_data,
            global_vars,
        ),
    )
    thread.start()
    return jsonify({"task_id": task_id}), 202


def _build_container_log_command(
    ssh: Any, container_name: str, password: str, is_nixos_target: bool
) -> str:
    """Build the remote shell command for fetching NixOS, Docker, or Podman logs."""
    if is_nixos_target:
        if container_name.startswith("nixsvc:"):
            svc_name = container_name[len("nixsvc:") :].strip()
            quoted_svc = shlex.quote(f"{svc_name}*")
            nginx_arg = "-u nginx " if svc_name == "onlyoffice" else ""
            return f"journalctl -u {quoted_svc} {nginx_arg}-n 150 --no-pager 2>&1"
        clean_ctr = container_name.removeprefix("njorddeploy-")
        quoted_ctr = shlex.quote(clean_ctr)
        quoted_unit = shlex.quote(f"podman-{clean_ctr}")
        return (
            f"podman logs --tail 200 {quoted_ctr} 2>&1 || "
            f"journalctl -u {quoted_unit} -n 150 --no-pager 2>&1"
        )

    from utils.container_engine import ContainerEngine

    engine = ContainerEngine()
    if engine.is_docker:
        exit_code_group, _ = ssh.execute_command(
            "docker ps", lambda x: None, check_exit_code=False
        )
        if exit_code_group == 0:
            return (
                f"CID=$(docker ps -a --filter name={container_name} "
                f"--format '{{{{.ID}}}}' | head -n 1); "
                f'if [ -n "$CID" ]; then docker logs --tail 200 "$CID"; '
                f"else docker logs --tail 200 {container_name}; fi"
            )
        quoted_password = shlex.quote(password)
        return (
            f"echo {quoted_password} | "
            f'sudo -S sh -c "CID=\\$(docker ps -a '
            f"--filter name={container_name} "
            f"--format '{{{{.ID}}}}' "
            f'| head -n 1); if [ -n \\"\\$CID\\" ]; then '
            f'docker logs --tail 200 \\"\\$CID\\"; '
            f'else docker logs --tail 200 {container_name}; fi"'
        )
    return (
        f"CID=$(podman ps -a --filter name={container_name} "
        f"--format '{{{{.ID}}}}' | head -n 1); "
        f'if [ -n "$CID" ]; then podman logs --tail 200 "$CID"; '
        f"else podman logs --tail 200 {container_name}; fi"
    )


def _handle_get_container_logs() -> Any:
    """Retrieve the latest container or NixOS service logs over SSH."""
    # noinspection PyBroadException
    try:
        data = request.get_json(force=True) or {}
        ip_address = data.get("ip")
        username = data.get("username")
        password = data.get("password")
        container_name = data.get("container_name", "njorddeploy-portainer")

        if (
            not isinstance(ip_address, str)
            or not isinstance(username, str)
            or not isinstance(password, str)
            or not isinstance(container_name, str)
        ):
            return (
                jsonify(
                    {
                        "error": (
                            "Missing or invalid IP, username, "
                            "password, or container name"
                        )
                    }
                ),
                400,
            )

        is_nixos_target = (
            str(data.get("target_type") or "standard").strip().lower() == "nixos"
        )
        name_pattern = r"^[a-zA-Z0-9_.:-]+$" if is_nixos_target else r"^[a-zA-Z0-9_-]+$"
        if not re.match(name_pattern, container_name):
            return jsonify({"error": "Invalid container name format."}), 400

        from managers.ssh_manager import SSHManager

        ssh = SSHManager(
            hostname=ip_address,
            username=username,
            password=password,
            allow_auto_add=True,
            load_system_keys=is_nixos_target,
        )
        connected = False
        msg = ""
        for _ in range(3):
            connected, msg = ssh.connect()
            if connected:
                break
            time.sleep(1)

        if not connected:
            return jsonify({"error": f"Failed to connect to host: {msg}"}), 400

        cmd = _build_container_log_command(
            ssh, container_name, password, is_nixos_target
        )
        log_lines: list[str] = []
        exit_code, _stdout = ssh.execute_command(
            cmd, log_lines.append, check_exit_code=False
        )
        ssh.close()

        full_log = ANSI_ESCAPE_RE.sub("", "".join(log_lines))
        full_log = "\n".join(
            line for line in full_log.split("\n") if "[sudo] password for" not in line
        ).strip()

        if not full_log and exit_code != 0:
            return (
                jsonify(
                    {
                        "error": (
                            "Failed to retrieve logs. Container "
                            "may not be running or does not exist."
                        )
                    }
                ),
                404,
            )
        return jsonify({"container_name": container_name, "logs": full_log}), 200
    except Exception as exc:
        logging.error(f"Failed to get container logs: {exc}", exc_info=True)
        return (
            jsonify({"error": "An unexpected error occurred retrieving logs."}),
            500,
        )


def _handle_get_generated_files(ctx: AppContext) -> Any:
    """Retrieve generated compose/.env files safely anchored to app_data_dir."""
    # noinspection PyBroadException
    try:
        data = request.get_json(force=True) or {}
        output_path_str = data.get("output_path")
        if not isinstance(output_path_str, str) or not output_path_str.strip():
            return jsonify({"error": "Missing or invalid output_path"}), 400

        clean_dir = ctx.app_mod.secure_filename(
            os.path.basename(output_path_str.strip())
        )
        if not clean_dir:
            return jsonify({"error": "Invalid output directory"}), 400

        base_dir = ctx.app_mod.get_app_data_dir().resolve()
        target_path = (base_dir / clean_dir).resolve()
        if not target_path.is_relative_to(base_dir):
            return jsonify({"error": "Unauthorized path access"}), 403
        if not target_path.exists() or not target_path.is_dir():
            return jsonify({"error": "Output directory does not exist"}), 404

        raw_selected = data.get("selected_components", [])
        selected_components = (
            [ctx.app_mod.secure_filename(str(c)).lower() for c in raw_selected if c]
            if isinstance(raw_selected, list)
            else []
        )

        files_dict: dict[str, str] = {}
        for file_path in target_path.rglob("*"):
            resolved_file = file_path.resolve()
            if (
                not resolved_file.is_relative_to(target_path)
                or not resolved_file.is_file()
            ):
                continue
            relative_path = resolved_file.relative_to(target_path)
            parts = relative_path.parts
            first_part, *rest_parts = parts
            should_show = (
                first_part != "deployment_state.json"
                if not rest_parts
                else first_part.lower() in selected_components
            )
            if should_show:
                try:
                    files_dict[relative_path.as_posix()] = resolved_file.read_text(
                        encoding="utf-8"
                    )
                except (UnicodeDecodeError, IOError):
                    continue
        return jsonify({"files": files_dict}), 200
    except Exception as exc:
        logging.error(f"Failed to read generated files: {exc}", exc_info=True)
        return jsonify({"error": "An unexpected error occurred reading files."}), 500


def register_deployment_routes(flask_app: Flask, ctx: AppContext) -> None:
    """Register installation, deployment streaming, evaluation, and log routes."""

    @flask_app.route("/start-installation", methods=["POST"])
    def start_installation():
        return _handle_start_installation(ctx)

    @flask_app.route("/deploy-configuration", methods=["POST"])
    def deploy_configuration():
        return _handle_deploy_configuration(flask_app, ctx)

    @flask_app.route("/stream-deployment/<target_task_id>")
    def stream_deployment(target_task_id):
        def generate():
            last_sent_index = 0
            while True:
                task = flask_app.deployment_tasks.get(  # type: ignore[attr-defined]
                    target_task_id
                )
                if not isinstance(task, dict):
                    break
                logs_to_send = task.get("logs", [])[last_sent_index:]
                for log_line in logs_to_send:
                    yield f"data: {log_line}\n\n"
                last_sent_index += len(logs_to_send)
                if task.get("status") != "running":
                    break
                time.sleep(0.5)

        return Response(generate(), mimetype="text/event-stream")

    @flask_app.route("/task-status/<target_task_id>")
    def task_status(target_task_id):
        task = flask_app.deployment_tasks.get(  # type: ignore[attr-defined]
            target_task_id
        )
        if not isinstance(task, dict):
            return jsonify({"error": "Task not found"}), 404
        return jsonify(task)

    @flask_app.route("/api/deployment/<target_task_id>/evaluate", methods=["POST"])
    def evaluate_deployment_task(target_task_id):
        task = flask_app.deployment_tasks.get(  # type: ignore[attr-defined]
            target_task_id
        )
        if not isinstance(task, dict):
            return jsonify({"error": "Deployment task not found"}), 404

        data = request.get_json(force=True) if request.data else {}
        component_name = data.get("component_name", "deployed-stack")
        use_ai = data.get("use_ai", True)

        log_text = "\n".join(task.get("logs", []))
        exit_code = 0 if task.get("status", "failed") == "completed" else 1
        comp_details = ctx.component_manager.get_component_details(component_name)
        first_run_info = (
            comp_details.get("first_run_info")
            if isinstance(comp_details, dict)
            else None
        )
        result = ctx.app_mod.evaluate_deployment(
            component_name=component_name,
            log_text=log_text,
            exit_code=exit_code,
            container_status={"running": exit_code == 0},
            use_ai=use_ai,
            first_run_info=first_run_info,
        )
        return jsonify(result)

    @flask_app.route("/get-container-logs", methods=["POST"])
    def get_container_logs():
        return _handle_get_container_logs()

    @flask_app.route("/get-generated-files", methods=["POST"])
    def get_generated_files():
        return _handle_get_generated_files(ctx)
