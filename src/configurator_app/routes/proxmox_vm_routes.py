# src/configurator_app/routes/proxmox_vm_routes.py
"""Proxmox VE QEMU VM provisioning route (Cloud-Init & NixOS) and helpers."""

from __future__ import annotations

import logging
import os
import time
import urllib.parse
from typing import Any

from flask import Flask, jsonify, request

from configurator_app.routes.context import AppContext
from configurator_app.routes.proxmox_lxc_routes import sanitize_proxmox_hostname


def _clone_and_wait_vm(
    client: Any,
    node: str,
    template_vmid: int,
    vmid: int,
    vm_name: str,
) -> Any | None:
    """Clone VM template (linked with full-clone fallback) and wait for UPID."""
    logging.info(f"Cloning VM template {template_vmid} to {vmid}...")
    try:
        upid = client.clone_vm(
            node=node, vmid=template_vmid, newid=vmid, name=vm_name, full=False
        ).get("data")
    except Exception as clone_err:
        if "Linked clone feature is not supported" in str(clone_err):
            logging.warning("Linked clone not supported, falling back to full clone...")
            upid = client.clone_vm(
                node=node, vmid=template_vmid, newid=vmid, name=vm_name, full=True
            ).get("data")
        else:
            raise

    if not upid:
        return None

    logging.info(f"Waiting for Proxmox clone task to complete: {upid}")
    task_start = time.time()
    while time.time() - task_start < 240:
        # noinspection PyBroadException
        try:
            task_data = client.get(f"nodes/{node}/tasks/{upid}/status").get("data", {})
            if task_data.get("status") == "stopped":
                exit_status = task_data.get("exitstatus")
                if exit_status == "OK":
                    logging.info("VM clone task completed successfully.")
                    return None
                return jsonify({"error": f"VM clone task failed: {exit_status}"}), 500
        except Exception:  # nosec B110
            pass
        time.sleep(2)
    return None


def _resize_vm_bootdisk(client: Any, node: str, vmid: int, storage_size: Any) -> None:
    """Resize the primary VM boot disk when a target size in GB is requested."""
    if not storage_size:
        return
    # noinspection PyBroadException
    try:
        storage_size_gb = int(storage_size)
        vm_cfg = client.get(f"nodes/{node}/qemu/{vmid}/config").get("data", {})
        bootdisk = vm_cfg.get("bootdisk")
        if not bootdisk:
            for candidate in ("scsi0", "virtio0", "sata0", "ide0"):
                if candidate in vm_cfg:
                    bootdisk = candidate
                    break
        bootdisk = bootdisk or "scsi0"
        logging.info(f"Resizing VM {vmid} disk '{bootdisk}' to {storage_size_gb}G...")
        client.resize_vm_disk(
            node=node, vmid=vmid, disk=bootdisk, size=f"{storage_size_gb}G"
        )
    except Exception as resize_err:
        logging.warning(f"Could not resize VM {vmid} disk: {resize_err}")


def _resolve_vm_nameservers(client: Any, node: str) -> str:
    """Resolve DNS servers from env or Proxmox node with Quad9 sovereign fallback."""
    custom_dns = os.getenv("PROXMOX_NAMESERVER", "").strip()
    if custom_dns:
        return custom_dns

    detected_dns: list[str] = []
    # noinspection PyBroadException
    try:
        dns_data = client.get(f"nodes/{node}/dns").get("data", {})
        for key in ("dns1", "dns2", "dns3"):
            val = dns_data.get(key)
            if val and str(val).strip():
                detected_dns.append(str(val).strip())
    except Exception as dns_err:
        logging.warning(f"Could not auto-detect Proxmox node DNS: {dns_err}")

    for fb in ("9.9.9.9", "149.112.112.112"):
        if fb not in detected_dns:
            detected_dns.append(fb)
    return " ".join(detected_dns)


def _configure_vm_hardware(
    client: Any,
    node: str,
    vmid: int,
    cores: int,
    memory: int,
    is_nixos: bool,
    username: str,
    password: str,
    pubkey: str,
    storage_name: str,
) -> None:
    """Apply hardware settings and (for non-NixOS templates) Cloud-Init config."""
    if is_nixos:
        logging.info(f"Configuring NixOS VM hardware for VMID {vmid}...")
        client.configure_vm(
            node=node,
            vmid=vmid,
            config_data={
                "cores": cores,
                "memory": memory,
                "agent": "enabled=1",
                "cpu": "host",
            },
        )
        return

    logging.info(f"Configuring Cloud-Init for VMID {vmid}...")
    config_data = {
        "cores": cores,
        "memory": memory,
        "ciuser": username,
        "cipassword": password,
        "sshkeys": urllib.parse.quote(pubkey.strip(), safe=""),
        "ipconfig0": "ip=dhcp",
        "nameserver": _resolve_vm_nameservers(client, node),
        "agent": "enabled=1",
        "cpu": "host",
    }
    try:
        client.configure_vm(node=node, vmid=vmid, config_data=config_data)
    except Exception as cfg_err:
        if "already exists" in str(cfg_err):
            logging.warning(f"Cloud-Init drive already exists for VM {vmid}: {cfg_err}")
        else:
            config_data["ide2"] = f"{storage_name}:cloudinit"
            client.configure_vm(node=node, vmid=vmid, config_data=config_data)


def _poll_vm_ipv4(client: Any, node: str, vmid: int) -> str | None:
    """Poll the QEMU guest agent until a routable IPv4 address is reported."""
    for attempt in range(40):
        # noinspection PyBroadException
        try:
            ip = client.get_vm_ip(node, vmid)
            if ip and not ip.startswith("127.") and not ip.startswith("169.254."):
                return ip
        except Exception as poll_err:
            logging.warning(f"[VM IP poll #{attempt + 1}] error: {poll_err}")
        time.sleep(4)
    return None


def _bootstrap_vm_ssh(
    ip_address: str, username: str, ssh_password: str, is_nixos: bool
) -> Any | None:
    """Connect via SSH to the booted VM and verify NixOS or install container engine."""
    from managers.ssh_manager import SSHManager

    time.sleep(15)
    ssh = SSHManager(
        hostname=ip_address,
        username=username,
        password=ssh_password,
        allow_auto_add=True,
        load_system_keys=False,
    )
    connected = False
    conn_msg = ""
    for _ in range(5):
        connected, conn_msg = ssh.connect()
        if connected:
            break
        time.sleep(5)

    if not connected:
        return jsonify({"error": f"Failed to connect to VM via SSH: {conn_msg}"}), 500

    if is_nixos:
        install_commands = ["test -f /etc/nixos/configuration.nix"]
    else:
        from utils.container_engine import ContainerEngine

        install_commands = ContainerEngine().get_provisioning_commands(
            username=username
        )

    for cmd in install_commands:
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


def _parse_vm_request_and_creds() -> tuple[dict[str, Any] | None, Any | None]:
    """Parse QEMU VM creation payload and validate template/Proxmox credentials."""
    data = request.get_json() or {}
    target_type = str(data.get("target_type", "standard")).strip().lower()
    is_nixos = target_type == "nixos"
    template_vmid_raw = data.get("template_vmid")
    if not template_vmid_raw and is_nixos:
        template_vmid_raw = (
            os.getenv("PROXMOX_NIXOS_TEMPLATE_ID", "915").strip() or "915"
        )
    if not template_vmid_raw:
        return None, (jsonify({"error": "Template VMID is required."}), 400)
    try:
        template_vmid = int(template_vmid_raw)
    except ValueError:
        return None, (jsonify({"error": "Template VMID must be an integer."}), 400)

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

    default_user = "root" if is_nixos else "debian"
    password = str(data.get("password", "PiSelfhostLXC2026!"))
    params = {
        "cores": int(data.get("cores", 4)),
        "memory": int(data.get("memory", 8192)),
        "storage_name": str(data.get("storage_name", "local-lvm")),
        "storage_size": data.get("storage_size"),
        "node": str(data.get("node", os.getenv("PROXMOX_NODE", "pve"))),
        "is_nixos": is_nixos,
        "password": password,
        "ssh_password": str(data.get("password", "")) if is_nixos else password,
        "hostname": sanitize_proxmox_hostname(str(data.get("hostname", ""))),
        "template_vmid": template_vmid,
        "username": str(data.get("username") or default_user).strip() or default_user,
        "host": os.getenv("PROXMOX_HOST", "https://192.168.178.51:8006"),
        "user": os.getenv("PROXMOX_USER", "root@pam"),
        "token_id": token_id,
        "token_secret": token_secret,
    }
    return params, None


def _check_duplicate_vm_hostname(client: Any, node: str, hostname: str) -> Any | None:
    """Return a 409 response if a VM with the requested hostname already exists."""
    if not hostname:
        return None
    qemu_list = client.get(f"nodes/{node}/qemu").get("data", [])
    dups = [
        vm for vm in qemu_list if str(vm.get("name", "")).lower() == hostname.lower()
    ]
    if not dups:
        return None
    dup_vmids = sorted(int(vm.get("vmid", 0)) for vm in dups)
    return (
        jsonify(
            {
                "error": (
                    f"Pre-flight check failed: A VM with the "
                    f"hostname '{hostname}' already exists on node "
                    f"'{node}'. Hostnames must be unique. "
                    f"Conflicting VMID(s): {dup_vmids}"
                )
            }
        ),
        409,
    )


def _handle_create_proxmox_vm() -> Any:
    """Clone, configure, boot, and bootstrap a new Proxmox QEMU VM."""
    from managers.ssh_manager import SSHManager
    from utils.proxmox_client import ProxmoxClient

    params, err_resp = _parse_vm_request_and_creds()
    if err_resp is not None or params is None:
        return err_resp

    node = params["node"]
    hostname = params["hostname"]
    is_nixos = params["is_nixos"]

    # noinspection PyBroadException
    try:
        client = ProxmoxClient(
            params["host"], params["user"], params["token_id"], params["token_secret"]
        )
        dup_err = _check_duplicate_vm_hostname(client, node, hostname)
        if dup_err is not None:
            return dup_err

        vmid = client.get_next_vmid()
        dummy_mgr = SSHManager(
            hostname="localhost", username="root", password=""
        )  # nosec B106
        ssh_key = dummy_mgr.get_ssh_key()
        pubkey = f"{ssh_key.get_name()} {ssh_key.get_base64()}"

        clone_err_resp = _clone_and_wait_vm(
            client, node, params["template_vmid"], vmid, hostname or f"VM{vmid}"
        )
        if clone_err_resp is not None:
            return clone_err_resp

        _resize_vm_bootdisk(client, node, vmid, params["storage_size"])
        _configure_vm_hardware(
            client,
            node,
            vmid,
            params["cores"],
            params["memory"],
            is_nixos,
            params["username"],
            params["password"],
            pubkey,
            params["storage_name"],
        )

        logging.info(f"Starting VM {vmid}...")
        client.start_vm(node=node, vmid=vmid)

        ip_address = _poll_vm_ipv4(client, node, vmid)
        if not isinstance(ip_address, str):
            return (
                jsonify(
                    {
                        "error": (
                            "VM created, but failed to acquire "
                            "an IPv4 address in time via QEMU guest agent. "
                            "Check server logs."
                        )
                    }
                ),
                500,
            )

        boot_err = _bootstrap_vm_ssh(
            ip_address, params["username"], params["ssh_password"], is_nixos
        )
        if boot_err is not None:
            return boot_err

        return (
            jsonify(
                {
                    "status": "success",
                    "ip": ip_address,
                    "vmid": vmid,
                    "hostname": hostname or f"VM{vmid}",
                    "username": params["username"],
                    "password": params["ssh_password"],
                    "target_type": "nixos" if is_nixos else "standard",
                }
            ),
            201,
        )
    except Exception as exc:
        logging.error(f"Failed to create Proxmox VM: {exc}", exc_info=True)
        return jsonify({"error": "Proxmox VM creation failed."}), 500


def register_proxmox_vm_routes(flask_app: Flask, _ctx: AppContext) -> None:
    """Register Proxmox QEMU VM creation endpoint."""

    @flask_app.route("/api/proxmox/create-vm", methods=["POST"])
    def create_proxmox_vm():
        return _handle_create_proxmox_vm()
