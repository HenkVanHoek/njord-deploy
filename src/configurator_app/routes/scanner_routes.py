# src/configurator_app/routes/scanner_routes.py
"""Network discovery (ARP/subnet, Tailscale, MAC resolution) and device snapshots."""

from __future__ import annotations

import logging
import os
import re
import shutil
from typing import Any

from flask import Flask, jsonify, request, session

from configurator_app.routes.context import AppContext
from utils.security_utils import sanitize_log_value

MAC_ADDRESS_RE = re.compile(r"^([0-9a-fA-F]{2}[:-]){5}([0-9a-fA-F]{2})$")


def _scan_tailscale(ctx: AppContext) -> Any:
    """Return online Tailscale mesh peers or an actionable error payload."""
    ts_status = ctx.app_mod.get_tailscale_status()
    if ts_status.get("active"):
        peers = ts_status.get("peers", [])
        return jsonify(
            {
                "hosts": peers,
                "messages": [
                    f"✅ Tailscale Mesh Discovery found {len(peers)} online node(s)."
                ],
                "error": None,
                "detection_info": {"success": True, "method_used": "tailscale"},
            }
        )
    return (
        jsonify(
            {
                "error": (
                    "Tailscale discovery failed: "
                    f"{ts_status.get('reason', 'Tailscale inactive')}"
                ),
                "messages": [],
            }
        ),
        400,
    )


def _resolve_direct_mac(ctx: AppContext, target_mac: str, subnet: str | None) -> Any:
    """Resolve a direct MAC address input to its IP via a network scan."""
    # noinspection PyBroadException
    try:
        scanner = ctx.app_mod.NodeScanner(
            username=os.environ.get("PI_SCANNER_USERNAME", "dummy"),
            password=os.environ.get("PI_SCANNER_PASSWORD", "dummy"),
        )
        hosts, messages, error, detection_info = scanner.scan(subnet=subnet)
        if error:
            logging.error(f"Scanner scan failed for MAC resolution: {error}")
            return (
                jsonify(
                    {
                        "error": (
                            f"Failed to scan network to resolve MAC address: {error}"
                        ),
                        "messages": messages,
                    }
                ),
                500,
            )

        search_mac = target_mac.replace("-", ":").lower()
        resolved_host: dict[str, Any] | None = next(
            (
                h
                for h in hosts
                if h.get("mac", "").replace("-", ":").lower() == search_mac
            ),
            None,
        )
        if resolved_host is None:
            return (
                jsonify(
                    {
                        "error": (
                            "Could not find any device with MAC "
                            f"address {target_mac} on the network."
                        ),
                        "messages": messages
                        + [f"Scanned network to find MAC: {target_mac}"],
                    }
                ),
                404,
            )

        resolved_ip = resolved_host["ip"]
        logging.info(
            "Resolved MAC %s to IP %s",
            sanitize_log_value(target_mac),
            sanitize_log_value(resolved_ip),
        )
        return jsonify(
            {
                "hosts": [
                    {
                        "ip": resolved_ip,
                        "mac": resolved_host.get("mac"),
                        "vendor": resolved_host.get("vendor"),
                        "hostname": resolved_host.get("hostname", "remote-target"),
                        "status": "selected",
                    }
                ],
                "messages": messages
                + [f"Resolved MAC address {target_mac} to IP address {resolved_ip}."],
                "error": None,
                "detection_info": detection_info,
            }
        )
    except Exception as exc:
        logging.error(f"MAC resolution failed: {exc}", exc_info=True)
        return (
            jsonify(
                {
                    "error": "An unexpected error occurred resolving MAC address.",
                    "messages": [],
                }
            ),
            500,
        )


def _scan_direct_target(ctx: AppContext, data: dict[str, Any]) -> Any:
    """Handle direct IP or MAC address targeting without full subnet discovery."""
    target_ip = str(data.get("direct_target_ip", "")).strip()
    if not target_ip:
        return jsonify({"error": "Direct IP target address cannot be blank."}), 400

    if MAC_ADDRESS_RE.match(target_ip):
        raw_subnet = data.get("subnet")
        subnet = raw_subnet if isinstance(raw_subnet, str) else None
        return _resolve_direct_mac(ctx, target_ip, subnet)

    print(
        f"Antigravity bypass: Skipping subnet scan. "
        f"Directly targeting host: {target_ip}"
    )
    return jsonify(
        {
            "hosts": [
                {
                    "ip": target_ip,
                    "hostname": "remote-tailscale-target",
                    "status": "selected",
                }
            ],
            "messages": [f"Directly targeting host: {target_ip}"],
            "error": None,
            "detection_info": {},
        }
    )


def _scan_subnet(ctx: AppContext, data: dict[str, Any]) -> Any:
    """Run L2 ARP / CIDR subnet scan via NodeScanner."""
    raw_subnet = data.get("subnet")
    subnet = raw_subnet if isinstance(raw_subnet, str) else None
    # noinspection PyBroadException
    try:
        scanner = ctx.app_mod.NodeScanner(
            username=os.environ.get("PI_SCANNER_USERNAME", "dummy"),
            password=os.environ.get("PI_SCANNER_PASSWORD", "dummy"),
        )
        hosts, messages, error, detection_info = scanner.scan(subnet=subnet)
        if error:
            logging.error(f"Scanner scan failed: {error}")
            return jsonify({"error": error, "messages": messages}), 500
        return jsonify(
            {
                "hosts": hosts,
                "messages": messages,
                "error": error,
                "detection_info": detection_info,
            }
        )
    except Exception as exc:
        logging.error(f"Pi scanning failed: {exc}", exc_info=True)
        return (
            jsonify(
                {
                    "error": "An unexpected error occurred during network scanning.",
                    "messages": [],
                }
            ),
            500,
        )


def _handle_get_device_details(ctx: AppContext) -> Any:
    """Retrieve hardware and Docker status snapshot from a target host."""
    data = request.get_json() or {}
    ip_address = data.get("ip")
    username = data.get("username")
    password = data.get("password")
    if (
        not isinstance(ip_address, str)
        or not isinstance(username, str)
        or not isinstance(password, str)
    ):
        return jsonify({"error": "Missing or invalid IP, username, or password"}), 400

    # noinspection PyBroadException
    try:
        device_scanner = ctx.app_mod.NodeScanner(username=username, password=password)
        snapshot, error = device_scanner.get_system_snapshot(ip_address)
        if error:
            logging.error(f"Snapshot retrieval failed: {error}")
            return jsonify({"error": "Failed to retrieve device details."}), 400
        if not snapshot:
            return jsonify({"error": "No device details retrieved"}), 400

        ram_total_mb = snapshot.get("resources", {}).get("ram", {}).get("total_mb", 0)
        disk_info = snapshot.get("resources", {}).get("disk", {})
        details = {
            "model": snapshot.get("model"),
            "serial": snapshot.get("serial"),
            "os_version": snapshot.get("os_version", "Linux"),
            "docker_is_active": snapshot.get("docker_is_active", False),
            "ram": f"{ram_total_mb} MB",
            "disks": [
                {
                    "mounted_on": "/",
                    "size": disk_info.get("size"),
                    "pcent": disk_info.get("pcent"),
                }
            ],
        }
        return jsonify(details)
    except Exception as exc:
        logging.error(
            "Error getting details for IP %s: %s",
            sanitize_log_value(ip_address),
            sanitize_log_value(exc),
            exc_info=True,
        )
        return jsonify({"error": "An unexpected internal error occurred."}), 500


def register_scanner_routes(flask_app: Flask, ctx: AppContext) -> None:
    """Register network discovery, Tailscale status, and device details routes."""

    @flask_app.route("/nmap-status", methods=["GET"])
    def nmap_status():
        installed = shutil.which("nmap") is not None
        return jsonify(
            {
                "installed": installed,
                "message": (
                    "nmap is installed."
                    if installed
                    else (
                        "nmap is not installed. Install via "
                        "'sudo apt install nmap' for L2 subnet scanning."
                    )
                ),
            }
        )

    @flask_app.route("/tailscale-status", methods=["GET"])
    def tailscale_status():
        return jsonify(ctx.app_mod.get_tailscale_status())

    @flask_app.route("/scan-pis", methods=["POST"])
    def scan_pis():
        data = request.get_json(silent=True) or {}
        discovery_method = data.get("discovery_method")
        if discovery_method == "tailscale":
            return _scan_tailscale(ctx)
        if discovery_method == "direct_ip":
            return _scan_direct_target(ctx, data)
        return _scan_subnet(ctx, data)

    @flask_app.route("/set-ip", methods=["POST"])
    def set_ip_address():
        data = request.get_json() or {}
        ip = data.get("ip")
        if not ip or not isinstance(ip, str):
            return jsonify({"error": "No valid IP address provided"}), 400
        session["target_ip"] = ip
        return jsonify({"message": "IP address set successfully"}), 200

    @flask_app.route("/get-device-details", methods=["POST"])
    def get_device_details():
        return _handle_get_device_details(ctx)
