# src/configurator_app/routes/proxmox_config_routes.py
"""Proxmox VE configuration, connection test, templates, and target power routes."""

from __future__ import annotations

import logging
import os
import time
from typing import Any

from flask import Flask, jsonify, request

from configurator_app.routes.context import AppContext


def _extract_lxc_ipv4(client: Any, node: str, vmid: int) -> str | None:
    """Return the first non-loopback IPv4 address from LXC eth0 interfaces."""
    res_if = client.get(f"nodes/{node}/lxc/{vmid}/interfaces")
    for iface in res_if.get("data", []):
        if iface.get("name") != "eth0":
            continue
        inet = iface.get("inet", "")
        if not inet:
            continue
        ip_candidate, *_rest = inet.split("/")
        if (
            ip_candidate
            and not ip_candidate.startswith("127.")
            and not ip_candidate.startswith("169.254.")
        ):
            return ip_candidate
    return None


def _handle_proxmox_config_status() -> Any:
    """Return Proxmox configuration status and public SSH key without secrets."""
    from managers.ssh_manager import SSHManager

    host = os.getenv("PROXMOX_HOST", "")
    node = os.getenv("PROXMOX_NODE", "pve")
    user = os.getenv("PROXMOX_USER", "root@pam")
    token_id = os.getenv("PROXMOX_TOKEN_ID", "")
    token_secret = os.getenv("PROXMOX_TOKEN_SECRET", "")

    is_configured = bool(host and token_id and token_secret)
    check_live = request.args.get("check", "false").lower() == "true"
    connection_healthy = False

    if is_configured and check_live:
        # noinspection PyBroadException
        try:
            from utils.proxmox_client import ProxmoxClient

            client = ProxmoxClient(host, user, token_id, token_secret, verify_ssl=False)
            client.get("version")
            connection_healthy = True
        except Exception as exc:
            logging.warning(f"Proxmox live check failed: {exc}")
            connection_healthy = False
    elif is_configured:
        connection_healthy = True

    public_key = ""
    # noinspection PyBroadException
    try:
        dummy_manager = SSHManager(
            hostname="localhost", username="root", password=""
        )  # nosec B106
        public_key = dummy_manager.get_public_key_string()
    except Exception as ssh_err:
        logging.warning(f"Could not retrieve local public key: {ssh_err}")

    return (
        jsonify(
            {
                "configured": is_configured,
                "host": host,
                "node": node,
                "user": user,
                "token_id": token_id,
                "has_token_secret": bool(token_secret),
                "connection_healthy": connection_healthy,
                "public_key": public_key,
            }
        ),
        200,
    )


def _handle_test_proxmox_connection() -> Any:
    """Perform a live handshake with Proxmox VE API to test credentials."""
    from utils.proxmox_client import ProxmoxClient

    data = request.get_json() or {}
    host = (
        str(data["host"]).strip()
        if data.get("host") is not None
        else os.getenv("PROXMOX_HOST", "").strip()
    )
    user = (
        str(data["user"]).strip()
        if data.get("user") is not None
        else os.getenv("PROXMOX_USER", "root@pam").strip()
    )
    token_id = (
        str(data["token_id"]).strip()
        if data.get("token_id") is not None
        else os.getenv("PROXMOX_TOKEN_ID", "").strip()
    )
    token_secret = (
        str(data["token_secret"]).strip()
        if data.get("token_secret") is not None
        else os.getenv("PROXMOX_TOKEN_SECRET", "").strip()
    )
    node = (
        str(data["node"]).strip()
        if data.get("node") is not None
        else os.getenv("PROXMOX_NODE", "pve").strip()
    )
    verify_ssl = bool(data.get("verify_ssl", False))

    if not host or not token_id or not token_secret:
        return (
            jsonify(
                {
                    "success": False,
                    "error": "Host URL, Token ID en Token Secret zijn verplicht.",
                }
            ),
            400,
        )

    # noinspection PyBroadException
    try:
        client = ProxmoxClient(
            host=host,
            user=user,
            token_id=token_id,
            token_secret=token_secret,
            verify_ssl=verify_ssl,
        )
        res = client.get_version()
        version_info = res.get("data", {}) if isinstance(res, dict) else {}
        pve_version = (
            version_info.get("version", "onbekend")
            if isinstance(version_info, dict)
            else "onbekend"
        )
        return (
            jsonify(
                {
                    "success": True,
                    "pve_version": pve_version,
                    "message": (
                        f"Verbinding met Proxmox node '{node}' "
                        f"geslaagd (PVE v{pve_version})."
                    ),
                }
            ),
            200,
        )
    except Exception as exc:
        logging.error(f"Proxmox test connection failed: {exc}")
        return (
            jsonify(
                {
                    "success": False,
                    "error": (
                        "Verbinding mislukt. Controleer Host URL, node en credentials."
                    ),
                }
            ),
            200,
        )


_PROXMOX_ENV_FIELDS: tuple[tuple[str, str, str, bool], ...] = (
    ("host", "PROXMOX_HOST", "", True),
    ("user", "PROXMOX_USER", "root@pam", True),
    ("token_id", "PROXMOX_TOKEN_ID", "", True),
    ("node", "PROXMOX_NODE", "pve", True),
    ("token_secret", "PROXMOX_TOKEN_SECRET", "", False),
)


def _persist_env_updates(env_path: Any, updates: dict[str, str]) -> None:
    """Persist configuration key-value updates into a 0600-protected .env file."""
    current_content = ""
    if env_path.exists():
        with open(env_path, "r", encoding="utf-8") as fh:
            current_content = fh.read()
    updated_keys: set[str] = set()
    new_lines: list[str] = []

    for line in current_content.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key, _ = stripped.split("=", 1)
            key = key.strip()
            if key in updates:
                val_str = str(updates[key])
                new_lines.append(f'{key}="{val_str}"')
                updated_keys.add(key)
                os.environ[key] = val_str
                continue
        new_lines.append(line)

    for key, val in updates.items():
        if key not in updated_keys:
            val_str = str(val)
            new_lines.append(f'{key}="{val_str}"')
            os.environ[key] = val_str

    new_content = "\n".join(new_lines) + "\n"
    with open(env_path, "w", encoding="utf-8") as fh:
        fh.write(new_content)
    try:
        os.chmod(env_path, 0o600)
    except OSError:
        pass


def _handle_save_proxmox_config(ctx: AppContext) -> Any:
    """Persist Proxmox configuration values to .env and update process env."""
    data = request.get_json() or {}
    env_updates: dict[str, str] = {}
    for payload_key, env_key, default_val, always_write in _PROXMOX_ENV_FIELDS:
        raw_val = str(data.get(payload_key, default_val)).strip()
        if always_write or raw_val:
            env_updates[env_key] = raw_val

    if not env_updates.get("PROXMOX_HOST") or not env_updates.get("PROXMOX_TOKEN_ID"):
        return (
            jsonify(
                {
                    "success": False,
                    "error": "Proxmox Host URL en Token ID zijn verplicht.",
                }
            ),
            400,
        )

    env_path = ctx.app_mod.Path(ctx.project_root) / ".env"
    # noinspection PyBroadException
    try:
        _persist_env_updates(env_path, env_updates)
        return (
            jsonify(
                {
                    "success": True,
                    "message": "Proxmox instellingen succesvol opgeslagen.",
                }
            ),
            200,
        )
    except Exception as exc:
        logging.error(f"Failed to save Proxmox config: {exc}", exc_info=True)
        return (
            jsonify(
                {
                    "success": False,
                    "error": "Opslaan van Proxmox configuratie mislukt.",
                }
            ),
            500,
        )


def _handle_list_templates() -> Any:
    """List QEMU VM templates on the configured Proxmox node."""
    from utils.proxmox_client import ProxmoxClient

    host = os.getenv("PROXMOX_HOST", "https://192.168.178.51:8006")
    user = os.getenv("PROXMOX_USER", "root@pam")
    token_id = os.getenv("PROXMOX_TOKEN_ID", "")
    token_secret = os.getenv("PROXMOX_TOKEN_SECRET", "")
    node = os.getenv("PROXMOX_NODE", "pve")

    if not token_id or not token_secret:
        return (
            jsonify(
                {
                    "success": False,
                    "configured": False,
                    "templates": [],
                    "error": (
                        "Proxmox API token credentials "
                        "are not configured in your .env file."
                    ),
                    "message": (
                        "Proxmox is nog niet geconfigureerd. Voeg je Proxmox "
                        "URL en API-token toe in de Instellingen."
                    ),
                }
            ),
            200,
        )

    # noinspection PyBroadException
    try:
        client = ProxmoxClient(host, user, token_id, token_secret)
        qemu_list = client.get(f"nodes/{node}/qemu").get("data", [])
        templates = [
            {
                "vmid": int(item.get("vmid", 0)),
                "name": str(item.get("name", f"VM{item.get('vmid')}")),
            }
            for item in qemu_list
            if item.get("template") or item.get("template") == 1
        ]
        default_nixos_tpl = int(
            os.getenv("PROXMOX_NIXOS_TEMPLATE_ID", "915").strip() or "915"
        )
        return (
            jsonify(
                {
                    "templates": sorted(
                        templates, key=lambda x: int(str(x.get("vmid", 0)))
                    ),
                    "default_nixos_template_id": default_nixos_tpl,
                }
            ),
            200,
        )
    except Exception as exc:
        logging.error(f"Failed to list Proxmox QEMU templates: {exc}", exc_info=True)
        return jsonify({"error": "Failed to list templates."}), 500


def _handle_list_targets() -> Any:
    """List non-template LXC containers and QEMU VMs on the configured node."""
    from utils.proxmox_client import ProxmoxClient

    host = os.getenv("PROXMOX_HOST", "https://192.168.178.51:8006")
    user = os.getenv("PROXMOX_USER", "root@pam")
    token_id = os.getenv("PROXMOX_TOKEN_ID", "")
    token_secret = os.getenv("PROXMOX_TOKEN_SECRET", "")
    node = os.getenv("PROXMOX_NODE", "pve")

    if not token_id or not token_secret:
        return (
            jsonify(
                {
                    "error": (
                        "Proxmox API token credentials "
                        "are not configured in your .env file."
                    )
                }
            ),
            500,
        )

    # noinspection PyBroadException
    try:
        client = ProxmoxClient(host, user, token_id, token_secret)
        targets: list[dict[str, Any]] = []
        for kind, prefix in (("lxc", "CT"), ("qemu", "VM")):
            # noinspection PyBroadException
            try:
                items = client.get(f"nodes/{node}/{kind}").get("data", [])
                for item in items:
                    if item.get("template"):
                        continue
                    name_default = f"{prefix}{item.get('vmid')}"
                    targets.append(
                        {
                            "vmid": int(item.get("vmid", 0)),
                            "name": str(item.get("name", name_default)),
                            "type": kind,
                            "status": str(item.get("status", "unknown")),
                            "node": node,
                        }
                    )
            except Exception as err:
                logging.warning(f"Failed to fetch Proxmox {kind}: {err}")
        return jsonify({"targets": sorted(targets, key=lambda x: x["vmid"])}), 200
    except Exception as exc:
        logging.error(f"Failed to list Proxmox targets: {exc}", exc_info=True)
        return jsonify({"error": "Failed to list Proxmox targets."}), 500


def _handle_get_target_ip() -> Any:
    """Return the active IPv4 address for an existing Proxmox LXC or QEMU VM."""
    from utils.proxmox_client import ProxmoxClient

    data = request.get_json() or {}
    vmid = int(data.get("vmid", 0))
    target_type = str(data.get("type", "")).strip()
    node = str(data.get("node", os.getenv("PROXMOX_NODE", "pve"))).strip()
    if not vmid or target_type not in ["lxc", "qemu"]:
        return jsonify({"error": "Invalid VMID or target type"}), 400

    host = os.getenv("PROXMOX_HOST", "https://192.168.178.51:8006")
    user = os.getenv("PROXMOX_USER", "root@pam")
    token_id = os.getenv("PROXMOX_TOKEN_ID", "")
    token_secret = os.getenv("PROXMOX_TOKEN_SECRET", "")

    # noinspection PyBroadException
    try:
        client = ProxmoxClient(host, user, token_id, token_secret)
        ip_address = (
            _extract_lxc_ipv4(client, node, vmid)
            if target_type == "lxc"
            else client.get_vm_ip(node, vmid)
        )
        return jsonify({"ip": ip_address}), 200
    except Exception as exc:
        logging.error(f"Failed to query Proxmox target IP: {exc}", exc_info=True)
        return jsonify({"error": "Failed to query target IP."}), 500


def _handle_start_target() -> Any:
    """Start a stopped Proxmox LXC or QEMU VM and poll until it acquires an IP."""
    from utils.proxmox_client import ProxmoxClient

    data = request.get_json() or {}
    vmid = int(data.get("vmid", 0))
    target_type = str(data.get("type", "")).strip()
    node = str(data.get("node", os.getenv("PROXMOX_NODE", "pve"))).strip()
    if not vmid or target_type not in ["lxc", "qemu"]:
        return jsonify({"error": "Invalid VMID or target type"}), 400

    host = os.getenv("PROXMOX_HOST", "https://192.168.178.51:8006")
    user = os.getenv("PROXMOX_USER", "root@pam")
    token_id = os.getenv("PROXMOX_TOKEN_ID", "")
    token_secret = os.getenv("PROXMOX_TOKEN_SECRET", "")

    # noinspection PyBroadException
    try:
        client = ProxmoxClient(host, user, token_id, token_secret)
        client.post(f"nodes/{node}/{target_type}/{vmid}/status/start")

        ip_address = None
        for _ in range(15):
            # noinspection PyBroadException
            try:
                ip_address = (
                    _extract_lxc_ipv4(client, node, vmid)
                    if target_type == "lxc"
                    else client.get_vm_ip(node, vmid)
                )
                if ip_address:
                    break
            except Exception:  # nosec B110
                pass
            time.sleep(4)

        if not ip_address:
            return (
                jsonify(
                    {
                        "error": (
                            "Target started, but failed to acquire "
                            "an IP address in time."
                        )
                    }
                ),
                500,
            )
        return jsonify({"ip": ip_address}), 200
    except Exception as exc:
        logging.error(f"Failed to start Proxmox target: {exc}", exc_info=True)
        return jsonify({"error": "Failed to start target."}), 500


def register_proxmox_config_routes(flask_app: Flask, ctx: AppContext) -> None:
    """Register Proxmox configuration, template, and target management routes."""

    @flask_app.route("/api/config/proxmox/status", methods=["GET"])
    def get_proxmox_config_status():
        return _handle_proxmox_config_status()

    @flask_app.route("/api/config/proxmox/test", methods=["POST"])
    def test_proxmox_connection():
        return _handle_test_proxmox_connection()

    @flask_app.route("/api/config/proxmox/save", methods=["POST"])
    def save_proxmox_configuration():
        return _handle_save_proxmox_config(ctx)

    @flask_app.route("/api/proxmox/list-templates", methods=["POST"])
    def list_proxmox_templates():
        return _handle_list_templates()

    @flask_app.route("/api/proxmox/list-targets", methods=["POST"])
    def list_proxmox_targets():
        return _handle_list_targets()

    @flask_app.route("/api/proxmox/get-target-ip", methods=["POST"])
    def get_proxmox_target_ip():
        return _handle_get_target_ip()

    @flask_app.route("/api/proxmox/start-target", methods=["POST"])
    def start_proxmox_target():
        return _handle_start_target()
