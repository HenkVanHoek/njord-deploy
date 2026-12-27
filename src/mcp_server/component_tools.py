# src/mcp_server/component_tools.py
"""Catalog discovery, validation, and fail-closed component creation MCP tools."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from mcp_server.policy import (
    E_ALREADY_EXISTS,
    E_INVALID_INPUT,
    E_NOT_FOUND,
    E_SOVEREIGNTY_BLOCKED,
    E_VALIDATION_FAILED,
    E_WRITE_DISABLED,
    McpSecurityPolicy,
    error_response,
    ok_response,
)
from utils.component_validator import (
    VALID_ENGINES,
    VALID_TARGET_MODES,
    validate_component_bundle,
)
from utils.failed_components import load_untestable_components


def extract_header_fields(template_content: str) -> Dict[str, str]:
    """Parse leading comment header lines from a compose template."""
    headers: Dict[str, str] = {}
    for line in template_content.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if not stripped.startswith("#"):
            break
        comment = stripped[1:].strip()
        if ":" in comment:
            key, val = comment.split(":", 1)
            headers[key.strip()] = val.strip().strip('"').strip("'")
    return headers


def handle_list_components(
    args: Dict[str, Any],
    *,
    component_mgr: Any,
    failed_doc_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Tool 1: List and filter available catalog components."""
    query = str(args.get("query", "")).strip().lower()
    group_filter = str(args.get("group", "")).strip().lower()
    engine = args.get("engine")
    target_mode = args.get("target_mode")
    include_untestable = bool(args.get("include_untestable", False))

    if engine is not None and engine not in VALID_ENGINES:
        return error_response(
            E_INVALID_INPUT, f"Invalid engine '{engine}': use 'docker' or 'podman'."
        )
    if target_mode is not None and target_mode not in VALID_TARGET_MODES:
        return error_response(
            E_INVALID_INPUT,
            f"Invalid target_mode '{target_mode}': use 'lxc' or 'vm'.",
        )

    untestable = load_untestable_components(failed_doc_path)
    all_comps = component_mgr.get_all_components(include_variables=False)
    items: List[Dict[str, Any]] = []

    for comp in all_comps:
        cid = str(comp.get("id", ""))
        if not include_untestable and cid in untestable:
            continue
        if group_filter and str(comp.get("group", "")).lower() != group_filter:
            continue
        if query:
            haystack = (
                f"{cid} {comp.get('name', '')} {comp.get('description', '')} "
                f"{' '.join(comp.get('tags', []))}"
            ).lower()
            if query not in haystack:
                continue

        matrix = comp.get("supported_matrix")
        if isinstance(matrix, dict):
            if engine and engine not in matrix.get("engines", list(VALID_ENGINES)):
                continue
            if target_mode and target_mode not in matrix.get(
                "modes", list(VALID_TARGET_MODES)
            ):
                continue

        entry: Dict[str, Any] = {
            "id": cid,
            "name": comp.get("name", cid),
            "group": comp.get("group", ""),
            "description": comp.get("description", ""),
            "has_ui": bool(comp.get("has_ui", False)),
            "requires_root": bool(comp.get("requires_root", False)),
            "podman_mode": comp.get("podman_mode", "rootless"),
            "supported_matrix": matrix
            or {"modes": ["lxc", "vm"], "engines": ["docker", "podman"]},
        }
        if cid in untestable:
            entry["untestable_reason"] = untestable[cid].get("reason", "")
        items.append(entry)

    return ok_response({"count": len(items), "components": items})


def handle_get_component(args: Dict[str, Any], *, component_mgr: Any) -> Dict[str, Any]:
    """Tool 2: Return full contract metadata and variables for one component."""
    comp_id = str(args.get("component_id", "")).strip()
    if not comp_id:
        return error_response(E_INVALID_INPUT, "'component_id' is required.")

    details = component_mgr.get_component_details(comp_id)
    if not details:
        return error_response(E_NOT_FOUND, f"Component '{comp_id}' not found.")

    template_content = component_mgr.get_component_template_content(comp_id)
    sanitized_vars: List[Dict[str, Any]] = []
    for var in details.get("required_variables", []):
        var_copy = dict(var)
        if var_copy.get("type") == "password" and "default" in var_copy:
            var_copy["default"] = "<set-via-env-file>"
        sanitized_vars.append(var_copy)

    return ok_response(
        {
            "id": comp_id,
            "metadata": {k: v for k, v in details.items() if k != "required_variables"},
            "variables": sanitized_vars,
            "template_headers": extract_header_fields(template_content or ""),
        }
    )


def handle_validate_component(
    args: Dict[str, Any],
    *,
    component_mgr: Any,
    failed_doc_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Tool 6: Validate an existing component or inline draft across engines."""
    comp_id = str(args.get("component_id", "")).strip()
    if not comp_id:
        return error_response(E_INVALID_INPUT, "'component_id' is required.")

    all_comps = component_mgr.get_all_components(include_variables=False)
    known_ids = {str(c.get("id")) for c in all_comps if c.get("id")}

    if "metadata" in args or "docker_compose" in args:
        metadata = args.get("metadata") or {}
        template_content = str(args.get("docker_compose", ""))
        variables = args.get("variables") or []
        config_templates = args.get("config_templates") or {}
    else:
        details = component_mgr.get_component_details(comp_id)
        if not details:
            return error_response(E_NOT_FOUND, f"Component '{comp_id}' not found.")
        metadata = {k: v for k, v in details.items() if k != "required_variables"}
        template_content = component_mgr.get_component_template_content(comp_id) or ""
        variables = details.get("required_variables", [])
        config_templates = {}

    engines = args.get("engines") or ["docker", "podman"]
    target_mode = str(args.get("target_mode", "vm")).lower()

    report = validate_component_bundle(
        component_id=comp_id,
        metadata=metadata,
        template_content=template_content,
        variables=variables,
        config_templates=config_templates,
        known_component_ids=known_ids,
        engines=engines,
        target_mode=target_mode,
        failed_doc_path=failed_doc_path,
    )

    if report["sovereignty_blockers"]:
        return error_response(
            E_SOVEREIGNTY_BLOCKED,
            "Component rejected by NjordDeploy Sovereignty Gate.",
            details=report,
            warnings=report["warnings"],
        )
    return ok_response(report, warnings=report["warnings"])


def _persist_draft_files(
    component_mgr: Any,
    comp_id: str,
    is_existing: bool,
    metadata: Dict[str, Any],
    docker_compose: str,
    variables: List[Dict[str, Any]],
    config_templates: Dict[str, str],
) -> List[str]:
    """Write validated component metadata, compose template, variables, and configs."""
    meta_to_save = dict(metadata)
    written_files: List[str] = []

    if not is_existing:
        component_mgr.create_component(comp_id, str(meta_to_save.get("name", comp_id)))

    if config_templates:
        templates_root = Path(component_mgr.templates_path).resolve()
        cfg_dir = (templates_root / comp_id / "template-config").resolve()
        cfg_dir.mkdir(parents=True, exist_ok=True)
        cfg_map = dict(meta_to_save.get("config_templates") or {})
        for filename, content in config_templates.items():
            target_file = (cfg_dir / filename).resolve()
            target_file.write_text(content, encoding="utf-8")
            cfg_map[filename] = f"{comp_id}/{filename}"
            written_files.append(str(target_file))
        meta_to_save["config_templates"] = cfg_map

    component_mgr.update_component_template_content(comp_id, docker_compose)
    component_mgr.update_component_variables(comp_id, {"variables": variables})
    component_mgr.update_component_metadata(comp_id, meta_to_save)

    tpl_root = Path(component_mgr.templates_path) / comp_id
    written_files.extend(
        [
            str(tpl_root / "docker-compose.template.yml"),
            str(tpl_root / "template-config" / "variables.json"),
            str(component_mgr.metadata_file),
        ]
    )
    return written_files


def handle_create_component_draft(
    args: Dict[str, Any],
    *,
    component_mgr: Any,
    policy: McpSecurityPolicy,
    failed_doc_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Tool 7: Persist a validated component draft locally (fail-closed)."""
    if not policy.allow_component_write:
        return error_response(
            E_WRITE_DISABLED,
            "Component creation is disabled by default (fail-closed). "
            "Restart run_mcp.py with --allow-component-write to enable local "
            "draft writes.",
        )

    comp_id = str(args.get("component_id", "")).strip()
    metadata = args.get("metadata")
    docker_compose = args.get("docker_compose")
    variables = args.get("variables")
    config_templates = args.get("config_templates") or {}
    overwrite = bool(args.get("overwrite", False))

    if (
        not comp_id
        or not isinstance(metadata, dict)
        or not isinstance(docker_compose, str)
        or not isinstance(variables, list)
    ):
        return error_response(
            E_INVALID_INPUT,
            "component_id, metadata (dict), docker_compose (str), and "
            "variables (list) are required.",
        )

    all_comps = component_mgr.get_all_components(include_variables=False)
    known_ids = {str(c.get("id")) for c in all_comps if c.get("id")}
    is_existing = comp_id in known_ids

    if is_existing and not overwrite:
        return error_response(
            E_ALREADY_EXISTS,
            f"Component '{comp_id}' already exists. Pass overwrite=true to "
            "update an existing draft.",
        )

    report = validate_component_bundle(
        component_id=comp_id,
        metadata=metadata,
        template_content=docker_compose,
        variables=variables,
        config_templates=config_templates,
        known_component_ids=known_ids,
        failed_doc_path=failed_doc_path,
    )
    if report["sovereignty_blockers"]:
        return error_response(
            E_SOVEREIGNTY_BLOCKED,
            "Component rejected by NjordDeploy Sovereignty Gate.",
            details=report,
            warnings=report["warnings"],
        )
    if not report["valid"]:
        return error_response(
            E_VALIDATION_FAILED,
            "Component draft failed validation and was not written.",
            details=report,
            warnings=report["warnings"],
        )

    written_files = _persist_draft_files(
        component_mgr,
        comp_id,
        is_existing,
        metadata,
        docker_compose,
        variables,
        config_templates,
    )
    return ok_response(
        {
            "component_id": comp_id,
            "created": not is_existing,
            "written_files": written_files,
            "validation": report,
        },
        warnings=report["warnings"],
    )
