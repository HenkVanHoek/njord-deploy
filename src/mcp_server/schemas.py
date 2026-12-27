# src/mcp_server/schemas.py
"""Typed MCP tool definitions (JSON Schema) for the 7 NjordDeploy local tools."""

from __future__ import annotations

from typing import Any, Dict, List

TOOL_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "name": "njord_list_components",
        "description": (
            "Search and list available NjordDeploy components from the local Single "
            "Source of Truth catalog, including supported Docker/Podman matrix and "
            "privilege requirements."
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Optional case-insensitive substring filter.",
                },
                "group": {
                    "type": "string",
                    "description": "Optional group ID filter.",
                },
                "engine": {
                    "type": "string",
                    "enum": ["docker", "podman"],
                    "description": "Filter by supported container engine.",
                },
                "target_mode": {
                    "type": "string",
                    "enum": ["lxc", "vm"],
                    "description": "Filter by supported Proxmox/target mode.",
                },
                "include_untestable": {
                    "type": "boolean",
                    "default": False,
                    "description": "Include hardware-dependent/untestable components.",
                },
            },
        },
    },
    {
        "name": "njord_get_component",
        "description": (
            "Retrieve full metadata, required variables, template header fields, "
            "and onboarding info for a single NjordDeploy component."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["component_id"],
            "additionalProperties": False,
            "properties": {
                "component_id": {
                    "type": "string",
                    "pattern": "^[a-z0-9-]+$",
                    "description": "Machine-readable component ID (e.g. 'grafana').",
                }
            },
        },
    },
    {
        "name": "njord_inspect_target",
        "description": (
            "Read-only SSH inspection of a target node's managed NjordDeploy stack, "
            "running containers, and persistent volumes. Uses SSH keys only "
            "(plaintext passwords are rejected)."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["target_host"],
            "additionalProperties": False,
            "properties": {
                "target_host": {
                    "type": "string",
                    "description": "Target IP address or hostname.",
                },
                "ssh_user": {
                    "type": "string",
                    "default": "root",
                    "description": "SSH username (default: root).",
                },
                "ssh_port": {
                    "type": "integer",
                    "default": 22,
                    "description": "SSH TCP port (default: 22).",
                },
                "stack_dir": {
                    "type": "string",
                    "default": "/opt/njorddeploy",
                    "description": "Managed stack directory on target.",
                },
            },
        },
    },
    {
        "name": "njord_plan_deployment",
        "description": (
            "Dry-run and pre-flight deployment planner. Validates component IDs, "
            "Docker/Podman matrix compatibility, conflicts, port collisions, and "
            "renders templates without modifying the target node. Returns a signed "
            "plan_id + plan_sha256 required for njord_execute_deployment."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["components", "target_host"],
            "additionalProperties": False,
            "properties": {
                "components": {
                    "type": "array",
                    "minItems": 1,
                    "items": {"type": "string"},
                    "description": "List of component IDs to deploy.",
                },
                "target_host": {
                    "type": "string",
                    "description": "Target node IP or hostname.",
                },
                "ssh_user": {
                    "type": "string",
                    "default": "root",
                    "description": "SSH username (key-based auth only).",
                },
                "ssh_port": {
                    "type": "integer",
                    "default": 22,
                    "description": "SSH port (default: 22).",
                },
                "engine": {
                    "type": "string",
                    "enum": ["docker", "podman"],
                    "default": "docker",
                    "description": "Container engine (docker or podman).",
                },
                "target_mode": {
                    "type": "string",
                    "enum": ["lxc", "vm"],
                    "default": "vm",
                    "description": "Target environment mode (lxc or vm).",
                },
                "non_secret_vars": {
                    "type": "object",
                    "additionalProperties": {"type": "string"},
                    "description": (
                        "Non-sensitive template variables (ports, domains, timezone). "
                        "Passwords/tokens are rejected here; use env_file instead."
                    ),
                },
                "env_file": {
                    "type": "string",
                    "description": (
                        "Optional path to a local .env file on disk supplying secret "
                        "variables without exposing them in LLM context."
                    ),
                },
                "check_remote": {
                    "type": "boolean",
                    "default": False,
                    "description": (
                        "If true, perform read-only SSH connectivity and stack "
                        "inspection against target_host."
                    ),
                },
            },
        },
    },
    {
        "name": "njord_execute_deployment",
        "description": (
            "Execute a previously planned deployment on the target node. Fail-closed: "
            "disabled unless the server is launched with --allow-deploy, and requires "
            "a valid plan_id, plan_sha256, and matching confirm_target_host."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["plan_id", "plan_sha256", "confirm_target_host"],
            "additionalProperties": False,
            "properties": {
                "plan_id": {
                    "type": "string",
                    "description": "Plan ID returned by njord_plan_deployment.",
                },
                "plan_sha256": {
                    "type": "string",
                    "description": "SHA-256 digest returned by njord_plan_deployment.",
                },
                "confirm_target_host": {
                    "type": "string",
                    "description": (
                        "Explicit human-confirmed target IP/hostname matching the plan."
                    ),
                },
            },
        },
    },
    {
        "name": "njord_validate_component",
        "description": (
            "Validate an existing catalog component or an inline component draft "
            "against component.schema.json, template headers, SSTI/naming rules, "
            "Sovereignty Gate policies, and Docker + Rootless Podman Jinja2/YAML "
            "dry-run rendering."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["component_id"],
            "additionalProperties": False,
            "properties": {
                "component_id": {
                    "type": "string",
                    "description": "Component ID to validate.",
                },
                "metadata": {
                    "type": "object",
                    "description": (
                        "Optional inline metadata dict. Omit to validate an existing "
                        "component from the local catalog."
                    ),
                },
                "docker_compose": {
                    "type": "string",
                    "description": "Inline docker-compose.template.yml content.",
                },
                "variables": {
                    "type": "array",
                    "items": {"type": "object"},
                    "description": "Inline variables.json variable list.",
                },
                "config_templates": {
                    "type": "object",
                    "additionalProperties": {"type": "string"},
                    "description": "Optional inline auxiliary config template files.",
                },
                "engines": {
                    "type": "array",
                    "items": {"type": "string", "enum": ["docker", "podman"]},
                    "default": ["docker", "podman"],
                    "description": "Container engines to render-test.",
                },
                "target_mode": {
                    "type": "string",
                    "enum": ["lxc", "vm"],
                    "default": "vm",
                    "description": "Target mode context for rendering.",
                },
            },
        },
    },
    {
        "name": "njord_create_component_draft",
        "description": (
            "Persist a validated component draft into the local NjordDeploy catalog "
            "(config/components_metadata.json and component_templates/<id>/). "
            "Fail-closed: disabled unless launched with --allow-component-write, "
            "refuses overwrite by default, and runs full validation before writing."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["component_id", "metadata", "docker_compose", "variables"],
            "additionalProperties": False,
            "properties": {
                "component_id": {
                    "type": "string",
                    "pattern": "^[a-z0-9-]+$",
                    "description": "Unique machine-readable component ID.",
                },
                "metadata": {
                    "type": "object",
                    "description": "Component metadata matching component.schema.json.",
                },
                "docker_compose": {
                    "type": "string",
                    "description": (
                        "Valid Jinja2 docker-compose.template.yml with 4 header lines."
                    ),
                },
                "variables": {
                    "type": "array",
                    "items": {"type": "object"},
                    "description": "Component variables list for variables.json.",
                },
                "config_templates": {
                    "type": "object",
                    "additionalProperties": {"type": "string"},
                    "description": (
                        "Optional auxiliary config files under template-config/."
                    ),
                },
                "overwrite": {
                    "type": "boolean",
                    "default": False,
                    "description": (
                        "Allow updating an existing component (default: false)."
                    ),
                },
            },
        },
    },
]
