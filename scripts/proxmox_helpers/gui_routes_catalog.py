# scripts/proxmox_helpers/gui_routes_catalog.py
"""Proxmox GUI routes for config, network, components, NixOS catalog, and packages."""

from __future__ import annotations

import json
import logging
import os
from typing import Any, Dict, Tuple, Union

from dotenv import load_dotenv
from flask import Flask, Response, jsonify, request

from managers.component_manager import ComponentManager
from utils.container_engine import get_configured_engine
from utils.failed_components import load_untestable_components

logger = logging.getLogger("proxmox_gui")


def _handle_get_config(gui_mod: Any) -> Response:
    """Returns Proxmox settings from .env."""
    load_dotenv(gui_mod.project_root / ".env", override=True)
    default_engine = get_configured_engine()
    test_ip = os.getenv("PROXMOX_TEST_IP", "10.99.0.199")
    bridge = os.getenv("PROXMOX_BRIDGE")
    if not bridge:
        bridge = "vmbr1" if "10.99." in test_ip else "vmbr0"
    elif "10.99." in test_ip and bridge == "vmbr0":
        bridge = "vmbr1"

    default_gw = "10.99.0.1" if "10.99." in test_ip else "192.168.178.1"
    test_gw = os.getenv("PROXMOX_GATEWAY")
    if not test_gw or ("10.99." in test_ip and "10.99." not in test_gw):
        test_gw = default_gw

    return jsonify(
        {
            "node": os.getenv("PROXMOX_NODE", "pve"),
            "template_id": os.getenv("PROXMOX_TEMPLATE_ID", "902"),
            "templates": {
                "docker_vm": 911,
                "docker_lxc": 912,
                "podman_vm": 913,
                "podman_lxc": 914,
                "nixos_vm": int(os.getenv("PROXMOX_NIXOS_TEMPLATE_ID", "915") or "915"),
            },
            "engine": default_engine,
            "mode": "lxc",
            "bridge": bridge,
            "test_ip": test_ip,
            "gateway": test_gw,
            "vlan_tag": os.getenv("PROXMOX_VLAN_TAG", ""),
        }
    )


def _handle_set_config_network(gui_mod: Any) -> Union[Response, Tuple[Response, int]]:
    """Sets or toggles the active test network profile (isolated vs lan)."""
    from utils.ai_provider_manager import set_env_key_value

    raw_payload = request.get_json()
    payload = raw_payload if isinstance(raw_payload, dict) else {}
    profile = str(payload.get("profile", "isolated")).lower()

    if profile == "lan":
        bridge = "vmbr0"
        test_ip = "192.168.178.199"
        gateway = "192.168.178.1"
    else:
        profile = "isolated"
        bridge = "vmbr1"
        test_ip = "10.99.0.199"
        gateway = "10.99.0.1"

    os.environ["PROXMOX_BRIDGE"] = bridge
    os.environ["PROXMOX_TEST_IP"] = test_ip
    os.environ["PROXMOX_GATEWAY"] = gateway

    env_path = gui_mod.project_root / ".env"
    if env_path.exists():
        with open(env_path, "r", encoding="utf-8") as f:
            lines = f.readlines()
        lines = set_env_key_value(lines, "PROXMOX_BRIDGE", bridge)
        lines = set_env_key_value(lines, "PROXMOX_TEST_IP", test_ip)
        lines = set_env_key_value(lines, "PROXMOX_GATEWAY", gateway)
        with open(env_path, "w", encoding="utf-8") as f:
            f.writelines(lines)

    return jsonify(
        {
            "success": True,
            "profile": profile,
            "bridge": bridge,
            "test_ip": test_ip,
            "gateway": gateway,
        }
    )


def _handle_get_components(gui_mod: Any) -> Response:
    """Returns all components with template status and metadata."""
    root = gui_mod.project_root
    metadata_path = root / "config" / "components_metadata.json"
    templates_path = root / "component_templates"
    untestable_doc = root / "docs" / "FAILED_COMPONENTS.md"
    untestable_map = load_untestable_components(untestable_doc)

    comp_mgr = ComponentManager(
        metadata_file_path=str(metadata_path),
        templates_path=str(templates_path),
    )
    from drivers import NixConfigRenderer

    nix_renderer = NixConfigRenderer(comp_mgr.reader)
    nix_results_file = root / "tests" / "proxmox_nixos_results.json"
    nix_results_map: Dict[str, Any] = {}
    if nix_results_file.exists():
        # noinspection PyBroadException
        try:
            loaded_nix = json.loads(nix_results_file.read_text(encoding="utf-8"))
            if isinstance(loaded_nix, dict):
                nix_results_map = loaded_nix
        except Exception as nix_read_ex:
            logger.warning(f"Could not read NixOS results: {nix_read_ex}")

    enriched = []
    for comp in comp_mgr.get_all_components():
        cid = comp.get("id", "")
        if not cid:
            continue
        status = gui_mod.get_template_status(templates_path, cid)
        is_untestable = cid in untestable_map
        untestable_reason = untestable_map.get(cid, {}).get("reason", "")
        if nix_renderer.has_native_mapping(cid):
            nixos_support = "native"
        elif (
            comp.get("config_templates")
            or not (templates_path / cid / "docker-compose.template.yml").exists()
        ):
            nixos_support = "complex"
        else:
            nixos_support = "oci"
        nix_entry = nix_results_map.get(cid, {})
        nixos_status = (
            str(nix_entry.get("status", "untested"))
            if isinstance(nix_entry, dict)
            else "untested"
        )
        enriched.append(
            {
                "id": cid,
                "name": comp.get("name") or cid,
                "category": comp.get("category"),
                "description": comp.get("description", ""),
                "has_ui": bool(comp.get("has_ui", False)),
                "status": status,
                "version": comp.get("component_version", "latest"),
                "is_untestable": is_untestable,
                "untestable_reason": untestable_reason,
                "nixos_support": nixos_support,
                "nixos_status": nixos_status,
            }
        )

    enriched.sort(key=lambda x: x["name"].lower())
    return jsonify(enriched)


def _handle_get_nixos_catalog(gui_mod: Any) -> Response:
    """Returns searchable, paginated NixOS options or Nixpkgs packages."""
    from drivers import NixOSCatalog

    kind = request.args.get("kind", "services").strip().lower()
    query = request.args.get("q", "").strip()
    category = request.args.get("category", "all").strip()
    include_system = request.args.get("include_system", "false").lower() == "true"
    include_unfree = request.args.get("include_unfree", "true").lower() == "true"
    include_broken = request.args.get("include_broken", "false").lower() == "true"
    try:
        page = int(request.args.get("page", "1"))
    except ValueError:
        page = 1
    try:
        page_size = int(request.args.get("page_size", "24"))
    except ValueError:
        page_size = 24

    catalog = NixOSCatalog()
    if kind == "packages":
        payload = catalog.search_packages(
            query=query,
            category=category,
            include_unfree=include_unfree,
            include_broken=include_broken,
            page=page,
            page_size=page_size,
        )
        payload["kind"] = "packages"
        payload["sync_status"] = catalog.get_sync_status()
        return jsonify(payload)

    nix_results_file = gui_mod.project_root / "tests" / "proxmox_nixos_results.json"
    nix_results_map: Dict[str, Any] = {}
    if nix_results_file.exists():
        # noinspection PyBroadException
        try:
            loaded_nix = json.loads(nix_results_file.read_text(encoding="utf-8"))
            if isinstance(loaded_nix, dict):
                nix_results_map = loaded_nix
        except Exception:  # nosec B110
            nix_results_map = {}

    payload = catalog.search(
        query=query,
        category=category,
        include_system=include_system,
        page=page,
        page_size=page_size,
    )
    for item in payload.get("items", []):
        svc_id = item.get("service_id", "")
        entry = nix_results_map.get(svc_id, {})
        item["nixos_status"] = (
            str(entry.get("status", "untested"))
            if isinstance(entry, dict)
            else "untested"
        )
    payload["kind"] = "services"
    payload["sync_status"] = catalog.get_sync_status()
    return jsonify(payload)


def _handle_get_packages(gui_mod: Any) -> Response:
    """Returns all turnkey packages/stacks with metadata and last test status."""
    root = gui_mod.project_root
    comp_mgr = ComponentManager(
        metadata_file_path=str(root / "config" / "components_metadata.json"),
        templates_path=str(root / "component_templates"),
    )
    packages_dict = comp_mgr.get_all_packages()
    all_components = {c["id"]: c for c in comp_mgr.get_all_components()}

    pkg_results_file = root / "tests" / "proxmox_package_results.json"
    pkg_results_map: Dict[str, Any] = {}
    if pkg_results_file.exists():
        # noinspection PyBroadException
        try:
            with open(pkg_results_file, "r", encoding="utf-8") as f:
                pkg_history = json.load(f)
                if isinstance(pkg_history, list):
                    for rec in pkg_history:
                        if isinstance(rec, dict) and "package_id" in rec:
                            pkg_results_map[rec["package_id"]] = rec
        except Exception as read_ex:
            logger.warning(f"Could not read package results: {read_ex}")

    enriched = []
    for pkg_id, pkg in packages_dict.items():
        comp_ids = pkg.get("components") or []
        comp_details = [
            {
                "id": cid,
                "name": all_components.get(cid, {}).get("name", cid),
                "has_ui": bool(all_components.get(cid, {}).get("has_ui", False)),
                "category": all_components.get(cid, {}).get("category", ""),
            }
            for cid in comp_ids
        ]
        last_run = pkg_results_map.get(pkg_id)
        enriched.append(
            {
                "id": pkg_id,
                "name": pkg.get("name") or pkg_id,
                "badge": pkg.get("badge") or "Curated Stack",
                "description": pkg.get("description", ""),
                "icon": pkg.get("icon") or "fa-solid fa-layer-group",
                "components": comp_ids,
                "components_detail": comp_details,
                "app_count": len(comp_ids),
                "last_run": last_run,
                "status": (
                    last_run.get("status", "untested") if last_run else "untested"
                ),
            }
        )

    enriched.sort(key=lambda x: str(x["name"]).lower())
    return jsonify(enriched)


def register_catalog_routes(app: Flask, gui_mod: Any) -> None:
    """Register Proxmox GUI config, component, NixOS catalog, and package routes."""

    @app.route("/api/config", methods=["GET"])
    def get_config() -> Response:
        return _handle_get_config(gui_mod)

    @app.route("/api/config/network", methods=["POST"])
    def set_config_network() -> Union[Response, Tuple[Response, int]]:
        return _handle_set_config_network(gui_mod)

    @app.route("/api/components", methods=["GET"])
    def get_components() -> Response:
        return _handle_get_components(gui_mod)

    @app.route("/api/nixos/catalog", methods=["GET"])
    def get_nixos_catalog() -> Response:
        return _handle_get_nixos_catalog(gui_mod)

    @app.route("/api/nixos/catalog/sync", methods=["POST"])
    def sync_nixos_catalog() -> tuple[Response, int] | Response:
        from drivers import sync_upstream_catalog

        data = request.get_json(silent=True) or {}
        if not isinstance(data, dict):
            data = {}
        channel = data.get("channel")
        include_packages = bool(data.get("include_packages", True))
        try:
            summary = sync_upstream_catalog(
                channel=str(channel) if channel else None,
                include_packages=include_packages,
            )
            return jsonify({"status": "success", **summary}), 200
        except ValueError as exc:
            logger.warning("Invalid NixOS catalog sync parameters: %s", exc)
            return jsonify({"error": "Invalid NixOS catalog sync parameters."}), 400
        except Exception as exc:
            logger.error("NixOS catalog sync failed: %s", exc, exc_info=True)
            return jsonify({"error": "Catalog sync failed."}), 500

    @app.route("/api/packages", methods=["GET"])
    def get_packages() -> Response:
        return _handle_get_packages(gui_mod)
