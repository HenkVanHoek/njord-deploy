# tests/mcp_server/conftest.py
"""Shared hermetic fixtures for MCP server tool tests."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from managers.component_manager import ComponentManager
from mcp_server.policy import McpSecurityPolicy, PlanStore
from mcp_server.tools import NjordMcpToolset

GRAFANA_TEMPLATE = (
    '# status: "tested"\n'
    '# last_tested_version: "11.0.0"\n'
    '# platform_notes: "Docker and Podman"\n'
    '# breaking_changes: "None"\n'
    "services:\n"
    "  grafana:\n"
    "    image: {{ image_name }}:{{ component_version }}\n"
    "    container_name: njorddeploy-grafana\n"
    "    ports:\n"
    '      - "{{ GRAFANA_PORT }}:3000"\n'
    "    networks:\n"
    "      - njorddeploy_net\n"
    "networks:\n"
    "  njorddeploy_net:\n"
    "    external: true\n"
)

CONFLICT_TEMPLATE = (
    '# status: "tested"\n'
    '# last_tested_version: "1.0.0"\n'
    '# platform_notes: "Docker"\n'
    '# breaking_changes: "None"\n'
    "services:\n"
    "  alt:\n"
    "    image: alpine:latest\n"
    "    container_name: njorddeploy-alt\n"
    "    ports:\n"
    '      - "3000:3000"\n'
    "    networks:\n"
    "      - njorddeploy_net\n"
    "networks:\n"
    "  njorddeploy_net:\n"
    "    external: true\n"
)


def _sample_metadata() -> dict:
    return {
        "_njorddeploy": {"default_group": "monitoring"},
        "components": {
            "grafana": {
                "name": "Grafana",
                "group": "monitoring",
                "description": "Operational dashboards",
                "image_name": "grafana/grafana",
                "component_version": "latest",
                "has_configuration": True,
                "has_ui": True,
                "ui_port_variable": "GRAFANA_PORT",
                "protocol": "http",
                "requires_root": False,
                "podman_mode": "rootless",
                "supported_matrix": {
                    "modes": ["lxc", "vm"],
                    "engines": ["docker", "podman"],
                },
                "conflicts_with": ["grafana-conflict"],
                "tags": ["dashboards"],
            },
            "grafana-conflict": {
                "name": "Grafana Conflict",
                "group": "monitoring",
                "description": "Conflicts with grafana",
                "has_configuration": False,
                "supported_matrix": {"modes": ["vm"], "engines": ["docker"]},
            },
            "port-clash": {
                "name": "Port Clash",
                "group": "monitoring",
                "description": "Uses port 3000",
                "has_configuration": False,
                "supported_matrix": {
                    "modes": ["lxc", "vm"],
                    "engines": ["docker", "podman"],
                },
            },
            "broken-tpl": {
                "name": "Broken Template",
                "group": "monitoring",
                "description": "Bad Jinja",
                "has_configuration": False,
            },
            "hw-only": {
                "name": "Hardware Only",
                "group": "iot",
                "description": "Needs USB",
                "has_configuration": False,
            },
        },
    }


def _seed_template_files(templates_dir: Path) -> None:
    (templates_dir / "grafana" / "template-config").mkdir(parents=True)
    (templates_dir / "grafana" / "docker-compose.template.yml").write_text(
        GRAFANA_TEMPLATE, encoding="utf-8"
    )
    (templates_dir / "grafana" / "template-config" / "variables.json").write_text(
        json.dumps(
            {
                "variables": [
                    {
                        "id": "GRAFANA_PORT",
                        "type": "port",
                        "default": "3000",
                        "description": "Web port",
                    },
                    {
                        "id": "GF_ADMIN_PASS",
                        "type": "password",
                        "default": "changeme",
                        "required": "always",
                        "description": "Admin secret",
                    },
                    {
                        "id": "REQ_DOMAIN",
                        "type": "text",
                        "required": "always",
                        "description": "Required domain",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    for cid, tpl in (
        ("grafana-conflict", CONFLICT_TEMPLATE),
        ("port-clash", CONFLICT_TEMPLATE),
        ("broken-tpl", "{% if unclosed"),
        ("hw-only", CONFLICT_TEMPLATE.replace('"3000:3000"', '"3000"')),
    ):
        (templates_dir / cid).mkdir(parents=True)
        (templates_dir / cid / "docker-compose.template.yml").write_text(
            tpl, encoding="utf-8"
        )


def make_toolset(
    env: dict, *, allow_deploy: bool = False, allow_component_write: bool = False
) -> NjordMcpToolset:
    """Create a NjordMcpToolset wired to mocked managers and policy flags."""
    return NjordMcpToolset(
        component_manager=env["cm"],
        setup_manager=env["setup_mgr"],
        deployment_manager=env["dep_mgr"],
        policy=McpSecurityPolicy(
            allow_deploy=allow_deploy,
            allow_component_write=allow_component_write,
        ),
        plan_store=PlanStore(ttl_seconds=300),
        ssh_factory=lambda **_: env["ssh_mock"],
        backup_factory=lambda **_: env["backup_mock"],
        failed_doc_path=env["failed_doc"],
    )


@pytest.fixture
def mcp_env(tmp_path: Path) -> dict:
    """Create an isolated temporary catalog and mocked managers for MCP tests."""
    templates_dir = tmp_path / "templates"
    templates_dir.mkdir()
    meta_path = tmp_path / "components_metadata.json"
    meta_path.write_text(json.dumps(_sample_metadata(), indent=2), encoding="utf-8")
    _seed_template_files(templates_dir)

    failed_doc = tmp_path / "FAILED_COMPONENTS.md"
    failed_doc.write_text(
        "## Hardware-Dependent & Specialized Services\n\n"
        "### `hw-only`\n*   **Constraint**: USB required.\n",
        encoding="utf-8",
    )

    cm = ComponentManager(
        templates_path=str(templates_dir),
        metadata_file_path=str(meta_path),
        private_templates_path="",
        private_metadata_path="",
    )
    setup_mgr = MagicMock()
    setup_mgr.output_dir = tmp_path / "output"
    setup_mgr.prepare_deployment_package.return_value = (True, [])
    dep_mgr = MagicMock()
    ssh_mock = MagicMock()
    ssh_mock.connect.return_value = (True, "Connected")
    backup_mock = MagicMock()
    backup_mock.inspect_target.return_value = {
        "status": "success",
        "components": [{"id": "grafana"}],
    }

    return {
        "tmp_path": tmp_path,
        "cm": cm,
        "setup_mgr": setup_mgr,
        "dep_mgr": dep_mgr,
        "ssh_mock": ssh_mock,
        "backup_mock": backup_mock,
        "failed_doc": failed_doc,
    }
