"""Unit tests verifying the Arcane Docker management component."""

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


def test_arcane_metadata_contract() -> None:
    """Arcane metadata adheres to NjordDeploy Data Contracts."""
    cm = _make_component_manager()
    details = cm.get_component_details("arcane")
    assert details is not None
    assert details["name"] == "Arcane"
    assert details["group"] == "System Tools"
    assert details["docker_service_name"] == "arcane"
    assert details["image_name"] == "getarcaneapp/manager"
    assert details["component_version"] == "latest"
    assert details["has_ui"] is True
    assert details["ui_port_variable"] == "ARCANE_WEB_PORT"
    assert details["has_configuration"] is True
    assert details["requires_root"] is True
    assert details["podman_mode"] == "rootful"
    assert details["project_url"] == "https://getarcane.app/"
    assert details["upstream"]["github_repo"] == "getarcaneapp/arcane"

    first_run = details.get("first_run_info", {})
    assert first_run.get("auth_type") == "preconfigured"
    assert first_run.get("default_username") == "arcane"
    assert first_run.get("doc_url") == "https://getarcane.app"

    supported_matrix = cm.get_supported_matrix("arcane")
    assert "docker" in supported_matrix["engines"]
    assert "podman" in supported_matrix["engines"]
    assert "lxc" in supported_matrix["modes"]
    assert "vm" in supported_matrix["modes"]


def test_arcane_header_and_validation() -> None:
    """Arcane template passes ComponentManager and SyncManager gates."""
    cm = _make_component_manager()
    template_content = cm.get_component_template_content("arcane")
    variables = cm.reader.get_component_variables("arcane")

    cm.validate_component_configuration("arcane", template_content, variables)
    sync_mgr = SyncManager(METADATA_FILE, TEMPLATES_DIR)
    assert sync_mgr.validate_metadata_header(
        "arcane"
    ), "Invalid Arcane template metadata header."

    var_map = {v.get("id"): v for v in variables}
    assert var_map["ARCANE_WEB_PORT"]["type"] == "port"
    assert var_map["ARCANE_WEB_PORT"]["default"] == "3552"
    assert var_map["ARCANE_ENCRYPTION_KEY"]["type"] == "password"
    assert len(var_map["ARCANE_ENCRYPTION_KEY"]["default"]) >= 32
    assert var_map["ARCANE_ADMIN_PASSWORD"]["type"] == "password"


def test_arcane_render_docker_mode() -> None:
    """Docker mode renders socket mount, encryption key, and healthcheck."""
    cm = _make_component_manager()
    details = cm.get_component_details("arcane")
    assert details is not None

    custom_vars: Dict[str, Any] = {
        "CONTAINER_ENGINE": "docker",
        "ARCANE_WEB_PORT": "3552",
        "ARCANE_ENCRYPTION_KEY": "TestEncryptionKeyWithThirtySixChars!",
        "ARCANE_ADMIN_PASSWORD": "StrongArcanePassword2026",
        "TZ": "Europe/Amsterdam",
    }

    with tempfile.TemporaryDirectory() as tmp_dir:
        out_path = Path(tmp_dir)
        cm.generate_deployment_artifacts([details], custom_vars, out_path)
        compose_text = (out_path / "docker-compose.yml").read_text(encoding="utf-8")
        compose = yaml.safe_load(compose_text)

    services = compose.get("services", {})
    assert set(services.keys()) == {"arcane"}

    svc = services["arcane"]
    assert svc["container_name"] == "njorddeploy-arcane"
    assert svc["image"] == "getarcaneapp/manager:latest"
    assert "3552:3552" in svc["ports"]
    assert "/var/run/docker.sock:/var/run/docker.sock" in svc["volumes"]
    assert "../njorddeploy_data/arcane/data:/app/data" in svc["volumes"]
    assert "../njorddeploy_data/arcane/projects:/opt/arcane/projects" in svc["volumes"]
    assert "ARCANE_ENVIRONMENT=production" in svc["environment"]
    assert "ARCANE_PORT=3552" in svc["environment"]
    assert (
        "ARCANE_ENCRYPTION_KEY=TestEncryptionKeyWithThirtySixChars!"
        in svc["environment"]
    )
    assert "ARCANE_DEFAULT_ADMIN_USERNAME=arcane" in svc["environment"]
    assert (
        "ARCANE_DEFAULT_ADMIN_PASSWORD=StrongArcanePassword2026" in svc["environment"]
    )
    assert "ARCANE_PROJECTS_DIRECTORY=/opt/arcane/projects" in svc["environment"]
    assert "TZ=Europe/Amsterdam" in svc["environment"]
    assert "PUID=0" not in svc["environment"]
    assert "security_opt" not in svc
    assert "njorddeploy.component.id=arcane" in svc.get("labels", [])
    assert svc["networks"] == ["njorddeploy_net"]
    assert svc["healthcheck"]["test"] == [
        "CMD",
        "./arcane",
        "health",
        "--timeout",
        "2s",
    ]
    assert compose["networks"]["njorddeploy_net"]["external"] is True


def test_arcane_render_podman_mode() -> None:
    """Podman mode mounts podman.sock, dbus socket, PUID/PGID=0, and security_opt."""
    cm = _make_component_manager()
    details = cm.get_component_details("arcane")
    assert details is not None

    custom_vars: Dict[str, Any] = {
        "CONTAINER_ENGINE": "podman",
        "ARCANE_WEB_PORT": "3652",
        "ARCANE_ENCRYPTION_KEY": "TestEncryptionKeyWithThirtySixChars!",
        "ARCANE_ADMIN_PASSWORD": "StrongArcanePassword2026",
    }

    with tempfile.TemporaryDirectory() as tmp_dir:
        out_path = Path(tmp_dir)
        cm.generate_deployment_artifacts([details], custom_vars, out_path)
        compose_text = (out_path / "docker-compose.yml").read_text(encoding="utf-8")
        compose = yaml.safe_load(compose_text)

    svc = compose["services"]["arcane"]
    assert "3652:3552" in svc["ports"]
    assert "/run/podman/podman.sock:/var/run/docker.sock" in svc["volumes"]
    assert "/run/dbus/system_bus_socket:/run/dbus/system_bus_socket" in svc["volumes"]
    assert "PUID=0" in svc["environment"]
    assert "PGID=0" in svc["environment"]
    assert svc["security_opt"] == ["label=disable"]
