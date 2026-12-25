# src/managers/component_renderer.py
"""Template rendering and Docker Compose artifact generation for ComponentManager."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Set, cast

import yaml
from jinja2 import Environment, select_autoescape

logger = logging.getLogger(__name__)


def build_traefik_labels(
    component_id: str,
    traefik_host: str,
    fqdn_suffix: str,
    traefik_internal_port: int,
) -> List[str]:
    """Generates the standard Traefik labels for a service."""
    return [
        "traefik.enable=true",
        f"traefik.http.routers.{component_id}.entrypoints=websecure",
        (
            f"traefik.http.routers.{component_id}.rule="
            f"Host(`{traefik_host}.{fqdn_suffix}`)"
        ),
        f"traefik.http.routers.{component_id}.tls=true",
        (
            f"traefik.http.services.{component_id}.loadbalancer."
            f"server.port={traefik_internal_port}"
        ),
    ]


def build_traefik_labels_yaml_block(
    component_id: str,
    traefik_host: str,
    fqdn_suffix: str,
    traefik_internal_port: int,
) -> str:
    """Generates the standard Traefik labels as an indented YAML block string."""
    labels = build_traefik_labels(
        component_id, traefik_host, fqdn_suffix, traefik_internal_port
    )
    return "\n".join(f"      - {label}" for label in labels)


def _populate_render_context(
    manager: Any,
    component_id: str,
    component_details: Dict[str, Any],
    context: Dict[str, Any],
) -> None:
    """Populates default variables, engine flags, and Traefik labels in context."""
    for var_def in manager.reader.get_component_variables(component_id):
        var_id = var_def.get("id")
        if isinstance(var_id, str) and var_id not in context and "default" in var_def:
            context[var_id] = var_def["default"]

    context.setdefault("CONFIG_BASE_PATH", "../njorddeploy_data")
    context.setdefault("STORAGE_BASE_PATH", context["CONFIG_BASE_PATH"])
    context.setdefault("DATA_ROOT", "/opt/njorddeploy/data")
    context["CONTAINER_ENGINE"] = str(context.get("CONTAINER_ENGINE", "docker")).lower()
    context["TARGET_MODE"] = str(context.get("TARGET_MODE", "vm")).lower()

    has_traefik_support = component_details.get("has_traefik_support", False)
    context["has_traefik_support"] = has_traefik_support
    context["component_id"] = component_id
    context["component_version"] = (
        context.get("component_version")
        or component_details.get("component_version")
        or component_details.get("default_version")
        or "latest"
    )
    context["image_name"] = component_details.get("image_name", "")

    ui_port_var = component_details.get("ui_port_variable")
    if isinstance(ui_port_var, str) and ui_port_var not in context:
        context[ui_port_var] = component_details.get("traefik_internal_port") or 8080

    traefik_internal_port = component_details.get("traefik_internal_port")
    traefik_host = context.get("TRAEFIK_HOST")
    fqdn_suffix = context.get("FQDN_SUFFIX")

    excluded_ports: Set[int] = set()
    for var in component_details.get("required_variables", []):
        if var.get("type") == "port_exclude_traefik":
            var_id = var.get("id")
            if isinstance(var_id, str):
                val = context.get(var_id)
                try:
                    if isinstance(val, (str, int, float)):
                        excluded_ports.add(int(val))
                except (ValueError, TypeError):
                    pass

    is_excluded = (
        isinstance(traefik_internal_port, int)
        and traefik_internal_port in excluded_ports
    )
    should_generate = (
        has_traefik_support
        and isinstance(traefik_internal_port, int)
        and traefik_host is not None
        and fqdn_suffix is not None
        and not is_excluded
    )
    if should_generate:
        context["traefik_labels_yaml"] = manager._get_traefik_labels_yaml_block(
            component_id=component_id,
            traefik_host=str(traefik_host),
            fqdn_suffix=str(fqdn_suffix),
            traefik_internal_port=cast(int, traefik_internal_port),
        )
    else:
        context["traefik_labels_yaml"] = ""


def render_component_template(
    manager: Any,
    component_id: str,
    context: Dict[str, Any],
) -> str:
    """Loads a component's template, injects Traefik labels, and renders it."""
    component_details = manager.get_component_details(component_id)
    if not component_details:
        logger.error(f"Component '{component_id}' not found for rendering.")
        return "services: {}"

    _populate_render_context(manager, component_id, component_details, context)
    template_content = manager.get_component_template_content(component_id)

    try:
        jinja_env = Environment(autoescape=select_autoescape(["html", "xml"]))
        rendered = jinja_env.from_string(template_content).render(**context)

        if "{{ CONFIG_BASE_PATH }}" in rendered:
            logger.warning(
                f"Jinja missed CONFIG_BASE_PATH in {component_id}. "
                "Using brute force replace."
            )
            base_path = str(context.get("CONFIG_BASE_PATH", "../njorddeploy_data"))
            rendered = rendered.replace("{{ CONFIG_BASE_PATH }}", base_path)

        if "{{ STORAGE_BASE_PATH }}" in rendered:
            base_path = str(context.get("CONFIG_BASE_PATH", "../njorddeploy_data"))
            rendered = rendered.replace("{{ STORAGE_BASE_PATH }}", base_path)

        return rendered
    except Exception as e:
        logger.error(f"Error rendering template for {component_id}: {e}", exc_info=True)
        return f"# ERROR: Template rendering failed: {e}"


def _render_companion_config_templates(
    manager: Any,
    component_id: str,
    component_data: Dict[str, Any],
    render_context: Dict[str, Any],
    output_path: Path,
) -> None:
    """Renders auxiliary template-config files for a component into output_path/data."""
    config_templates = component_data.get("config_templates")
    if not isinstance(config_templates, dict):
        return

    for template_name, raw_location in config_templates.items():
        template_file = None
        if manager.private_templates_path:
            priv_file = (
                manager.private_templates_path
                / component_id
                / "template-config"
                / template_name
            )
            if priv_file.exists():
                template_file = priv_file
        if template_file is None:
            template_file = (
                manager.templates_path
                / component_id
                / "template-config"
                / template_name
            )
        if not template_file.exists():
            continue
        try:
            with open(template_file, "r", encoding="utf-8") as tf:
                template_content = tf.read()
            jinja_env = Environment(autoescape=select_autoescape(["html", "xml"]))
            rendered_config = jinja_env.from_string(template_content).render(
                **render_context
            )
            target_file_path = output_path / "data" / raw_location
            target_file_path.parent.mkdir(parents=True, exist_ok=True)
            with open(target_file_path, "w", encoding="utf-8") as tf_out:
                tf_out.write(rendered_config)
            logger.info(
                f"Generated config template {template_name} at {target_file_path}"
            )
        except Exception as config_err:
            logger.error(
                f"Error rendering config template {template_name} "
                f"for {component_id}: {config_err}",
                exc_info=True,
            )


def _merge_component_compose(
    component_id: str,
    rendered_yaml: str,
    docker_compose_data: Dict[str, Any],
) -> None:
    """Parses rendered component YAML, injects ID labels, and merges into compose."""
    try:
        comp_compose = yaml.safe_load(rendered_yaml)
        if not isinstance(comp_compose, dict):
            comp_compose = {}
    except yaml.YAMLError as e:
        logger.error(f"YAML Syntax Error in component '{component_id}': {e}")
        return

    if "version" in comp_compose:
        docker_compose_data["version"] = comp_compose["version"]

    new_services = comp_compose.get("services", {})
    for _svc_name, svc_def in new_services.items():
        if not isinstance(svc_def, dict):
            continue
        if "labels" not in svc_def or svc_def["labels"] is None:
            svc_def["labels"] = []
        label_val = f"njorddeploy.component.id={component_id}"
        if isinstance(svc_def["labels"], list):
            if label_val not in svc_def["labels"]:
                svc_def["labels"].append(label_val)
        elif isinstance(svc_def["labels"], dict):
            svc_def["labels"]["njorddeploy.component.id"] = component_id

    docker_compose_data["services"].update(new_services)
    for net_name, net_def in comp_compose.get("networks", {}).items():
        if net_name not in docker_compose_data.get("networks", {}):
            net_copy = net_def.copy()
            net_copy.setdefault("external", False)
            docker_compose_data["networks"][net_name] = net_copy
    docker_compose_data["volumes"].update(comp_compose.get("volumes", {}))


def generate_deployment_artifacts(
    manager: Any,
    selected_components_data: List[Dict[str, Any]],
    global_vars: Dict[str, Any],
    output_path: Path,
) -> None:
    """Generates docker-compose.yml, deployment_context.json, and .env files."""
    logger.info("Starting deployment artifact generation.")
    output_path.mkdir(parents=True, exist_ok=True)

    docker_compose_data: Dict[str, Any] = {
        "services": {},
        "networks": {"njorddeploy_net": {"external": True}},
        "volumes": {},
    }

    deployment_context = global_vars.copy()
    deployment_context["CONFIG_BASE_PATH"] = "../njorddeploy_data"
    deployment_context.setdefault("DATA_ROOT", "/opt/njorddeploy/data")
    deployment_context["CONTAINER_ENGINE"] = str(
        deployment_context.get("CONTAINER_ENGINE", "docker")
    ).lower()
    deployment_context["TARGET_MODE"] = str(
        deployment_context.get("TARGET_MODE", "vm")
    ).lower()

    component_ids: List[str] = [
        str(comp_id)
        for comp in selected_components_data
        if (comp_id := comp.get("id")) is not None
    ]
    sorted_ids = manager.sort_components_by_master_order(component_ids)
    comp_data_map = {comp.get("id"): comp for comp in selected_components_data}

    for component_id in sorted_ids:
        component_data = comp_data_map.get(component_id)
        if not component_data:
            continue
        render_context = deployment_context.copy()
        rendered_yaml = manager.render_component_template(component_id, render_context)
        _render_companion_config_templates(
            manager, component_id, component_data, render_context, output_path
        )
        _merge_component_compose(component_id, rendered_yaml, docker_compose_data)

    logger.info("Writing final artifacts.")
    with open(output_path / "docker-compose.yml", "w", encoding="utf-8") as f:
        yaml.dump(docker_compose_data, f, sort_keys=False)
    with open(output_path / "deployment_context.json", "w", encoding="utf-8") as f:
        json.dump(deployment_context, f, indent=2, sort_keys=True)
    with open(output_path / ".env", "w", encoding="utf-8") as f:
        for key, value in deployment_context.items():
            if isinstance(value, (str, int, float, bool)):
                f.write(f"{key}={value}\n")
    logger.info("Artifact generation completed.")
