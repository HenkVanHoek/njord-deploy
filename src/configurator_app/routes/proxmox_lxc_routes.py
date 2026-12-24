# src/configurator_app/routes/proxmox_lxc_routes.py
"""Proxmox VE LXC container provisioning route and modular helpers."""

from __future__ import annotations

import logging
import os
import re
import time
from typing import Any

from flask import Flask, jsonify, request

from configurator_app.routes.context import AppContext
from utils.security_utils import sanitize_log_value


def sanitize_proxmox_hostname(raw_hostname: str) -> str:
    """Normalize a user-supplied hostname to RFC-1123 safe characters (max 63)."""
    hostname = raw_hostname.strip()
    if not hostname:
        return ""
    hostname = re.sub(r"[\s_]+", "-", hostname)
    hostname = re.sub(r"[^a-zA-Z0-9\-]", "", hostname)
    hostname = re.sub(r"-+", "-", hostname)
    return hostname.strip("-")[:63]


def _preflight_lxc_checks(client: Any, node: str, hostname: str) -> Any | None:
    """Guard against duplicate LXC hostnames and DHCP lease exhaustion."""
    stale_ct_threshold = 10
    existing_lxc = client.get_lxc_list(node)
    if hostname:
        duplicate_cts = [
            ct
            for ct in existing_lxc
            if str(ct.get("name", "")).lower() == hostname.lower()
        ]
        if duplicate_cts:
            dup_vmids = sorted(int(ct.get("vmid", 0)) for ct in duplicate_cts)
            return (
                jsonify(
                    {
                        "error": (
                            f"Pre-flight check failed: A container with the "
                            f"hostname '{hostname}' already exists on node "
                            f"'{node}'. Hostnames must be unique to avoid "
                            f"DHCP and DNS conflicts. Please delete the "
                            f"existing container or choose a different name. "
                            f"Conflicting VMID(s): {dup_vmids}"
                        )
                    }
                ),
                409,
            )

    stopped_cts = [ct for ct in existing_lxc if ct.get("status") == "stopped"]
    if len(stopped_cts) >= stale_ct_threshold:
        stale_vmids = sorted(int(ct.get("vmid", 0)) for ct in stopped_cts)
        return (
            jsonify(
                {
                    "error": (
                        f"Pre-flight check failed: {len(stopped_cts)} "
                        f"stopped LXC containers detected on node "
                        f"'{node}'. This may exhaust the DHCP lease "
                        f"pool and prevent new containers from "
                        f"receiving an IPv4 address. Please destroy "
                        f"stale containers before provisioning a new "
                        f"one. Stale VMIDs: {stale_vmids}"
                    )
                }
            ),
            409,
        )
    return None


def _select_existing_lxc_template(templates: list[dict[str, Any]]) -> str:
    """Pick the newest Debian, Ubuntu, or fallback LXC template volid."""
    for distro in ("debian", "ubuntu"):
        matches = [t for t in templates if distro in t.get("volid", "").lower()]
        if matches:
            matches.sort(key=lambda x: x.get("volid", ""), reverse=True)
            newest = next(iter(matches), None)
            if isinstance(newest, dict) and isinstance(newest.get("volid"), str):
                volid = newest["volid"]
                if volid:
                    return volid
    any_temp = next(iter(templates), None)
    if isinstance(any_temp, dict) and isinstance(any_temp.get("volid"), str):
        return any_temp["volid"]
    return ""


def _download_default_lxc_template(client: Any, node: str, default_storage: str) -> str:
    """Attempt to auto-download a standard Debian/Ubuntu LXC template via aplinfo."""
    # noinspection PyBroadException
    try:
        apl_data = client.get(f"nodes/{node}/aplinfo").get("data", [])
        deb_apls = [
            entry
            for entry in apl_data
            if "debian" in entry.get("package", "").lower()
            and "standard" in entry.get("package", "").lower()
        ] or [
            entry for entry in apl_data if "ubuntu" in entry.get("package", "").lower()
        ]
        if not deb_apls:
            return ""
        deb_apls.sort(key=lambda x: x.get("template", ""), reverse=True)
        first_apl: dict[str, Any] = next(iter(deb_apls), {})
        target_tpl = first_apl.get("template")
        if not target_tpl:
            return ""
        logging.info(
            "Downloading LXC template '%s' to '%s' on node '%s'...",
            sanitize_log_value(target_tpl),
            sanitize_log_value(default_storage),
            sanitize_log_value(node),
        )
        dl_res = client.post(
            f"nodes/{node}/aplinfo",
            data={"template": target_tpl, "storage": default_storage},
        )
        upid = dl_res.get("data")
        if upid and isinstance(upid, str):
            for _ in range(30):
                time.sleep(3)
                s_data = client.get(f"nodes/{node}/tasks/{upid}/status").get("data", {})
                if s_data.get("status") == "stopped":
                    break
        return f"{default_storage}:vztmpl/{target_tpl}"
    except Exception as apl_err:
        logging.warning(f"Failed to auto-download LXC template via aplinfo: {apl_err}")
        return ""


def _resolve_lxc_ostemplate(client: Any, node: str) -> tuple[str, list[str]]:
    """Locate or download an OS template across active Proxmox vztmpl storages."""
    storages = ["local"]
    # noinspection PyBroadException
    try:
        storage_res = client.get(f"nodes/{node}/storage")
        active = [
            store["storage"]
            for store in storage_res.get("data", [])
            if store.get("active")
            and "vztmpl" in store.get("content", "")
            and store.get("storage")
        ]
        if active:
            storages = sorted(active, key=lambda x: x != "local")
    except Exception as exc:
        logging.warning(f"Failed to list Proxmox storage pools: {exc}")

    templates: list[dict[str, Any]] = []
    for storage in storages:
        # noinspection PyBroadException
        try:
            res = client.get(
                f"nodes/{node}/storage/{storage}/content",
                params={"content": "vztmpl"},
            )
            templates.extend(res.get("data", []))
        except Exception as exc:
            logging.warning(f"Failed to query templates on storage '{storage}': {exc}")

    ostemplate = _select_existing_lxc_template(templates)
    if not ostemplate:
        ostemplate = _download_default_lxc_template(
            client, node, next(iter(storages), "local")
        )
    return ostemplate, storages


def _wait_proxmox_task(client: Any, node: str, upid: str, deadline_sec: int) -> Any:
    """Poll a Proxmox UPID task until stopped; return error response on failure."""
    logging.info(f"Waiting for Proxmox task to complete: {upid}")
    task_start = time.time()
    while time.time() - task_start < deadline_sec:
        # noinspection PyBroadException
        try:
            task_data = client.get(f"nodes/{node}/tasks/{upid}/status").get("data", {})
            if task_data.get("status") == "stopped":
                exit_status = task_data.get("exitstatus")
                if exit_status == "OK":
                    logging.info("Proxmox task completed successfully.")
                    return None
                return (
                    jsonify({"error": f"LXC creation task failed: {exit_status}"}),
                    500,
                )
        except Exception:  # nosec B110
            pass
        time.sleep(2)
    return None


def _poll_lxc_ipv4(client: Any, node: str, vmid: int) -> str | None:
    """Poll eth0 interfaces of a newly created LXC until an IPv4 address appears."""
    for attempt in range(30):
        # noinspection PyBroadException
        try:
            interfaces = client.get(f"nodes/{node}/lxc/{vmid}/interfaces").get(
                "data", []
            )
            logging.info(f"[LXC IP poll #{attempt + 1}] interfaces: {interfaces}")
            for iface in interfaces:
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
        except Exception as poll_err:  # nosec B110
            logging.warning(f"[LXC IP poll #{attempt + 1}] error: {poll_err}")
        time.sleep(4)
    return None


def _provision_lxc_container_engine(ip_address: str, password: str) -> Any | None:
    """Connect via SSH to the fresh LXC and install the configured container engine."""
    from managers.ssh_manager import SSHManager
    from utils.container_engine import ContainerEngine

    time.sleep(10)
    ssh = SSHManager(
        hostname=ip_address,
        username="root",
        password=password,
        allow_auto_add=True,
        load_system_keys=False,
    )
    connected, conn_msg = ssh.connect()
    if not connected:
        return (
            jsonify({"error": f"Failed to connect to container via SSH: {conn_msg}"}),
            500,
        )

    engine = ContainerEngine()
    for cmd in engine.get_provisioning_commands(username="root"):
        max_retries = 12 if ("apt-get" in cmd or "get-docker.sh" in cmd) else 1
        for attempt in range(max_retries):
            exit_code, stdout = ssh.execute_command(cmd, lambda x: None)
            if exit_code == 0:
                break
            if "lock" in stdout and attempt < max_retries - 1:
                time.sleep(5)
                continue
            return (
                jsonify({"error": f"Provisioning failed on command '{cmd}': {stdout}"}),
                500,
            )
    return None


def _parse_lxc_request_and_creds() -> tuple[dict[str, Any] | None, Any | None]:
    """Parse LXC request payload and validate Proxmox API credentials."""
    data = request.get_json() or {}
    token_id = os.getenv("PROXMOX_TOKEN_ID", "")
    token_secret = os.getenv("PROXMOX_TOKEN_SECRET", "")
    if not token_id or not token_secret:
        err = (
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
        return None, err

    params = {
        "cores": int(data.get("cores", 4)),
        "memory": int(data.get("memory", 8192)),
        "storage_size": str(data.get("storage_size", "40")),
        "storage_name": str(data.get("storage_name", "local-lvm")),
        "node": str(data.get("node", os.getenv("PROXMOX_NODE", "pve"))),
        "password": str(data.get("password", "PiSelfhostLXC2026!")),
        "hostname": sanitize_proxmox_hostname(str(data.get("hostname", ""))),
        "host": os.getenv("PROXMOX_HOST", "https://192.168.178.51:8006"),
        "user": os.getenv("PROXMOX_USER", "root@pam"),
        "token_id": token_id,
        "token_secret": token_secret,
    }
    return params, None


def _build_lxc_create_payload(
    vmid: int, ostemplate: str, pubkey: str, params: dict[str, Any]
) -> dict[str, Any]:
    """Assemble the Proxmox LXC creation payload."""
    payload: dict[str, Any] = {
        "vmid": vmid,
        "ostemplate": ostemplate,
        "cores": params["cores"],
        "memory": params["memory"],
        "swap": 512,
        "rootfs": f"{params['storage_name']}:{params['storage_size']}",
        "net0": "name=eth0,bridge=vmbr0,firewall=0,ip=dhcp",
        "features": "nesting=1",
        "unprivileged": 1,
        "password": params["password"],
        "ssh-public-keys": pubkey,
        "start": 1,
    }
    if params["hostname"]:
        payload["hostname"] = params["hostname"]
    return payload


def _handle_create_proxmox_lxc() -> Any:
    """Provision a new Proxmox LXC container, wait for IP, and install engine."""
    from managers.ssh_manager import SSHManager
    from utils.proxmox_client import ProxmoxClient

    params, err_resp = _parse_lxc_request_and_creds()
    if err_resp is not None or params is None:
        return err_resp

    node = params["node"]
    hostname = params["hostname"]
    password = params["password"]

    # noinspection PyBroadException
    try:
        client = ProxmoxClient(
            params["host"], params["user"], params["token_id"], params["token_secret"]
        )
        preflight_err = _preflight_lxc_checks(client, node, hostname)
        if preflight_err is not None:
            return preflight_err

        vmid = client.get_next_vmid()
        dummy_mgr = SSHManager(
            hostname="localhost", username="root", password=""
        )  # nosec B106
        ssh_key = dummy_mgr.get_ssh_key()
        pubkey = f"{ssh_key.get_name()} {ssh_key.get_base64()}"

        ostemplate, storages = _resolve_lxc_ostemplate(client, node)
        if not ostemplate:
            storage_display = next(iter(storages), "local")
            return (
                jsonify(
                    {
                        "error": (
                            f"No LXC template found on Proxmox host. "
                            f"Please download a Debian LXC template in Proxmox "
                            f"(Storage '{storage_display}' -> "
                            f"CT Templates -> Templates)."
                        )
                    }
                ),
                400,
            )

        create_data = _build_lxc_create_payload(vmid, ostemplate, pubkey, params)
        upid = client.post(f"nodes/{node}/lxc", data=create_data).get("data")
        if upid:
            task_err = _wait_proxmox_task(client, node, upid, deadline_sec=180)
            if task_err is not None:
                return task_err

        ip_address = _poll_lxc_ipv4(client, node, vmid)
        if not isinstance(ip_address, str):
            return (
                jsonify(
                    {
                        "error": (
                            "LXC container created, but failed to acquire "
                            "an IPv4 address in time. Check server logs."
                        )
                    }
                ),
                500,
            )

        prov_err = _provision_lxc_container_engine(ip_address, password)
        if prov_err is not None:
            return prov_err

        return (
            jsonify(
                {
                    "status": "success",
                    "ip": ip_address,
                    "vmid": vmid,
                    "hostname": hostname or f"CT{vmid}",
                    "username": "root",
                    "password": password,
                }
            ),
            201,
        )
    except Exception as exc:
        logging.error(f"Failed to create Proxmox LXC: {exc}", exc_info=True)
        return jsonify({"error": "Proxmox LXC creation failed."}), 500


def register_proxmox_lxc_routes(flask_app: Flask, _ctx: AppContext) -> None:
    """Register Proxmox LXC container creation endpoint."""

    @flask_app.route("/api/proxmox/create-lxc", methods=["POST"])
    def create_proxmox_lxc():
        return _handle_create_proxmox_lxc()
