# src/configurator_app/app.py
"""NjordDeploy Configurator Flask application factory and snapshot helpers."""

import logging
import os
import re
import sys
from datetime import datetime
from pathlib import Path

from flask import Flask
from werkzeug.utils import secure_filename

from configurator_app.routes import register_all_routes
from configurator_app.routes.context import AppContext
from managers.agent_manager import AgentManager
from managers.backup_manager import BackupManager
from managers.billing_manager import BillingManager
from managers.chatwoot_bot_manager import ChatwootBotManager
from managers.component_manager import ComponentManager
from managers.database_manager import DatabaseManager
from managers.deployment_evaluator import evaluate_deployment
from managers.deployment_manager import DeploymentManager
from managers.setup_manager import SetupManager
from managers.ssh_manager import SSHManager
from node_scanner import NodeScanner, get_tailscale_status
from utils.auth_utils import (
    GLOBAL_RATE_LIMITER,
    extract_api_key_from_request,
    generate_api_key,
    get_or_create_secret_key,
    is_admin_configured,
    is_auth_enabled,
    load_auth_config,
    save_auth_config,
    validate_password_strength,
    validate_username,
    verify_api_key,
    verify_credentials,
)
from utils.i18n import init_i18n
from utils.resource_utils import (
    get_app_data_dir,
    get_components_paths,
    seed_user_components_if_needed,
)

# Re-exported symbols kept at module scope for backwards-compatible unit test patching
__all__ = [
    "BackupManager",
    "ComponentManager",
    "DeploymentManager",
    "DatabaseManager",
    "SetupManager",
    "SSHManager",
    "NodeScanner",
    "get_tailscale_status",
    "ChatwootBotManager",
    "evaluate_deployment",
    "GLOBAL_RATE_LIMITER",
    "extract_api_key_from_request",
    "generate_api_key",
    "is_admin_configured",
    "is_auth_enabled",
    "load_auth_config",
    "save_auth_config",
    "validate_password_strength",
    "validate_username",
    "verify_api_key",
    "verify_credentials",
    "get_app_data_dir",
    "secure_filename",
    "safe_join",
    "analyze_snapshot",
    "map_analysis_to_report_errors",
    "create_app",
]

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)


def safe_join(base_dir: Path, user_path: str) -> Path:
    """Safely join base dir and user path to prevent path traversal."""
    raw_str = str(user_path).strip()
    if not re.match(r"^[a-zA-Z0-9_-]+$", raw_str):
        raise ValueError(f"Invalid path component: {user_path}")
    clean_name = secure_filename(os.path.basename(raw_str))
    if not clean_name or clean_name != raw_str:
        raise ValueError(f"Invalid path component: {user_path}")
    resolved_base = base_dir.resolve()
    resolved_target = (resolved_base / clean_name).resolve()
    if not resolved_target.is_relative_to(resolved_base):
        raise ValueError(f"Path traversal detected: {user_path}")
    return resolved_target


def _collect_snapshot_usage(snapshot: dict) -> tuple[dict[int, str], set[str]]:
    """Extract active ports and existing volume host paths from a host snapshot."""
    used_ports = {
        p["port"]: p["process_name"] for p in snapshot.get("native_processes", [])
    }
    existing_volumes: set[str] = set()

    for container in snapshot.get("containers", []):
        ports_str = str(container.get("ports", ""))
        for part in ports_str.replace(",", " ").split():
            if "0.0.0.0:" in part and "->" in part:
                try:
                    _, after_ip, *_ = part.split("0.0.0.0:", 1)
                    port_num_str, *_ = after_ip.split("->", 1)
                    if port_num_str.isdigit():
                        used_ports[int(port_num_str)] = (
                            f"docker container ({container.get('name')})"
                        )
                except (ValueError, IndexError):
                    continue

        mounts_val = container.get("mounts", "")
        for mount in str(mounts_val).split(",") if mounts_val else []:
            if ":" in mount:
                host_path, *_ = mount.split(":", 1)
                if "." not in Path(host_path).name:
                    existing_volumes.add(host_path)

    return used_ports, existing_volumes


def analyze_snapshot(components, snapshot, _is_reinstallation):
    """Analyze system snapshot against components for conflicts/warnings."""
    conflicts: dict[str, list[dict]] = {"ports": [], "volumes": []}
    warnings: list[dict] = []
    used_ports, existing_volumes = _collect_snapshot_usage(snapshot)

    for component in components:
        comp_name = str(component.get("name", "unknown"))
        comp_id_clean = str(component.get("id", comp_name)).lower().replace("-", "")

        for raw_port_str in component.get("ports", []):
            port_str = str(raw_port_str)
            if ":" not in port_str:
                continue
            before_colon, *_ = port_str.split(":", 1)
            if not before_colon.isdigit():
                continue
            port = int(before_colon)
            if port not in used_ports:
                continue

            conflicting_service = used_ports[port]
            conflicting_clean = conflicting_service.lower().replace("-", "")
            conflict_type = "UNEXPECTED_DOCKER_CONFLICT"
            if conflicting_service == "unknown":
                conflict_type = "EXPECTED_REINSTALLATION"
            elif "docker" not in conflicting_service:
                conflict_type = "DANGEROUS_NATIVE_PROCESS_CONFLICT"
            elif (
                "docker container" in conflicting_service.lower()
                and comp_id_clean in conflicting_clean
            ):
                conflict_type = "EXPECTED_REINSTALLATION"

            conflicts["ports"].append(
                {
                    "port": port,
                    "conflict_type": conflict_type,
                    "conflicting_service": conflicting_service,
                    "proposed_service": comp_name,
                }
            )

        for raw_volume_str in component.get("volumes", []):
            volume_str = str(raw_volume_str)
            if ":" in volume_str:
                host_path, *_ = volume_str.split(":", 1)
                if host_path in existing_volumes:
                    conflicts["volumes"].append(
                        {
                            "volume_path": host_path,
                            "conflict_type": "EXISTING_VOLUME_CONFLICT",
                            "proposed_service": comp_name,
                        }
                    )

    ram = snapshot.get("resources", {}).get("ram", {})
    total_mb = int(ram.get("total_mb", 0))
    used_mb = int(ram.get("used_mb", 0))
    if total_mb > 0 and (used_mb / total_mb) > 0.9:
        warnings.append(
            {
                "type": "RAM",
                "message": "The target system is using over 90% of its RAM.",
            }
        )
    return conflicts, warnings


def map_analysis_to_report_errors(analysis_results: dict, target_ip: str) -> list[dict]:
    """Maps analysis results to standard ReportError structures."""
    errors = []
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conflicts = analysis_results.get("external_conflicts", {})

    for conflict in conflicts.get("ports", []):
        port = conflict.get("port")
        conflict_type = conflict.get("conflict_type")
        conflicting_service = conflict.get("conflicting_service")
        proposed_service = str(conflict.get("proposed_service", "N/A"))
        errors.append(
            {
                "type": f"Validation:PortConflict:{conflict_type}",
                "summary": f"Host port {port} conflict detected.",
                "details": (
                    f"Port {port} is already in use by: '{conflicting_service}'. "
                    f"The service '{proposed_service}' requires this port. "
                    f"Conflict Type: {conflict_type}."
                ),
                "component_id": proposed_service.lower().replace(" ", "-"),
                "timestamp": timestamp,
            }
        )

    for conflict in conflicts.get("volumes", []):
        volume_path = conflict.get("volume_path")
        conflict_type = conflict.get("conflict_type")
        proposed_service = str(conflict.get("proposed_service", "N/A"))
        errors.append(
            {
                "type": f"Validation:VolumeConflict:{conflict_type}",
                "summary": f"Host volume path conflict detected at '{volume_path}'.",
                "details": (
                    f"The path '{volume_path}' already exists on the target system "
                    f"({target_ip}) and is required for volume mounting by the service "
                    f"'{proposed_service}'. Conflict Type: {conflict_type}. "
                    f"This may lead to data corruption or permission issues."
                ),
                "component_id": proposed_service.lower().replace(" ", "-"),
                "timestamp": timestamp,
            }
        )

    for warning in analysis_results.get("resource_warnings", []):
        warning_type = str(warning.get("type", "unknown"))
        message = str(warning.get("message", ""))
        errors.append(
            {
                "type": f"Warning:Resource:{warning_type}",
                "summary": f"Resource warning detected: {warning_type}",
                "details": (
                    f"The resource analysis on {target_ip} generated a warning: "
                    f"{message}. Deployment may proceed, but performance may be "
                    f"impacted."
                ),
                "component_id": "N/A",
                "timestamp": timestamp,
            }
        )

    return errors


def _load_dotenv_and_build_flask() -> tuple[Flask, Path]:
    """Load .env from frozen or development path and instantiate Flask."""
    from dotenv import load_dotenv

    if getattr(sys, "frozen", False):
        bundle_dir = Path(sys._MEIPASS)  # type: ignore[attr-defined]
        project_root = bundle_dir
        exe_dir = Path(sys.executable).parent
        loaded = False
        candidates = [
            exe_dir / ".env",
            Path.cwd() / ".env",
            Path(os.environ.get("NJORD_DATA_DIR", "/var/lib/njorddeploy")) / ".env",
            Path("/opt/njorddeploy/.env"),
        ]
        for env_candidate in candidates:
            if env_candidate.exists():
                load_dotenv(dotenv_path=env_candidate, override=True)
                loaded = True
                break
        if not loaded:
            load_dotenv()

        template_folder = bundle_dir / "src" / "configurator_app" / "templates"
        if not template_folder.exists():
            template_folder = bundle_dir / "templates"
        static_folder = bundle_dir / "src" / "configurator_app" / "static"
        if not static_folder.exists():
            static_folder = bundle_dir / "static"
        flask_app = Flask(
            __name__,
            template_folder=str(template_folder),
            static_folder=str(static_folder),
            static_url_path="/static",
        )
        return flask_app, project_root

    project_root = Path(__file__).resolve().parent.parent.parent
    load_dotenv(dotenv_path=project_root / ".env")
    flask_app = Flask(__name__, static_folder="static", static_url_path="/static")
    return flask_app, project_root


def create_app(test_config=None):
    """Factory function to create and configure the Flask application."""
    flask_app, project_root = _load_dotenv_and_build_flask()

    flask_app.secret_key = get_or_create_secret_key()
    flask_app.config["SESSION_COOKIE_HTTPONLY"] = True
    flask_app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    flask_app.config["SESSION_COOKIE_NAME"] = "njord_session"
    if os.environ.get("NJORD_COOKIE_SECURE", "").lower() in ("true", "1"):
        flask_app.config["SESSION_COOKIE_SECURE"] = True

    from werkzeug.middleware.proxy_fix import ProxyFix

    flask_app.wsgi_app = ProxyFix(  # type: ignore
        flask_app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1
    )

    if test_config:
        flask_app.config.update(test_config)

    seed_user_components_if_needed()
    metadata_path_obj, templates_path_obj = get_components_paths()

    component_manager = ComponentManager(
        metadata_file_path=str(metadata_path_obj),
        templates_path=str(templates_path_obj),
    )
    app_data_dir = get_app_data_dir()
    output_dir = app_data_dir / "output"

    db_mgr = DatabaseManager.get_instance()
    init_i18n(flask_app)

    flask_app.deployment_tasks = {}  # type: ignore[attr-defined]
    flask_app.map_analysis_to_report_errors = (  # type: ignore[attr-defined]
        map_analysis_to_report_errors
    )

    ctx = AppContext(
        app_mod=sys.modules[__name__],
        component_manager=component_manager,
        setup_manager=SetupManager(component_manager.reader, output_dir=output_dir),
        deployment_manager=DeploymentManager(component_manager=component_manager),
        db_mgr=db_mgr,
        billing_mgr=BillingManager(db=db_mgr),
        agent_mgr=AgentManager(db=db_mgr),
        chatwoot_bot_mgr=ChatwootBotManager(),
        templates_path_obj=templates_path_obj,
        output_dir=output_dir,
        project_root=project_root,
    )
    register_all_routes(flask_app, ctx)
    return flask_app


if __name__ == "__main__":
    from waitress import serve

    app = create_app()
    port = int(os.environ.get("CONFIGURATOR_PORT", 5001))
    host = os.environ.get("CONFIGURATOR_HOST", "0.0.0.0")  # nosec B104
    serve(app, host=host, port=port, threads=6)
