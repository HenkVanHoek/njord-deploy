# src/configurator_app/routes/backup_routes.py
"""Transactional volume backup discovery, inspect, create, restore, and download."""

from __future__ import annotations

import logging
import os
import re
from typing import Any

from flask import Flask, jsonify, request, send_file, session

from configurator_app.routes.context import AppContext

BACKUP_FILENAME_RE = re.compile(r"^njorddeploy_backup_[0-9_]+\.tar\.gz$")


def _connect_backup_ssh(
    ctx: AppContext, data: dict[str, Any]
) -> tuple[Any | None, Any | None]:
    """Open an SSHManager connection for a backup API request."""
    ip = data.get("ip") or session.get("device_ip")
    username = data.get("username") or session.get("ssh_user", "root")
    password = data.get("password") or session.get("ssh_password", "")
    port = int(data.get("port") or session.get("ssh_port", 22))

    if not ip or not username:
        err = (jsonify({"error": "Missing IP or username for target host."}), 400)
        return None, err

    ssh = ctx.app_mod.SSHManager(
        hostname=ip,
        username=username,
        password=password,
        port=port,
        allow_auto_add=True,
    )
    success, msg = ssh.connect()
    if not success:
        return None, (jsonify({"error": f"SSH connection failed: {msg}"}), 400)
    return ssh, None


def _handle_backup_discover(ctx: AppContext) -> Any:
    """Scan target host filesystem for existing docker-compose stack files."""
    # noinspection PyBroadException
    try:
        data = request.get_json(force=True) or {}
        ssh, err_resp = _connect_backup_ssh(ctx, data)
        if err_resp is not None or ssh is None:
            return err_resp
        discovered = ctx.app_mod.BackupManager().discover_compose_files(ssh)
        ssh.close()
        first_item = next(iter(discovered), None)
        suggested = first_item["directory"] if first_item else None
        return (
            jsonify(
                {
                    "status": "success",
                    "discovered_paths": discovered,
                    "suggested_path": suggested,
                }
            ),
            200,
        )
    except Exception as exc:
        logging.error(f"Discover compose failed: {exc}", exc_info=True)
        return jsonify({"error": "Failed to discover compose files."}), 500


def _handle_backup_inspect(ctx: AppContext) -> Any:
    """Inspect target machine for NjordDeploy volumes and storage usage."""
    # noinspection PyBroadException
    try:
        data = request.get_json(force=True) or {}
        ssh, err_resp = _connect_backup_ssh(ctx, data)
        if err_resp is not None or ssh is None:
            return err_resp
        project_config_dir = data.get("project_config_dir") or data.get("stack_dir")
        inspection = ctx.app_mod.BackupManager().inspect_target(
            ssh, project_config_dir=project_config_dir
        )
        ssh.close()
        return jsonify(inspection), (
            200 if inspection.get("status") == "success" else 404
        )
    except Exception as exc:
        logging.error(f"Backup inspect failed: {exc}", exc_info=True)
        return jsonify({"error": "Failed to inspect target host."}), 500


def _handle_backup_create(ctx: AppContext) -> Any:
    """Generate a compressed backup tarball for NjordDeploy components."""
    # noinspection PyBroadException
    try:
        data = request.get_json(force=True) or {}
        ssh, err_resp = _connect_backup_ssh(ctx, data)
        if err_resp is not None or ssh is None:
            return err_resp
        project_config_dir = data.get("project_config_dir") or data.get("stack_dir")
        res = ctx.app_mod.BackupManager().create_backup(
            ssh,
            selected_components=data.get("selected_components"),
            exclude_paths=data.get("exclude_paths", []),
            pause_containers=bool(data.get("pause_containers", False)),
            project_config_dir=project_config_dir,
        )
        ssh.close()
        return jsonify(res), (200 if res.get("status") == "success" else 400)
    except Exception as exc:
        logging.error(f"Backup create failed: {exc}", exc_info=True)
        return jsonify({"error": "Failed to create backup archive."}), 500


def _handle_backup_list(ctx: AppContext) -> Any:
    """List existing backups on the remote host."""
    # noinspection PyBroadException
    try:
        data = request.get_json(force=True) or {}
        ssh, err_resp = _connect_backup_ssh(ctx, data)
        if err_resp is not None or ssh is None:
            return err_resp
        project_config_dir = data.get("project_config_dir") or data.get("stack_dir")
        backups = ctx.app_mod.BackupManager().list_backups(
            ssh, project_config_dir=project_config_dir
        )
        ssh.close()
        return jsonify({"status": "success", "backups": backups}), 200
    except Exception as exc:
        logging.error(f"Backup list failed: {exc}", exc_info=True)
        return jsonify({"error": "Failed to list backups."}), 500


def _handle_backup_restore(ctx: AppContext) -> Any:
    """Restore services and volumes from a specific NjordDeploy backup."""
    # noinspection PyBroadException
    try:
        data = request.get_json(force=True) or {}
        backup_filename = data.get("backup_filename")
        ip = data.get("ip") or session.get("device_ip")
        username = data.get("username") or session.get("ssh_user", "root")
        if not ip or not username or not backup_filename:
            return (
                jsonify(
                    {
                        "error": (
                            "Missing required fields: ip, username, "
                            "or backup_filename."
                        )
                    }
                ),
                400,
            )
        ssh, err_resp = _connect_backup_ssh(ctx, data)
        if err_resp is not None or ssh is None:
            return err_resp
        project_config_dir = data.get("project_config_dir") or data.get("stack_dir")
        res = ctx.app_mod.BackupManager().restore_backup(
            ssh,
            backup_filename=str(backup_filename),
            selected_components=data.get("selected_components"),
            restart_after=bool(data.get("restart_after", True)),
            project_config_dir=project_config_dir,
        )
        ssh.close()
        return jsonify(res), (200 if res.get("status") == "success" else 400)
    except Exception as exc:
        logging.error(f"Backup restore failed: {exc}", exc_info=True)
        return jsonify({"error": "Failed to restore backup."}), 500


def _handle_backup_download(ctx: AppContext, filename: str) -> Any:
    """Download a backup archive from remote host or local staging safely."""
    # noinspection PyBroadException
    try:
        clean_name = ctx.app_mod.secure_filename(os.path.basename(filename.strip()))
        if not BACKUP_FILENAME_RE.match(clean_name):
            return jsonify({"error": "Invalid backup filename."}), 400

        ip = request.args.get("ip") or session.get("device_ip")
        username = request.args.get("username") or session.get("ssh_user", "root")
        password = request.args.get("password") or session.get("ssh_password", "")
        port = int(request.args.get("port") or session.get("ssh_port", 22))
        project_config_dir = request.args.get("project_config_dir") or request.args.get(
            "stack_dir"
        )

        staging_dir = ctx.app_mod.get_app_data_dir().resolve() / "backups_download"
        staging_dir.mkdir(parents=True, exist_ok=True)
        local_target = (staging_dir / clean_name).resolve()
        if not local_target.is_relative_to(staging_dir):
            return jsonify({"error": "Unauthorized path access."}), 403

        if not local_target.exists():
            if not ip or not username:
                return (
                    jsonify(
                        {
                            "error": (
                                "Missing target host credentials to fetch "
                                "remote archive."
                            )
                        }
                    ),
                    400,
                )
            ssh = ctx.app_mod.SSHManager(
                hostname=ip,
                username=username,
                password=password,
                port=port,
                allow_auto_add=True,
            )
            success, msg = ssh.connect()
            if not success:
                return jsonify({"error": f"SSH connection failed: {msg}"}), 400
            (
                dl_ok,
                dl_msg,
                _local_file,
            ) = ctx.app_mod.BackupManager().download_backup_sftp(
                ssh, clean_name, staging_dir, project_config_dir=project_config_dir
            )
            ssh.close()
            if not dl_ok:
                return jsonify({"error": f"Failed to download archive: {dl_msg}"}), 500

        return send_file(local_target, as_attachment=True, download_name=clean_name)
    except Exception as exc:
        logging.error(f"Backup download failed: {exc}", exc_info=True)
        return jsonify({"error": "Failed to download backup."}), 500


def register_backup_routes(flask_app: Flask, ctx: AppContext) -> None:
    """Register all /api/backup/* disaster recovery endpoints."""

    @flask_app.route("/api/backup/discover-compose", methods=["POST"])
    def api_backup_discover_compose():
        return _handle_backup_discover(ctx)

    @flask_app.route("/api/backup/inspect", methods=["POST"])
    def api_backup_inspect():
        return _handle_backup_inspect(ctx)

    @flask_app.route("/api/backup/create", methods=["POST"])
    def api_backup_create():
        return _handle_backup_create(ctx)

    @flask_app.route("/api/backup/list", methods=["POST"])
    def api_backup_list():
        return _handle_backup_list(ctx)

    @flask_app.route("/api/backup/restore", methods=["POST"])
    def api_backup_restore():
        return _handle_backup_restore(ctx)

    @flask_app.route("/api/backup/download/<filename>", methods=["GET"])
    def api_backup_download(filename: str):
        return _handle_backup_download(ctx, filename)
