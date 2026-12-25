# scripts/proxmox_helpers/client_utils.py
"""Shared Proxmox VE client, VM/LXC lifecycle, and safety helpers for test runners."""

from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path
from typing import Optional, Tuple

from dotenv import load_dotenv

from utils.proxmox_client import ProxmoxClient

logger = logging.getLogger("proxmox_helpers.client_utils")


def setup_proxmox_client(env_path: Optional[Path] = None) -> ProxmoxClient:
    """Initializes ProxmoxClient from environment variables."""
    if env_path is not None:
        load_dotenv(env_path, override=False)
    host = os.getenv("PROXMOX_HOST") or "https://192.168.178.51:8006"
    user = os.getenv("PROXMOX_USER") or "root@pam"
    token_id = os.getenv("PROXMOX_TOKEN_ID") or ""
    token_secret = os.getenv("PROXMOX_TOKEN_SECRET") or ""

    if not token_id or not token_secret:
        logger.error("PROXMOX_TOKEN_ID or PROXMOX_TOKEN_SECRET not configured.")
        print(
            "ERROR: Proxmox API Token credentials must be set in your .env file.\n"
            "Required keys:\n"
            "  PROXMOX_HOST=https://192.168.178.51:8006\n"
            "  PROXMOX_USER=root@pam\n"
            "  PROXMOX_TOKEN_ID=<token-id>\n"
            "  PROXMOX_TOKEN_SECRET=<token-secret>\n"
        )
        sys.exit(1)

    return ProxmoxClient(
        host=host,
        user=user,
        token_id=token_id,
        token_secret=token_secret,
        verify_ssl=False,
    )


def wait_for_proxmox_task(
    client: ProxmoxClient, node: str, upid: str, timeout_seconds: int = 180
) -> None:
    """Polls the Proxmox task status until it completes successfully."""
    logger.info(f"Waiting for Proxmox task to complete: {upid}")
    start_time = time.time()
    while time.time() - start_time < timeout_seconds:
        # noinspection PyBroadException
        try:
            endpoint = f"nodes/{node}/tasks/{upid}/status"
            res = client.get(endpoint)
            data = res.get("data", {})
            status = data.get("status")
            if status == "stopped":
                exit_status = data.get("exitstatus")
                if exit_status == "OK":
                    logger.info("Proxmox task completed successfully.")
                    return
                if isinstance(exit_status, str) and exit_status.startswith("WARNINGS"):
                    logger.warning(
                        f"Proxmox task completed with non-fatal warnings: {exit_status}"
                    )
                    return
                raise RuntimeError(f"Proxmox task failed with status: {exit_status}")
        except Exception as e:
            if "failed with status" in str(e):
                raise e
            logger.debug(f"Failed to query task status: {e}")
        time.sleep(2)
    raise TimeoutError("Proxmox task timed out.")


def wait_for_ip(
    client: ProxmoxClient, node: str, vmid: int, timeout_seconds: int = 120
) -> Optional[str]:
    """Polls the guest agent until it retrieves a valid IP address."""
    logger.info(f"Waiting for VM {vmid} to boot and retrieve dynamic IP...")
    start_time = time.time()
    while time.time() - start_time < timeout_seconds:
        ip = client.get_vm_ip(node, vmid)
        if ip:
            logger.info(f"VM {vmid} is online with IP: {ip}")
            return ip
        time.sleep(5)
    logger.error(f"Timed out waiting for VM {vmid} IP address.")
    return None


def wait_for_lxc_ip(
    client: ProxmoxClient, node: str, vmid: int, timeout_seconds: int = 120
) -> str:
    """Polls the Proxmox API until the container receives an IP address."""
    logger.info(f"Waiting for container {vmid} to receive an IP address...")
    start_time = time.time()
    while time.time() - start_time < timeout_seconds:
        # noinspection PyBroadException
        try:
            endpoint = f"nodes/{node}/lxc/{vmid}/interfaces"
            res = client.get(endpoint)
            interfaces = res.get("data", [])
            for iface in interfaces:
                name = iface.get("name")
                inet = iface.get("inet")
                if name == "eth0" and inet:
                    parts = inet.split("/")
                    ip_addr, *_ = parts
                    if ip_addr and not ip_addr.startswith("127."):
                        return ip_addr
        except Exception as e:
            logger.debug(f"Failed to get interfaces: {e}")
        time.sleep(4)
    raise TimeoutError("Container failed to acquire an IP address in time.")


def wait_for_lxc_ip_optional(
    client: ProxmoxClient, node: str, vmid: int, timeout_seconds: int = 60
) -> Optional[str]:
    """Polls LXC network interfaces and returns IPv4 address or None on timeout."""
    logger.info(f"Waiting for LXC {vmid} to acquire IP address...")
    start_time = time.time()
    while time.time() - start_time < timeout_seconds:
        # noinspection PyBroadException
        try:
            endpoint = f"nodes/{node}/lxc/{vmid}/interfaces"
            res = client.get(endpoint)
            interfaces = res.get("data", [])
            for iface in interfaces:
                if iface.get("name") in ("eth0", "enp0s1", "net0"):
                    inet = iface.get("inet", "")
                    if inet and "/" in inet:
                        first_part, *_ = inet.split("/")
                        if first_part and not first_part.startswith("127."):
                            logger.info(f"LXC {vmid} is online with IP: {first_part}")
                            return first_part
        except Exception as e:
            logger.debug(f"Probe attempt: {e}")
        time.sleep(3)
    logger.error(f"Timed out waiting for LXC {vmid} IP address.")
    return None


def start_lxc(client: ProxmoxClient, node: str, vmid: int) -> dict:
    """Starts a Proxmox LXC container."""
    return client.post(f"nodes/{node}/lxc/{vmid}/status/start")


def stop_lxc(client: ProxmoxClient, node: str, vmid: int) -> dict:
    """Stops a Proxmox LXC container."""
    return client.post(f"nodes/{node}/lxc/{vmid}/status/stop")


def destroy_lxc(client: ProxmoxClient, node: str, vmid: int) -> dict:
    """Destroys and purges a Proxmox LXC container."""
    return client.delete(f"nodes/{node}/lxc/{vmid}", params={"purge": 1, "force": 1})


def find_suitable_lxc_template(client: ProxmoxClient, node: str) -> str:
    """Finds a Debian LXC template in active storage pools."""
    storages = ["local"]
    # noinspection PyBroadException
    try:
        storage_res = client.get(f"nodes/{node}/storage")
        active_vztmpl_storages = []
        for store in storage_res.get("data", []):
            is_active = store.get("active")
            content_types = store.get("content", "")
            if is_active and "vztmpl" in content_types:
                name = store.get("storage")
                if name:
                    active_vztmpl_storages.append(name)
        if active_vztmpl_storages:
            storages = sorted(active_vztmpl_storages, key=lambda x: x != "local")
    except Exception as e:
        logger.warning(f"Failed to list Proxmox storage pools: {e}")

    templates = []
    for s in storages:
        # noinspection PyBroadException
        try:
            endpoint = f"nodes/{node}/storage/{s}/content"
            res = client.get(endpoint, params={"content": "vztmpl"})
            templates.extend(res.get("data", []))
        except Exception as e:
            logger.warning(f"Failed to query templates on storage '{s}': {e}")

    if templates:
        debian_templates = [
            t for t in templates if "debian" in t.get("volid", "").lower()
        ]
        if debian_templates:
            debian_templates.sort(key=lambda x: x.get("volid", ""), reverse=True)
            newest_deb = next(iter(debian_templates), None)
            if isinstance(newest_deb, dict):
                volid = newest_deb.get("volid")
                if isinstance(volid, str) and volid:
                    return volid

    default_storage = next(iter(storages), "local")
    return f"{default_storage}:vztmpl/debian-12-standard_12.12-1_amd64.tar.zst"


def resolve_dedicated_vm_template(
    proxmox_client: ProxmoxClient, node: str, engine: str, template_id: int
) -> Tuple[int, bool]:
    """Returns (effective_template_id, is_dedicated).

    Auto-selects dedicated VM template (911 for Docker, 913 for Podman).
    """
    target_id = 911 if engine.lower() == "docker" else 913
    if template_id == target_id:
        return target_id, True

    if template_id in (902, 911, 912, 913, 914):
        # noinspection PyBroadException
        try:
            qemu_vms = proxmox_client.get(f"nodes/{node}/qemu").get("data", [])
            for vm in qemu_vms:
                if vm.get("vmid") == target_id:
                    logger.info(
                        f"🚀 Auto-selected dedicated {engine.upper()} VM "
                        f"template ID {target_id} on '{node}'."
                    )
                    return target_id, True
        except Exception as e:
            logger.debug(f"Failed to check dedicated VM template: {e}")
    return template_id, False


def resolve_dedicated_lxc_template(
    proxmox_client: ProxmoxClient, node: str, engine: str
) -> Optional[int]:
    """Returns dedicated LXC template ID (912 for Docker, 914 for Podman) if present."""
    target_id = 912 if engine.lower() == "docker" else 914
    # noinspection PyBroadException
    try:
        lxc_containers = proxmox_client.get(f"nodes/{node}/lxc").get("data", [])
        for ct in lxc_containers:
            if ct.get("vmid") == target_id:
                logger.info(
                    f"🚀 Auto-selected dedicated {engine.upper()} LXC "
                    f"template ID {target_id} on '{node}'."
                )
                return target_id
    except Exception as e:
        logger.debug(f"Failed to check dedicated LXC template: {e}")
    return None


def check_host_memory_headroom(
    client: ProxmoxClient, node: str, min_free_mb: int = 3584
) -> bool:
    """Verifies that the Proxmox host has at least `min_free_mb` MB free RAM."""
    # noinspection PyBroadException
    try:
        status_res = client.get(f"nodes/{node}/status")
        data = status_res.get("data", {})
        mem = data.get("memory", {})
        free_bytes = mem.get("free", 0)
        total_bytes = mem.get("total", 0)
        used_bytes = mem.get("used", 0)
        available_bytes = total_bytes - used_bytes
        free_mb = available_bytes // (1024 * 1024)
        logger.info(
            f"Proxmox host '{node}' memory check: {free_mb} MB available "
            f"(free: {free_bytes // (1024 * 1024)} MB, "
            f"used: {used_bytes // (1024 * 1024)} MB "
            f"/ {total_bytes // (1024 * 1024)} MB)"
        )
        if free_mb < min_free_mb:
            logger.error(
                f"❌ DANGER: Proxmox host '{node}' has only {free_mb} MB available RAM "
                f"(safety threshold: {min_free_mb} MB). "
                "Aborting test launch to prevent OOM crash of host and operational VMs!"
            )
            return False
        return True
    except Exception as ex:
        logger.warning(f"Could not check host memory status: {ex}")
        return True


def cleanup_stale_test_instances(
    client: ProxmoxClient,
    node: str,
    stale_prefixes: Tuple[str, ...] = (
        "pish-test-",
        "pish-diag-",
        "njord-test-",
        "test-vm-",
        "test-lxc-",
    ),
) -> None:
    """Finds and destroys any leftover test VMs or LXC containers from aborted runs."""
    # noinspection PyBroadException
    try:
        vms = client.get(f"nodes/{node}/qemu").get("data", [])
        for vm in vms:
            vm_name = vm.get("name", "")
            vmid = vm.get("vmid")
            if any(vm_name.startswith(pfx) for pfx in stale_prefixes) and vmid:
                logger.warning(
                    f"Found stale test VM '{vm_name}' (VMID: {vmid}). Cleaning up..."
                )
                # noinspection PyBroadException
                try:
                    client.stop_vm(node, vmid)
                    time.sleep(2)
                except Exception:  # nosec B110
                    pass
                # noinspection PyBroadException
                try:
                    client.destroy_vm(node, vmid)
                    logger.info(f"Stale test VM {vmid} destroyed.")
                except Exception as ex:
                    logger.warning(f"Could not destroy stale test VM {vmid}: {ex}")
    except Exception as ex:
        logger.warning(f"Error checking for stale test VMs: {ex}")

    # noinspection PyBroadException
    try:
        lxcs = client.get(f"nodes/{node}/lxc").get("data", [])
        test_ips = ("10.99.0.199", "192.168.178.199")
        for lxc in lxcs:
            lxc_name = lxc.get("name", "")
            vmid = lxc.get("vmid")
            if not vmid or lxc.get("template"):
                continue

            is_stale = any(lxc_name.startswith(pfx) for pfx in stale_prefixes)
            if not is_stale and lxc_name.startswith("CT"):
                # noinspection PyBroadException
                try:
                    cfg = client.get(f"nodes/{node}/lxc/{vmid}/config").get("data", {})
                    net0 = cfg.get("net0", "")
                    if any(f"ip={tip}" in net0 for tip in test_ips):
                        is_stale = True
                except Exception:  # nosec B110
                    pass

            if is_stale:
                logger.warning(
                    f"Found stale test LXC '{lxc_name}' (VMID: {vmid}). Cleaning up..."
                )
                # noinspection PyBroadException
                try:
                    stop_lxc(client, node, vmid)
                    time.sleep(2)
                except Exception:  # nosec B110
                    pass
                # noinspection PyBroadException
                try:
                    destroy_lxc(client, node, vmid)
                    logger.info(f"Stale test LXC {vmid} destroyed.")
                except Exception as ex:
                    logger.warning(f"Could not destroy stale test LXC {vmid}: {ex}")
    except Exception as ex:
        logger.warning(f"Error checking for stale test LXCs: {ex}")
