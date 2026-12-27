# src/utils/component_schema_checks.py
"""Schema and contract checks for NjordDeploy component metadata and variables."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_SCHEMA_PATH = _PROJECT_ROOT / "config" / "schemas" / "component.schema.json"

COMPONENT_ID_PATTERN = re.compile(r"^[a-z0-9-]+$")
VARIABLE_ID_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
CONFIG_FILENAME_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")

VALID_VARIABLE_TYPES: frozenset[str] = frozenset(
    {
        "boolean",
        "choice",
        "password",
        "path",
        "port",
        "port_exclude_traefik",
        "select",
        "string",
        "text",
    }
)
VALID_PROTOCOLS: frozenset[str] = frozenset({"http", "https", "tcp", "udp", ""})
VALID_PODMAN_MODES: frozenset[str] = frozenset({"rootless", "rootful"})
VALID_ENGINES: frozenset[str] = frozenset({"docker", "podman"})
VALID_TARGET_MODES: frozenset[str] = frozenset({"lxc", "vm"})
VALID_AUTH_TYPES: frozenset[str] = frozenset(
    {"log_token", "preconfigured", "credentials", "wizard", "none"}
)


def load_component_schema(schema_path: Optional[Path] = None) -> Dict[str, Any]:
    """Load the machine-readable component JSON Schema from disk."""
    path = schema_path or DEFAULT_SCHEMA_PATH
    return json.loads(path.read_text(encoding="utf-8"))


def _validate_matrix_and_first_run(metadata: Dict[str, Any]) -> List[str]:
    """Validate optional supported_matrix and first_run_info metadata objects."""
    errors: List[str] = []
    matrix = metadata.get("supported_matrix")
    if matrix is not None:
        if not isinstance(matrix, dict):
            errors.append("Metadata field 'supported_matrix' must be an object.")
        else:
            engines = matrix.get("engines")
            if engines is not None and (
                not isinstance(engines, list)
                or any(e not in VALID_ENGINES for e in engines)
            ):
                errors.append(
                    "supported_matrix.engines must only contain 'docker' or 'podman'."
                )
            modes = matrix.get("modes")
            if modes is not None and (
                not isinstance(modes, list)
                or any(m not in VALID_TARGET_MODES for m in modes)
            ):
                errors.append("supported_matrix.modes must only contain 'lxc' or 'vm'.")

    first_run = metadata.get("first_run_info")
    if isinstance(first_run, dict):
        auth_type = first_run.get("auth_type")
        if auth_type not in VALID_AUTH_TYPES:
            errors.append(
                f"Invalid first_run_info.auth_type '{auth_type}': expected one of "
                f"{sorted(VALID_AUTH_TYPES)}."
            )
    return errors


def _validate_conflicts(
    component_id: str,
    metadata: Dict[str, Any],
    known_component_ids: Optional[Set[str]],
) -> List[str]:
    """Validate conflicts_with references for self-conflicts and unknown IDs."""
    errors: List[str] = []
    conflicts = metadata.get("conflicts_with")
    if not isinstance(conflicts, list):
        return errors
    if component_id in conflicts:
        errors.append(
            f"Self-Conflict Error: Component '{component_id}' cannot conflict "
            "with itself."
        )
    if known_component_ids is not None:
        missing_ids = [c for c in conflicts if c not in known_component_ids]
        if missing_ids:
            errors.append(
                "Non-Existent ID Error: 'conflicts_with' references unknown "
                f"component(s): {', '.join(missing_ids)}."
            )
    return errors


def validate_metadata_schema(
    component_id: str,
    metadata: Dict[str, Any],
    *,
    known_component_ids: Optional[Set[str]] = None,
) -> List[str]:
    """Validate component ID and metadata object against the NjordDeploy contract."""
    errors: List[str] = []

    if not isinstance(component_id, str) or not COMPONENT_ID_PATTERN.match(
        component_id
    ):
        errors.append(
            f"Invalid component_id '{component_id}': must match ^[a-z0-9-]+$."
        )

    if not isinstance(metadata, dict):
        return errors + ["Metadata must be a JSON object."]

    for req_field in ("name", "group", "description", "has_configuration"):
        if req_field not in metadata:
            errors.append(f"Missing required metadata field '{req_field}'.")

    if "name" in metadata and (
        not isinstance(metadata["name"], str) or not metadata["name"].strip()
    ):
        errors.append("Metadata field 'name' must be a non-empty string.")

    if "group" in metadata and (
        not isinstance(metadata["group"], str) or not metadata["group"].strip()
    ):
        errors.append("Metadata field 'group' must be a non-empty string.")

    if "has_configuration" in metadata and not isinstance(
        metadata["has_configuration"], bool
    ):
        errors.append("Metadata field 'has_configuration' must be a boolean.")

    if metadata.get("has_ui") is True:
        ui_port_var = metadata.get("ui_port_variable")
        ui_port = metadata.get("ui_port")
        if (ui_port_var is None or not str(ui_port_var).strip()) and ui_port is None:
            errors.append(
                "Metadata requires 'ui_port_variable' (or 'ui_port') when 'has_ui' "
                "is true."
            )

    protocol = metadata.get("protocol")
    if protocol is not None and protocol not in VALID_PROTOCOLS:
        errors.append(
            f"Invalid protocol '{protocol}': expected one of 'http', 'https', "
            "'tcp', or 'udp'."
        )

    podman_mode = metadata.get("podman_mode")
    if podman_mode is not None and podman_mode not in VALID_PODMAN_MODES:
        errors.append(
            f"Invalid podman_mode '{podman_mode}': expected 'rootless' or 'rootful'."
        )

    errors.extend(_validate_matrix_and_first_run(metadata))
    errors.extend(_validate_conflicts(component_id, metadata, known_component_ids))
    return errors


def validate_variables_schema(variables: List[Dict[str, Any]]) -> List[str]:
    """Validate component variables list against template-config/variables.json."""
    errors: List[str] = []
    if not isinstance(variables, list):
        return ["Variables payload must be a list of variable definitions."]

    seen_ids: Set[str] = set()
    for idx, var in enumerate(variables):
        if not isinstance(var, dict):
            errors.append(f"Variable at index {idx} must be an object.")
            continue

        var_id = var.get("id") or var.get("name")
        if not isinstance(var_id, str) or not VARIABLE_ID_PATTERN.match(var_id):
            errors.append(
                f"Variable at index {idx} has invalid or missing 'id': '{var_id}'."
            )
        else:
            if var_id in seen_ids:
                errors.append(f"Duplicate variable id '{var_id}'.")
            seen_ids.add(var_id)

        var_type = var.get("type")
        if var_type not in VALID_VARIABLE_TYPES:
            errors.append(
                f"Variable '{var_id or idx}' has unsupported type '{var_type}'."
            )

        if var_type in ("choice", "select"):
            options = var.get("options")
            if not isinstance(options, list) or not options:
                errors.append(
                    f"Variable '{var_id or idx}' of type '{var_type}' must define "
                    "non-empty 'options'."
                )

    return errors


def validate_config_template_names(config_templates: Dict[str, str]) -> List[str]:
    """Ensure auxiliary config_templates filenames are free of path traversal."""
    errors: List[str] = []
    for filename, content in config_templates.items():
        if not isinstance(filename, str) or not isinstance(content, str):
            errors.append(
                "config_templates must map string filenames to string content."
            )
            continue
        if (
            "/" in filename
            or "\\" in filename
            or ".." in filename
            or not CONFIG_FILENAME_PATTERN.match(filename)
        ):
            errors.append(
                f"Path traversal or illegal config template filename: '{filename}'."
            )
    return errors
