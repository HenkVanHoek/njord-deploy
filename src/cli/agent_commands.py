# src/cli/agent_commands.py
"""Agent-friendly CLI helpers for dry-run planning, JSON output, and validation."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from utils.component_validator import (
    VALID_ENGINES,
    render_and_validate_engines,
    validate_component_bundle,
)
from utils.container_engine import get_configured_engine
from utils.security_utils import redact_credentials


def plan_cli_deployment(component_mgr: Any, config: Dict[str, Any]) -> Dict[str, Any]:
    """Run a non-mutating dry-run deployment plan for the headless CLI."""
    devices: List[Dict[str, Any]] = []
    if isinstance(config.get("devices"), list):
        devices = config["devices"]
    elif isinstance(config.get("target"), dict):
        devices = [config["target"]]

    first_device = next(iter(devices), {})
    target_ip = str(first_device.get("ip", "")).strip()
    if not target_ip:
        return {
            "ok": False,
            "mode": "dry_run",
            "error": {
                "code": "E_INVALID_INPUT",
                "message": "No target device IP specified in configuration.",
            },
        }

    selected_ids: List[str] = (
        config.get("components") or config.get("selected_components") or []
    )
    if not selected_ids:
        return {
            "ok": False,
            "mode": "dry_run",
            "error": {
                "code": "E_INVALID_INPUT",
                "message": "No components selected for deployment.",
            },
        }

    global_vars: Dict[str, str] = dict(
        config.get("env_vars") or config.get("global_vars") or {}
    )
    engine = str(
        config.get("engine")
        or global_vars.get("CONTAINER_ENGINE")
        or get_configured_engine()
    ).lower()
    if engine not in VALID_ENGINES:
        return {
            "ok": False,
            "mode": "dry_run",
            "error": {
                "code": "E_INVALID_INPUT",
                "message": f"Unsupported container engine '{engine}'.",
            },
        }

    all_components = component_mgr.get_all_components()
    comp_map = {str(c.get("id")): c for c in all_components if c.get("id")}
    invalid_ids = [cid for cid in selected_ids if cid not in comp_map]
    if invalid_ids:
        return {
            "ok": False,
            "mode": "dry_run",
            "error": {
                "code": "E_NOT_FOUND",
                "message": f"Unknown component IDs: {', '.join(invalid_ids)}.",
            },
        }

    render_summary: Dict[str, Any] = {}
    for cid in selected_ids:
        comp = comp_map[cid]
        tpl = component_mgr.get_component_template_content(cid) or ""
        vars_list = comp.get("required_variables", [])
        rendered = render_and_validate_engines(
            cid, comp, tpl, vars_list, engines=(engine,)
        )
        eng_res = rendered[engine]
        render_summary[cid] = eng_res
        if eng_res.get("supported") and not eng_res.get("ok"):
            return {
                "ok": False,
                "mode": "dry_run",
                "error": {
                    "code": "E_VALIDATION_FAILED",
                    "message": redact_credentials(
                        f"Dry-run render failed for '{cid}': {eng_res.get('error')}"
                    ),
                },
            }

    return {
        "ok": True,
        "mode": "dry_run",
        "target": {
            "ip": target_ip,
            "username": str(first_device.get("username", "root")),
            "port": int(first_device.get("port", 22)),
            "engine": engine,
        },
        "components": list(selected_ids),
        "render_summary": render_summary,
        "error": None,
    }


def validate_component_cli(
    component_mgr: Any,
    component_id: str,
    engines: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Validate an existing catalog component for the headless CLI."""
    details = component_mgr.get_component_details(component_id)
    if not details:
        return {
            "ok": False,
            "data": None,
            "error": {
                "code": "E_NOT_FOUND",
                "message": f"Component '{component_id}' not found.",
            },
        }

    all_comps = component_mgr.get_all_components(include_variables=False)
    known_ids = {str(c.get("id")) for c in all_comps if c.get("id")}
    metadata = {k: v for k, v in details.items() if k != "required_variables"}
    template_content = component_mgr.get_component_template_content(component_id) or ""
    variables = details.get("required_variables", [])

    report = validate_component_bundle(
        component_id=component_id,
        metadata=metadata,
        template_content=template_content,
        variables=variables,
        known_component_ids=known_ids,
        engines=engines or ["docker", "podman"],
    )
    return {
        "ok": bool(report["valid"]),
        "data": report,
        "error": (
            None
            if report["valid"]
            else {
                "code": (
                    "E_SOVEREIGNTY_BLOCKED"
                    if report["sovereignty_blockers"]
                    else "E_VALIDATION_FAILED"
                ),
                "message": f"Validation failed for component '{component_id}'.",
            }
        ),
    }
