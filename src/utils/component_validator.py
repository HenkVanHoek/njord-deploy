# src/utils/component_validator.py
"""Single Source of Truth component policy, Sovereignty, and dual-engine validator.

Combines structural schema checks (`component_schema_checks.py`) with:
- Template security guardrails (SSTI, container naming, compose structure)
- 4-line template header metadata contract
- Sovereignty Gate & excluded/hardware-dependent component policies
- Dual-engine (Docker & Rootless Podman) Jinja2 + YAML dry-run rendering
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import yaml  # type: ignore[import-untyped]
from jinja2 import Environment, select_autoescape

from utils.component_schema_checks import (
    COMPONENT_ID_PATTERN,
    DEFAULT_SCHEMA_PATH,
    VALID_AUTH_TYPES,
    VALID_ENGINES,
    VALID_PODMAN_MODES,
    VALID_PROTOCOLS,
    VALID_TARGET_MODES,
    VALID_VARIABLE_TYPES,
    load_component_schema,
    validate_config_template_names,
    validate_metadata_schema,
    validate_variables_schema,
)
from utils.failed_components import load_untestable_components

SSTI_FORBIDDEN_PATTERNS: Tuple[str, ...] = (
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

REQUIRED_TEMPLATE_HEADERS: Tuple[str, ...] = (
    "status:",
    "last_tested_version:",
    "platform_notes:",
    "breaking_changes:",
)

# Open-Washing / Sovereignty Gate permanent rejections (ARCHITECTURE.md §21)
SOVEREIGNTY_BLOCKED_IDS: frozenset[str] = frozenset(
    {"papermark", "papermark-s3", "papermark-standalone"}
)
SOVEREIGNTY_BLOCKED_SIGNATURES: Tuple[str, ...] = (
    "upstash.io",
    "edge-config.vercel.com",
)

__all__ = [
    "COMPONENT_ID_PATTERN",
    "DEFAULT_SCHEMA_PATH",
    "REQUIRED_TEMPLATE_HEADERS",
    "SOVEREIGNTY_BLOCKED_IDS",
    "SOVEREIGNTY_BLOCKED_SIGNATURES",
    "SSTI_FORBIDDEN_PATTERNS",
    "VALID_AUTH_TYPES",
    "VALID_ENGINES",
    "VALID_PODMAN_MODES",
    "VALID_PROTOCOLS",
    "VALID_TARGET_MODES",
    "VALID_VARIABLE_TYPES",
    "check_sovereignty_and_exclusions",
    "check_ssti_patterns",
    "load_component_schema",
    "render_and_validate_engines",
    "strip_jinja_delimiters",
    "validate_component_bundle",
    "validate_compose_structure",
    "validate_config_template_names",
    "validate_metadata_schema",
    "validate_template_headers",
    "validate_variables_schema",
]


def strip_jinja_delimiters(text: str, open_tok: str, close_tok: str, repl: str) -> str:
    """Strip Jinja delimiter spans deterministically without backtracking regex."""
    result = text
    while open_tok in result:
        start_idx = result.find(open_tok)
        end_idx = result.find(close_tok, start_idx + len(open_tok))
        if end_idx == -1:
            break
        result = result[:start_idx] + repl + result[end_idx + len(close_tok) :]
    return result


def check_ssti_patterns(template_content: str) -> List[str]:
    """Return policy violations for any forbidden SSTI expression in a template."""
    return [
        f"Security violation: Forbidden template expression '{pattern}'."
        for pattern in SSTI_FORBIDDEN_PATTERNS
        if pattern in template_content
    ]


def validate_template_headers(template_content: str) -> List[str]:
    """Verify that the 4 mandatory comment headers appear at top of template."""
    found: Set[str] = set()
    for line in template_content.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            comment = stripped[1:].strip()
            for field in REQUIRED_TEMPLATE_HEADERS:
                if comment.startswith(field):
                    found.add(field)
        else:
            break
    missing = [f for f in REQUIRED_TEMPLATE_HEADERS if f not in found]
    if missing:
        return [
            "Missing required template header comment(s): " + ", ".join(missing) + "."
        ]
    return []


def validate_compose_structure(
    template_content: str,
) -> Tuple[List[str], List[str], Dict[str, Any]]:
    """Validate raw Jinja compose template YAML structure and naming policies."""
    errors: List[str] = []
    warnings: List[str] = []

    cleaned = strip_jinja_delimiters(template_content, "{#", "#}", "")
    cleaned = strip_jinja_delimiters(cleaned, "{%", "%}", "# jinja block")
    cleaned = strip_jinja_delimiters(cleaned, "{{", "}}", "JINJA_VAR")

    try:
        parsed = yaml.safe_load(cleaned)
    except yaml.YAMLError as exc:
        return (
            [f"YAML Parsing Failed: The template content is not valid YAML. ({exc})"],
            warnings,
            {},
        )

    if not isinstance(parsed, dict):
        return (["Compose template must evaluate to a YAML mapping."], warnings, {})

    if "version" in parsed:
        warnings.append(
            "Compose Spec recommends omitting the deprecated top-level 'version' key."
        )

    services = parsed.get("services")
    if not isinstance(services, dict) or not services:
        errors.append("Compose template must define a non-empty 'services' mapping.")
        return errors, warnings, parsed

    for service_name, service_data in services.items():
        if not isinstance(service_data, dict):
            continue

        build_data = service_data.get("build")
        if isinstance(build_data, dict) and "pull_policy" in build_data:
            errors.append(
                f"Validation Error: In service '{service_name}', 'pull_policy' is "
                "nested inside the 'build' block. Place it at the service level "
                "instead."
            )

        container_name = service_data.get("container_name")
        if isinstance(container_name, str) and container_name:
            if not container_name.lower().startswith("njorddeploy-"):
                errors.append(
                    f"Naming Violation: container_name '{container_name}' for "
                    f"service '{service_name}' must start with 'njorddeploy-'."
                )

    networks = parsed.get("networks")
    if not isinstance(networks, dict) or "njorddeploy_net" not in networks:
        warnings.append(
            "Compose template does not declare external network 'njorddeploy_net'."
        )

    return errors, warnings, parsed


def check_sovereignty_and_exclusions(
    component_id: str,
    template_content: str,
    *,
    failed_doc_path: Optional[Path] = None,
) -> Tuple[List[str], List[str]]:
    """Enforce Sovereignty Gate blockers and surface untestable/hardware warnings."""
    blockers: List[str] = []
    warnings: List[str] = []

    if component_id.lower() in SOVEREIGNTY_BLOCKED_IDS:
        blockers.append(
            f"Sovereignty Gate rejection: '{component_id}' is permanently blocked "
            "(Open-Washing / cloud-tethered policy)."
        )

    lower_template = template_content.lower()
    for signature in SOVEREIGNTY_BLOCKED_SIGNATURES:
        if signature in lower_template:
            blockers.append(
                f"Sovereignty Gate rejection: Template references mandatory cloud "
                f"service signature '{signature}'."
            )

    untestable = load_untestable_components(failed_doc_path)
    if component_id in untestable:
        reason = untestable[component_id].get("reason", "Hardware/specialized target.")
        warnings.append(
            f"Component '{component_id}' is marked hardware-dependent/untestable "
            f"in FAILED_COMPONENTS.md: {reason}"
        )

    return blockers, warnings


def render_and_validate_engines(
    component_id: str,
    metadata: Dict[str, Any],
    template_content: str,
    variables: List[Dict[str, Any]],
    *,
    engines: Iterable[str] = ("docker", "podman"),
    target_mode: str = "vm",
) -> Dict[str, Dict[str, Any]]:
    """Render template with Jinja2 for each target engine and parse resulting YAML."""
    matrix = metadata.get("supported_matrix")
    supported_engines = (
        set(matrix["engines"])
        if isinstance(matrix, dict) and isinstance(matrix.get("engines"), list)
        else set(VALID_ENGINES)
    )

    base_context: Dict[str, Any] = {
        "CONFIG_BASE_PATH": "../njorddeploy_data",
        "STORAGE_BASE_PATH": "../njorddeploy_data",
        "DATA_ROOT": "/opt/njorddeploy/data",
        "TARGET_MODE": target_mode.lower(),
        "component_id": component_id,
        "component_version": metadata.get("component_version") or "latest",
        "image_name": metadata.get("image_name") or f"example/{component_id}",
        "has_traefik_support": bool(metadata.get("has_traefik_support", False)),
        "traefik_labels_yaml": "",
        "TZ": "Europe/Amsterdam",
        "PUID": "1000",
        "PGID": "1000",
    }
    for var in variables:
        if isinstance(var, dict):
            var_id = var.get("id") or var.get("name")
            if isinstance(var_id, str) and var_id:
                default_val = var.get("default")
                if default_val is not None and str(default_val) != "":
                    base_context[var_id] = str(default_val)
                elif var.get("type") == "port":
                    base_context[var_id] = "8080"
                else:
                    base_context[var_id] = "dryrun_placeholder"

    jinja_env = Environment(autoescape=select_autoescape(["html", "xml"]))
    results: Dict[str, Dict[str, Any]] = {}

    for engine in engines:
        eng = engine.lower()
        if eng not in supported_engines:
            results[eng] = {
                "supported": False,
                "ok": True,
                "services": [],
                "ports": [],
                "error": None,
            }
            continue

        ctx = dict(base_context)
        ctx["CONTAINER_ENGINE"] = eng
        try:
            rendered = jinja_env.from_string(template_content).render(**ctx)
            parsed = yaml.safe_load(rendered)
            if not isinstance(parsed, dict) or not isinstance(
                parsed.get("services"), dict
            ):
                results[eng] = {
                    "supported": True,
                    "ok": False,
                    "services": [],
                    "ports": [],
                    "error": "Rendered output does not contain a 'services' mapping.",
                }
                continue

            svc_names = list(parsed["services"].keys())
            ports: List[str] = []
            for svc_cfg in parsed["services"].values():
                if isinstance(svc_cfg, dict) and isinstance(svc_cfg.get("ports"), list):
                    ports.extend(str(p) for p in svc_cfg["ports"])

            results[eng] = {
                "supported": True,
                "ok": True,
                "services": svc_names,
                "ports": ports,
                "error": None,
            }
        except Exception as exc:
            results[eng] = {
                "supported": True,
                "ok": False,
                "services": [],
                "ports": [],
                "error": str(exc),
            }

    return results


def validate_component_bundle(
    component_id: str,
    metadata: Dict[str, Any],
    template_content: str,
    variables: List[Dict[str, Any]],
    *,
    config_templates: Optional[Dict[str, str]] = None,
    known_component_ids: Optional[Set[str]] = None,
    engines: Iterable[str] = ("docker", "podman"),
    target_mode: str = "vm",
    require_headers: bool = True,
    failed_doc_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Run the full NjordDeploy validation pipeline on a component bundle."""
    schema_errors: List[str] = []
    policy_violations: List[str] = []
    warnings: List[str] = []

    schema_errors.extend(
        validate_metadata_schema(
            component_id, metadata, known_component_ids=known_component_ids
        )
    )
    schema_errors.extend(validate_variables_schema(variables))

    if config_templates:
        policy_violations.extend(validate_config_template_names(config_templates))

    if not isinstance(template_content, str) or not template_content.strip():
        schema_errors.append("Template content ('docker_compose') cannot be empty.")
        render_results: Dict[str, Dict[str, Any]] = {}
        sovereignty_blockers, sov_warnings = check_sovereignty_and_exclusions(
            component_id, "", failed_doc_path=failed_doc_path
        )
        warnings.extend(sov_warnings)
    else:
        ssti_errors = check_ssti_patterns(template_content)
        policy_violations.extend(ssti_errors)
        if require_headers:
            policy_violations.extend(validate_template_headers(template_content))

        compose_errors, compose_warnings, _ = validate_compose_structure(
            template_content
        )
        policy_violations.extend(compose_errors)
        warnings.extend(compose_warnings)

        sovereignty_blockers, sov_warnings = check_sovereignty_and_exclusions(
            component_id, template_content, failed_doc_path=failed_doc_path
        )
        warnings.extend(sov_warnings)

        if not ssti_errors:
            render_results = render_and_validate_engines(
                component_id,
                metadata,
                template_content,
                variables,
                engines=engines,
                target_mode=target_mode,
            )
        else:
            render_results = {}

    render_failed = any(
        res.get("supported") and not res.get("ok") for res in render_results.values()
    )
    is_valid = (
        not schema_errors
        and not policy_violations
        and not sovereignty_blockers
        and not render_failed
    )

    return {
        "valid": is_valid,
        "component_id": component_id,
        "schema_errors": schema_errors,
        "policy_violations": policy_violations,
        "sovereignty_blockers": sovereignty_blockers,
        "warnings": warnings,
        "render_results": render_results,
    }
