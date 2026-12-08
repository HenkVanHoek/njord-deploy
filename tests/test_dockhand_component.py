"""Unit tests verifying the Dockhand Docker management component."""

import tempfile
from pathlib import Path
from typing import Any, Dict

import yaml

from src.managers.component_manager import ComponentManager
from src.managers.sync_manager import SyncManager

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = PROJECT_ROOT / "component_templates"
METADATA_FILE = PROJECT_ROOT / "config" / "components_metadata.json"


def _make_component_manager() -> ComponentManager:
    return ComponentManager(
        templates_path=str(TEMPLATES_DIR),
        metadata_file_path=str(METADATA_FILE),
    )


def test_dockhand_metadata_contract() -> None:
    """Dockhand metadata adheres to NjordDeploy Data Contracts."""
    cm = _make_component_manager()
    details = cm.get_component_details("dockhand")
    assert details is not None
    assert details["name"] == "Dockhand"
    assert details["group"] == "System Tools"
    assert details["docker_service_name"] == "dockhand"
    assert details["image_name"] == "fnsys/dockhand"
    assert details["component_version"] == "latest"
    assert details["has_ui"] is True
    assert details["ui_port_variable"] == "DOCKHAND_WEB_PORT"
    assert details["has_configuration"] is True
    assert details["requires_root"] is True
    assert details["podman_mode"] == "rootful"
    assert details["project_url"] == "https://dockhand.pro/"
    assert details["upstream"]["github_repo"] == "Finsys/dockhand"

    first_run = details.get("first_run_info", {})
    assert first_run.get("auth_type") == "none"
    assert first_run.get("doc_url") == "https://dockhand.pro/manual"

    supported_matrix = cm.get_supported_matrix("dockhand")
    assert "docker" in supported_matrix["engines"]
    assert "podman" in supported_matrix["engines"]
    assert "lxc" in supported_matrix["modes"]
    assert "vm" in supported_matrix["modes"]


def test_dockhand_header_and_validation() -> None:
    """Dockhand template passes ComponentManager and SyncManager gates."""
    cm = _make_component_manager()
    template_content = cm.get_component_template_content("dockhand")
    variables = cm.reader.get_component_variables("dockhand")

    cm.validate_component_configuration("dockhand", template_content, variables)
    sync_mgr = SyncManager(METADATA_FILE, TEMPLATES_DIR)
    assert sync_mgr.validate_metadata_header(
        "dockhand"
    ), "Invalid Dockhand template metadata header."

    port_var = next(
        (v for v in variables if v.get("id") == "DOCKHAND_WEB_PORT"),
        None,
    )
    assert port_var is not None
    assert port_var["type"] == "port"
    assert port_var["default"] == "8124"


def test_dockhand_render_compose_artifacts() -> None:
    """Rendered docker-compose.yml sets socket, data mount, port, and healthcheck."""
    cm = _make_component_manager()
    details = cm.get_component_details("dockhand")
    assert details is not None

    custom_vars: Dict[str, Any] = {
        "DOCKHAND_WEB_PORT": "8124",
        "TZ": "Europe/Amsterdam",
    }

    with tempfile.TemporaryDirectory() as tmp_dir:
        out_path = Path(tmp_dir)
        cm.generate_deployment_artifacts([details], custom_vars, out_path)
        compose_text = (out_path / "docker-compose.yml").read_text(encoding="utf-8")
        compose = yaml.safe_load(compose_text)

    services = compose.get("services", {})
    assert set(services.keys()) == {"dockhand"}

    svc = services["dockhand"]
    assert svc["container_name"] == "njorddeploy-dockhand"
    assert svc["image"] == "fnsys/dockhand:latest"
    assert "8124:3000" in svc["ports"]
    assert "/var/run/docker.sock:/var/run/docker.sock" in svc["volumes"]
    assert "../njorddeploy_data/dockhand/data:/app/data" in svc["volumes"]
    assert "DATA_DIR=/app/data" in svc["environment"]
    assert "PORT=3000" in svc["environment"]
    assert "TZ=Europe/Amsterdam" in svc["environment"]
    assert "njorddeploy.component.id=dockhand" in svc.get("labels", [])
    assert svc["networks"] == ["njorddeploy_net"]
    assert svc["healthcheck"]["test"] == [
        "CMD",
        "curl",
        "-fs",
        "--max-time",
        "5",
        "http://localhost:3000/",
    ]
    assert compose["networks"]["njorddeploy_net"]["external"] is True
