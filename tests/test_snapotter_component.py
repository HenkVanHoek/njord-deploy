"""Unit tests verifying the SnapOtter dual-mode component stack."""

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


def test_snapotter_metadata_contract() -> None:
    """SnapOtter metadata adheres to NjordDeploy Data Contracts."""
    cm = _make_component_manager()
    details = cm.get_component_details("snapotter")
    assert details is not None
    assert details["name"] == "SnapOtter"
    assert details["docker_service_name"] == "snapotter"
    assert details["image_name"] == "snapotter/snapotter"
    assert details["component_version"] == "2.4.0"
    assert details["has_ui"] is True
    assert details["ui_port_variable"] == "SNAPOTTER_WEB_PORT"
    assert details["has_configuration"] is True
    assert details["has_traefik_support"] is True
    assert details["traefik_internal_port"] == 1349
    assert details["project_url"] == "https://snapotter.com"

    supported_matrix = cm.get_supported_matrix("snapotter")
    assert "docker" in supported_matrix["engines"]
    assert "podman" in supported_matrix["engines"]
    assert "lxc" in supported_matrix["modes"]
    assert "vm" in supported_matrix["modes"]


def test_snapotter_header_and_validation() -> None:
    """SnapOtter template passes ComponentManager and SyncManager gates."""
    cm = _make_component_manager()
    template_content = cm.get_component_template_content("snapotter")
    variables = cm.reader.get_component_variables("snapotter")

    cm.validate_component_configuration("snapotter", template_content, variables)
    sync_mgr = SyncManager(METADATA_FILE, TEMPLATES_DIR)
    assert sync_mgr.validate_metadata_header(
        "snapotter"
    ), "Invalid SnapOtter template metadata header."

    mode_var = next(
        (v for v in variables if v.get("id") == "SNAPOTTER_DEPLOYMENT_MODE"),
        None,
    )
    assert mode_var is not None
    assert mode_var["type"] == "select"
    assert mode_var["default"] == "embedded"
    assert mode_var["options"] == ["embedded", "production"]
    assert "embedded" in mode_var["description"]
    assert "production" in mode_var["description"]


def test_snapotter_render_embedded_mode() -> None:
    """Embedded mode renders a single self-contained container without external DB."""
    cm = _make_component_manager()
    details = cm.get_component_details("snapotter")
    assert details is not None

    custom_vars: Dict[str, Any] = {
        "SNAPOTTER_DEPLOYMENT_MODE": "embedded",
        "SNAPOTTER_WEB_PORT": "1349",
        "SNAPOTTER_ADMIN_USERNAME": "otteradmin",
        "SNAPOTTER_ADMIN_PASSWORD": "StrongAdminPassword2026",
        "SNAPOTTER_CONCURRENT_JOBS": "1",
        "SNAPOTTER_MAX_WORKER_THREADS": "2",
        "SNAPOTTER_AI_IDLE_TIMEOUT": "300",
    }

    with tempfile.TemporaryDirectory() as tmp_dir:
        out_path = Path(tmp_dir)
        cm.generate_deployment_artifacts([details], custom_vars, out_path)
        compose_text = (out_path / "docker-compose.yml").read_text(encoding="utf-8")
        compose = yaml.safe_load(compose_text)

    services = compose.get("services", {})
    assert set(services.keys()) == {"snapotter"}

    app_svc = services["snapotter"]
    assert app_svc["container_name"] == "njorddeploy-snapotter"
    assert app_svc["image"] == "snapotter/snapotter:2.4.0"
    assert "1349:1349" in app_svc["ports"]
    assert "njorddeploy.component.id=snapotter" in app_svc.get("labels", [])
    assert app_svc["networks"] == ["njorddeploy_net"]
    assert "depends_on" not in app_svc

    env = app_svc["environment"]
    assert env["AUTH_ENABLED"] == "true"
    assert env["DEFAULT_USERNAME"] == "otteradmin"
    assert env["DEFAULT_PASSWORD"] == "StrongAdminPassword2026"
    assert env["CONCURRENT_JOBS"] == "1"
    assert env["AI_SIDECAR_IDLE_TIMEOUT"] == "300"
    assert "DATABASE_URL" not in env
    assert "DATABASE_MIGRATION_URL" not in env
    assert "REDIS_URL" not in env
    assert "snapotter_internal" not in compose.get("networks", {})


def test_snapotter_render_production_mode() -> None:
    """Production mode renders isolated PostgreSQL 17 and Redis 8 sidecar stack."""
    cm = _make_component_manager()
    details = cm.get_component_details("snapotter")
    assert details is not None

    custom_vars: Dict[str, Any] = {
        "SNAPOTTER_DEPLOYMENT_MODE": "production",
        "SNAPOTTER_WEB_PORT": "1449",
        "SNAPOTTER_ADMIN_USERNAME": "admin",
        "SNAPOTTER_ADMIN_PASSWORD": "StrongAdminPassword2026",
        "SNAPOTTER_DB_PASSWORD": "OwnerDbPassword2026",
        "SNAPOTTER_DB_APP_PASSWORD": "AppDbPassword2026",
        "SNAPOTTER_REDIS_PASSWORD": "RedisPassword2026",
    }

    with tempfile.TemporaryDirectory() as tmp_dir:
        out_path = Path(tmp_dir)
        cm.generate_deployment_artifacts([details], custom_vars, out_path)
        compose_text = (out_path / "docker-compose.yml").read_text(encoding="utf-8")
        compose = yaml.safe_load(compose_text)

    services = compose.get("services", {})
    assert set(services.keys()) == {
        "snapotter",
        "snapotter-postgres",
        "snapotter-redis",
    }

    for svc_name, svc_def in services.items():
        container_name = svc_def.get("container_name", "")
        assert container_name.startswith(
            "njorddeploy-"
        ), f"Service '{svc_name}' container_name '{container_name}' lacks prefix."
        assert "njorddeploy.component.id=snapotter" in svc_def.get("labels", [])

    app_svc = services["snapotter"]
    assert set(app_svc["networks"]) == {"njorddeploy_net", "snapotter_internal"}
    assert "1449:1349" in app_svc["ports"]
    assert app_svc["depends_on"] == {
        "snapotter-postgres": {"condition": "service_healthy"},
        "snapotter-redis": {"condition": "service_healthy"},
    }

    env = app_svc["environment"]
    assert env["DATABASE_URL"] == (
        "postgres://snapotter_app:AppDbPassword2026@snapotter-postgres:5432/snapotter"
    )
    assert env["DATABASE_MIGRATION_URL"] == (
        "postgres://snapotter:OwnerDbPassword2026@snapotter-postgres:5432/snapotter"
    )
    assert env["REDIS_URL"] == "redis://:RedisPassword2026@snapotter-redis:6379"

    pg_svc = services["snapotter-postgres"]
    assert pg_svc["networks"] == ["snapotter_internal"]
    assert "ports" not in pg_svc
    assert pg_svc["environment"]["POSTGRES_PASSWORD"] == "OwnerDbPassword2026"

    redis_svc = services["snapotter-redis"]
    assert redis_svc["networks"] == ["snapotter_internal"]
    assert "ports" not in redis_svc
    assert redis_svc["environment"]["REDISCLI_AUTH"] == "RedisPassword2026"
    assert "RedisPassword2026" in redis_svc["command"]

    assert compose["networks"]["snapotter_internal"]["internal"] is True
