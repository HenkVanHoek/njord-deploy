# src/configurator_app/routes/catalog_analysis_routes.py
"""Component catalog, variables, selection validation, and pre-deploy analysis."""

from __future__ import annotations

import logging
from typing import Any

from flask import Flask, jsonify, request

from configurator_app.routes.context import AppContext
from utils.security_utils import sanitize_log_value


def _build_software_groups(ctx: AppContext) -> dict[str, Any]:
    """Group components according to _njorddeploy group_order and group_rules."""
    all_components = ctx.component_manager.get_all_components()
    meta = ctx.component_manager.get_njorddeploy_meta()
    group_rules = meta.get("group_rules", {})
    group_order = meta.get("group_order", [])

    id_to_name = {
        gid: rules.get("name", gid.replace("_", " ").title())
        for gid, rules in group_rules.items()
    }
    id_to_excl = {
        gid: rules.get("is_exclusive", False) for gid, rules in group_rules.items()
    }

    by_group_id: dict[str, list[str]] = {}
    for component in all_components:
        group_id = component.get("group")
        comp_id = component.get("id")
        if group_id and comp_id:
            by_group_id.setdefault(group_id, []).append(comp_id)

    groups_to_components: dict[str, dict[str, Any]] = {}
    ordered_ids = [g for g in group_order if g in by_group_id] + sorted(
        g for g in by_group_id if g not in group_order
    )
    for group_id in ordered_ids:
        display_name = id_to_name.get(group_id, group_id)
        is_exclusive = id_to_excl.get(group_id, False)
        comps = by_group_id[group_id]
        if display_name in groups_to_components:
            groups_to_components[display_name]["components"].extend(comps)
        else:
            groups_to_components[display_name] = {
                "is_exclusive": is_exclusive,
                "components": list(comps),
            }
    return groups_to_components


def _handle_get_required_variables(ctx: AppContext) -> Any:
    """Resolve user-configurable variables for selected components or NixOS services."""
    # noinspection PyBroadException
    try:
        data = request.get_json(force=True) or {}
        selected_components = data.get("selected_components")
        if not isinstance(selected_components, list):
            return jsonify({"error": "Missing or invalid selected_components"}), 400

        all_comps = ctx.component_manager.get_all_components(include_variables=True)
        comps_by_id = {comp["id"]: comp for comp in all_comps}
        components_for_ui: dict[str, Any] = {}

        for component_id in selected_components:
            if isinstance(component_id, str) and component_id.startswith("nixsvc:"):
                from drivers import NixOSCatalog

                svc_id = component_id.split(":", 1)[1].strip()
                catalog_mod = NixOSCatalog().get_service(svc_id)
                if catalog_mod is not None:
                    nix_vars = [
                        {
                            "id": f"NIXSVC__{svc_id}__{opt.short_name}",
                            "label": opt.name,
                            "description": (
                                opt.description
                                or f"NixOS option {opt.name} ({opt.option_type})"
                            ),
                            "type": "password" if opt.is_secret_file else "text",
                            "default": "",
                            "required": "optional" if opt.is_secret_file else "always",
                        }
                        for opt in catalog_mod.get_required_options()
                        if not opt.is_secret_file
                    ]
                    if nix_vars:
                        components_for_ui[component_id] = {
                            "name": catalog_mod.option_prefix,
                            "variables": nix_vars,
                        }
                continue

            comp_data = comps_by_id.get(component_id)
            if not comp_data:
                continue
            vars_list = comp_data.get("variables") or comp_data.get(
                "required_variables"
            )
            if not vars_list:
                vars_list = ctx.component_manager.reader.get_component_variables(
                    component_id
                )
            if vars_list:
                components_for_ui[component_id] = {
                    "name": comp_data.get("name", component_id),
                    "variables": vars_list,
                }
        return jsonify({"components": components_for_ui}), 200
    except Exception as exc:
        logging.error(f"Failed to get variables: {exc}", exc_info=True)
        return jsonify({"error": "Failed to retrieve configuration variables."}), 500


def _handle_validate_selection(ctx: AppContext) -> Any:
    """Validate selected component IDs, template existence, and NixOS identifiers."""
    # noinspection PyBroadException
    try:
        data = request.get_json(force=True) or {}
        selected_components = data.get("selected_components")
        if not isinstance(selected_components, list):
            return jsonify({"error": "Missing or invalid selected_components"}), 400

        base_template_path = ctx.templates_path_obj
        all_comps = {
            comp["id"]: comp for comp in ctx.component_manager.get_all_components()
        }

        for component_id in selected_components:
            if isinstance(component_id, str) and component_id.startswith(
                ("nixsvc:", "nixpkg:")
            ):
                from drivers.nixos_renderer import NIXPKG_ATTR_PATTERN

                suffix = component_id.split(":", 1)[1].strip()
                if component_id.startswith(
                    "nixpkg:"
                ) and not NIXPKG_ATTR_PATTERN.fullmatch(suffix):
                    return (
                        jsonify(
                            {
                                "error": "Invalid Nixpkgs package identifier.",
                                "component_id": component_id,
                            }
                        ),
                        400,
                    )
                continue

            try:
                template_path_obj = ctx.app_mod.safe_join(
                    base_template_path, component_id
                )
            except ValueError:
                logging.warning(
                    "Validation failed for component ID: %s",
                    sanitize_log_value(component_id),
                )
                return (
                    jsonify(
                        {
                            "error": ("Invalid component ID format or path traversal."),
                            "component_id": component_id,
                        }
                    ),
                    400,
                )

            if not template_path_obj.exists():
                return (
                    jsonify(
                        {
                            "error": f"Template directory missing: '{component_id}'.",
                            "component_id": component_id,
                        }
                    ),
                    400,
                )
            comp_data = all_comps.get(component_id)
            if comp_data and comp_data.get("has_configuration"):
                variables_path = (
                    template_path_obj / "template-config" / "variables.json"
                )
                if not variables_path.is_file():
                    return (
                        jsonify(
                            {
                                "error": f"'variables.json' missing: '{component_id}'.",
                                "component_id": component_id,
                            }
                        ),
                        400,
                    )
        return jsonify({"message": "Selection is valid."}), 200
    except Exception as exc:
        logging.error(f"Validation process failed: {exc}", exc_info=True)
        return jsonify({"error": "An unexpected validation error occurred."}), 500


def _detect_internal_port_conflict(
    enriched_components: list[dict[str, Any]],
) -> str | None:
    """Return an error string if two selected components claim the same host port."""
    internal_port_map: dict[str, Any] = {}
    for component in enriched_components:
        for port_str in component.get("ports", []):
            if ":" in port_str:
                before_colon, *_ = port_str.split(":", 1)
                if before_colon.isdigit():
                    if before_colon in internal_port_map:
                        return (
                            f"Port {before_colon} is used by "
                            f"'{internal_port_map[before_colon]}' and "
                            f"'{component.get('name')}'."
                        )
                    internal_port_map[before_colon] = component.get("name")
    return None


def _handle_system_analyze(ctx: AppContext) -> Any:
    """Analyze selected components for internal/external port & volume conflicts."""
    data = request.get_json() or {}
    is_reinstallation = bool(data.get("is_reinstallation", False))
    devices = data.get("devices")
    raw_components = data.get("components")

    if not isinstance(devices, list) or not isinstance(raw_components, list):
        return jsonify({"error": "Missing 'devices' or 'components' list"}), 400

    all_comps_by_id = {
        comp["id"]: comp for comp in ctx.component_manager.get_all_components()
    }
    enriched = [
        {
            "id": raw.get("id"),
            "name": raw.get("name", raw.get("id")),
            "ports": raw.get("ports")
            or all_comps_by_id.get(raw.get("id"), {}).get("ports", []),
            "volumes": raw.get("volumes")
            or all_comps_by_id.get(raw.get("id"), {}).get("volumes", []),
        }
        for raw in raw_components
    ]

    conflict_msg = _detect_internal_port_conflict(enriched)
    if conflict_msg:
        return (
            jsonify(
                {
                    "status": "error",
                    "error": conflict_msg,
                    "internal_conflicts": [conflict_msg],
                }
            ),
            400,
        )

    device = next(iter(devices), None)
    if not isinstance(device, dict):
        return jsonify({"error": "No target devices provided for analysis."}), 400

    analysis_user = str(device.get("username") or "").strip()
    if not analysis_user and (
        str(device.get("target_type") or "").strip().lower() == "nixos"
    ):
        analysis_user = "root"
    scanner = ctx.app_mod.NodeScanner(
        username=analysis_user, password=device.get("password")
    )
    snapshot, err = scanner.get_system_snapshot(device.get("ip"))
    if err:
        logging.error(
            "Pre-deployment analysis failed for %s: %s",
            sanitize_log_value(device.get("ip")),
            sanitize_log_value(err),
        )
        return (
            jsonify(
                {"error": f"Failed to retrieve system details for analysis: {err}"}
            ),
            500,
        )

    external_conflicts, resource_warnings = ctx.app_mod.analyze_snapshot(
        enriched, snapshot, is_reinstallation
    )
    return (
        jsonify(
            {
                "status": "success",
                "internal_conflicts": [],
                "external_conflicts": external_conflicts,
                "resource_warnings": resource_warnings,
            }
        ),
        200,
    )


def register_catalog_analysis_routes(flask_app: Flask, ctx: AppContext) -> None:
    """Register software catalog, groups, variables, validation, and analysis routes."""

    @flask_app.route("/api/components", methods=["GET"])
    def api_components():
        # noinspection PyBroadException
        try:
            all_components = ctx.component_manager.get_all_components()
            return jsonify({comp["id"]: comp for comp in all_components}), 200
        except Exception as exc:
            logging.error(f"Failed to retrieve components: {exc}", exc_info=True)
            return jsonify({"error": "Failed to retrieve components."}), 500

    @flask_app.route("/get-available-software", methods=["POST"])
    def get_available_software():
        # noinspection PyBroadException
        try:
            return (
                jsonify(
                    {
                        "available_software": ctx.component_manager.get_all_components(
                            include_variables=True
                        ),
                        "available_packages": ctx.component_manager.get_all_packages(),
                    }
                ),
                200,
            )
        except Exception as exc:
            logging.error(f"Failed to get available software: {exc}", exc_info=True)
            return jsonify({"error": "Failed to retrieve software list."}), 500

    @flask_app.route("/get-software-groups", methods=["GET"])
    def get_software_groups():
        # noinspection PyBroadException
        try:
            return jsonify({"groups": _build_software_groups(ctx)}), 200
        except Exception as exc:
            logging.error(f"Failed to get software groups: {exc}", exc_info=True)
            return jsonify({"error": "Failed to retrieve software groups."}), 500

    @flask_app.route("/get-required-variables", methods=["POST"])
    def get_required_variables():
        return _handle_get_required_variables(ctx)

    @flask_app.route("/validate-selection", methods=["POST"])
    def validate_selection():
        return _handle_validate_selection(ctx)

    @flask_app.route("/api/v1/system/analyze", methods=["POST"])
    def system_analyze():
        return _handle_system_analyze(ctx)
