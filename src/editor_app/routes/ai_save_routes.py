# src/editor_app/routes/ai_save_routes.py
"""AI-generated component persistence with SSTI and path-traversal guardrails."""

import logging
import os
import re
from typing import Any

from flask import Flask, abort, jsonify, request
from werkzeug.exceptions import HTTPException
from werkzeug.utils import secure_filename

from utils.security_utils import sanitize_log_value

from .context import EditorAppContext

SSTI_FORBIDDEN_PATTERNS = (
    "__class__",
    "__mro__",
    "__subclasses__",
    "__globals__",
    "__builtins__",
    "__import__",
    "eval(",
    "exec(",
    "os.popen",
    "subprocess",
)


def _strip_jinja_delimiters(text: str, open_tok: str, close_tok: str, repl: str) -> str:
    """Strip Jinja delimiter spans deterministically without backtracking regex."""
    result = text
    while open_tok in result:
        start_idx = result.find(open_tok)
        end_idx = result.find(close_tok, start_idx + len(open_tok))
        if end_idx == -1:
            break
        result = result[:start_idx] + repl + result[end_idx + len(close_tok) :]
    return result


def _infer_docker_service_name(docker_compose: Any) -> str | None:
    """Extract the first service name from a Jinja-templated Docker Compose file."""
    if not isinstance(docker_compose, str):
        return None
    try:
        import yaml  # type: ignore[import-untyped]

        cleaned = _strip_jinja_delimiters(docker_compose, "{#", "#}", "")
        cleaned = _strip_jinja_delimiters(cleaned, "{%", "%}", "# jinja block")
        cleaned = _strip_jinja_delimiters(cleaned, "{{", "}}", "JINJA_VAR")
        compose_data = yaml.safe_load(cleaned)
        if isinstance(compose_data, dict):
            services = compose_data.get("services")
            if isinstance(services, dict) and services:
                first_svc, *_ = list(services.keys())
                return str(first_svc)
    except Exception as parse_err:
        logging.warning(f"Failed to parse compose for service name: {parse_err}")
    return None


def _validate_ai_save_inputs(data: dict[str, Any]) -> tuple[str, str]:
    """Validate component ID format and check compose template for SSTI."""
    raw_component_id = data.get("id")
    if not raw_component_id or not isinstance(raw_component_id, str):
        abort(400, "A valid component ID is required")
    component_id = str(raw_component_id).strip()
    if not re.match(r"^[a-z0-9-]+$", component_id):
        abort(400, "Component ID must be alphanumeric and hyphens only")

    docker_compose = data.get("docker_compose")
    if isinstance(docker_compose, str):
        for pattern in SSTI_FORBIDDEN_PATTERNS:
            if pattern in docker_compose:
                abort(
                    400,
                    f"Security violation: Forbidden template expression '{pattern}'",
                )
    return component_id, secure_filename(component_id)


def _write_ai_config_templates(
    cm: Any,
    component_id: str,
    safe_component_id: str,
    config_templates: dict[str, str],
    metadata: dict[str, Any],
) -> None:
    """Persist auxiliary config files safely inside the component's template-config."""
    if not config_templates:
        return
    templates_root_path = cm.templates_path.resolve()
    config_dir = templates_root_path / safe_component_id / "template-config"
    safe_base = str(config_dir.resolve())
    if not safe_base.startswith(str(templates_root_path)):
        abort(400, "Path traversal attempt detected")

    config_dir.mkdir(parents=True, exist_ok=True)
    metadata.setdefault("config_templates", {})
    for template_name, content in config_templates.items():
        safe_name = secure_filename(os.path.basename(template_name))
        if not re.match(r"^[a-zA-Z0-9._-]+$", safe_name):
            abort(400, "Invalid configuration template filename")

        requested_path = os.path.realpath(os.path.join(safe_base, safe_name))
        if not requested_path.startswith(safe_base):
            abort(400, "Path traversal attempt detected")

        with open(requested_path, "w", encoding="utf-8") as fh:
            fh.write(content)
        metadata["config_templates"][safe_name] = f"{component_id}/{safe_name}"
    metadata["has_configuration"] = True


def _persist_ai_component(
    ctx: EditorAppContext,
    component_id: str,
    safe_component_id: str,
    data: dict[str, Any],
):
    """Write AI-generated component folder, templates, variables, and metadata."""
    cm = ctx.component_manager
    metadata = data.get("metadata") or {}
    docker_compose = data.get("docker_compose")
    variables = data.get("variables") or []
    config_templates = data.get("config_templates") or {}
    overwrite = data.get("overwrite", False)
    name = metadata.get("name", component_id.capitalize())

    components = cm.load_metadata().get("components", {})
    is_existing = component_id in components
    if is_existing and not overwrite:
        suggested_id = ctx.app_mod.suggest_unique_component_id(
            component_id, list(components.keys())
        )
        return (
            jsonify(
                {
                    "error": f"Component '{component_id}' already exists.",
                    "code": "component_exists",
                    "component_id": component_id,
                    "suggested_id": suggested_id,
                }
            ),
            409,
        )

    if "docker_service_name" not in metadata:
        inferred = _infer_docker_service_name(docker_compose)
        if inferred:
            metadata["docker_service_name"] = inferred

    if not is_existing:
        cm.create_component(component_id, name)
    else:
        comp_dir = cm.templates_path.resolve() / safe_component_id
        (comp_dir / "template-config").mkdir(parents=True, exist_ok=True)

    if isinstance(docker_compose, str) and docker_compose:
        cm.update_component_template_content(component_id, docker_compose)
    cm.update_component_variables(component_id, {"variables": variables})
    _write_ai_config_templates(
        cm, component_id, safe_component_id, config_templates, metadata
    )

    try:
        cm.update_component_metadata(component_id, metadata)
    except KeyError:
        current_meta = cm.load_metadata()
        current_meta.setdefault("components", {})[component_id] = metadata
        cm.save_metadata()

    meta_data = cm.load_metadata()
    order = meta_data.setdefault("_njorddeploy", {}).setdefault("components_order", [])
    if component_id not in order:
        order.append(component_id)
    cm.save_metadata()
    return jsonify({"status": "created"}), 201


def register_ai_save_routes(flask_app: Flask, ctx: EditorAppContext) -> None:
    """Register the /api/components/ai persistence endpoint."""

    @flask_app.route("/api/components/ai", methods=["POST"])
    def save_ai_component():
        data = request.get_json() or {}
        component_id, safe_component_id = _validate_ai_save_inputs(data)
        try:
            return _persist_ai_component(ctx, component_id, safe_component_id, data)
        except HTTPException:
            raise
        except ValueError as ve:
            err_msg = str(ve)
            if "already exists" in err_msg:
                msg = "Component already exists"
            elif "invalid" in err_msg.lower():
                msg = "Invalid component ID format"
            else:
                msg = "Failed to save component due to validation error"
            return jsonify({"error": msg}), 400
        except Exception as e:
            logging.error(
                "Failed to save AI component %s: %s",
                sanitize_log_value(component_id),
                sanitize_log_value(e),
                exc_info=True,
            )
            return (
                jsonify({"error": "Failed to save component due to an internal error"}),
                500,
            )
