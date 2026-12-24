# src/editor_app/app.py
"""Application factory for the NjordDeploy Developer Component Editor."""

import logging
import os
import sys
from pathlib import Path
from typing import Any, Optional

import requests  # noqa: F401 - re-exported for route/test patching
from flask import Flask

from managers.component_manager import ComponentManager
from utils.ai_generator import (  # noqa: F401 - re-exported for route/test patching
    AIGenerator,
    suggest_unique_component_id,
)
from utils.auth_utils import (  # noqa: F401 - re-exported for route/test patching
    GLOBAL_RATE_LIMITER,
    extract_api_key_from_request,
    get_client_ip,
    get_or_create_secret_key,
    hash_password,
    is_admin_configured,
    is_api_request,
    is_auth_enabled,
    save_auth_config,
    validate_password_strength,
    validate_username,
    verify_api_key,
    verify_credentials,
)
from utils.i18n import SUPPORTED_LOCALES, init_i18n  # noqa: F401
from utils.resource_utils import get_components_paths
from utils.security_utils import get_safe_redirect_target  # noqa: F401

logging.basicConfig(level=logging.INFO)


def save_api_key_to_env(
    key: Optional[str] = None,
    provider: str = "gemini",
    base_url: Optional[str] = None,
    model: Optional[str] = None,
    project_root: Optional[Any] = None,
) -> None:
    """Save API key, base URL, and/or model to the local .env file."""
    from utils.ai_provider_manager import save_api_key_to_env_file

    save_api_key_to_env_file(
        key=key,
        provider=provider,
        base_url=base_url,
        model=model,
        project_root=project_root,
    )


def _load_env_and_project_root() -> Path:
    """Load .env from frozen or source layout and return project root path."""
    from dotenv import load_dotenv

    if getattr(sys, "frozen", False):
        bundle_dir = Path(getattr(sys, "_MEIPASS", ""))
        exe_dir = Path(sys.executable).parent
        candidates = [
            exe_dir / ".env",
            Path.cwd() / ".env",
            Path(os.environ.get("NJORD_DATA_DIR", "/var/lib/njorddeploy")) / ".env",
            Path("/opt/njorddeploy/.env"),
        ]
        loaded = False
        for env_candidate in candidates:
            if env_candidate.exists():
                load_dotenv(dotenv_path=env_candidate, override=True)
                loaded = True
                break
        if not loaded:
            load_dotenv()
        return bundle_dir

    project_root = Path(__file__).parent.parent.parent
    load_dotenv(dotenv_path=project_root / ".env")
    return project_root


def _build_flask_instance(project_root: Path) -> Flask:
    """Instantiate Flask with frozen-aware paths, secure cookies, and ProxyFix."""
    if getattr(sys, "frozen", False):
        bundle_dir = Path(getattr(sys, "_MEIPASS", ""))
        template_folder = bundle_dir / "src" / "editor_app" / "templates"
        if not template_folder.exists():
            template_folder = bundle_dir / "templates"
        static_folder = bundle_dir / "src" / "editor_app" / "static"
        if not static_folder.exists():
            static_folder = bundle_dir / "static"
        app = Flask(
            __name__,
            template_folder=str(template_folder),
            static_folder=str(static_folder),
        )
    else:
        app = Flask(__name__)

    app.config["TEMPLATES_AUTO_RELOAD"] = True
    app.jinja_env.auto_reload = True
    app.secret_key = get_or_create_secret_key()
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_NAME"] = "njord_session"
    if os.environ.get("NJORD_COOKIE_SECURE", "").lower() in ("true", "1"):
        app.config["SESSION_COOKIE_SECURE"] = True

    from werkzeug.middleware.proxy_fix import ProxyFix

    app.wsgi_app = ProxyFix(  # type: ignore
        app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1
    )

    from jinja2 import ChoiceLoader, FileSystemLoader

    configurator_tpl = project_root / "src" / "configurator_app" / "templates"
    if configurator_tpl.exists() and app.jinja_loader:
        app.jinja_loader = ChoiceLoader(
            [app.jinja_loader, FileSystemLoader(str(configurator_tpl))]
        )
    return app


def _resolve_component_paths(
    app: Flask, project_root: Path, test_config: Optional[dict[str, Any]]
) -> tuple[Path, Path]:
    """Resolve metadata file and component_templates paths for test/dev/frozen runs."""
    if test_config:
        app.config.update(test_config)
        return (
            Path(
                test_config.get("METADATA_FILE_PATH", "config/components_metadata.json")
            ),
            Path(test_config.get("TEMPLATES_PATH", "component_templates")),
        )
    if (
        not getattr(sys, "frozen", False)
        and (project_root / "config" / "components_metadata.json").exists()
    ):
        return (
            project_root / "config" / "components_metadata.json",
            project_root / "component_templates",
        )

    from utils.resource_utils import seed_user_components_if_needed

    seed_user_components_if_needed()
    return get_components_paths()


def create_app(test_config=None):
    """Application factory for the Developer Editor."""
    project_root = _load_env_and_project_root()
    app = _build_flask_instance(project_root)
    init_i18n(app)

    meta_file_path, templates_path_obj = _resolve_component_paths(
        app, project_root, test_config
    )
    component_manager = ComponentManager(
        templates_path=str(templates_path_obj),
        metadata_file_path=str(meta_file_path),
    )

    from managers.sync_manager import SyncManager  # type: ignore

    sync_manager = SyncManager(
        local_metadata_path=meta_file_path,
        local_templates_path=templates_path_obj,
    )

    from .routes import EditorAppContext, register_all_editor_routes

    ctx = EditorAppContext(
        app_mod=sys.modules[__name__],
        component_manager=component_manager,
        sync_manager=sync_manager,
        project_root=project_root,
    )
    register_all_editor_routes(app, ctx)
    return app


if __name__ == "__main__":
    from waitress import serve

    editor_app = create_app()
    port = int(os.environ.get("EDITOR_PORT", 5000))
    host = os.environ.get("EDITOR_HOST", "0.0.0.0")  # nosec B104
    serve(editor_app, host=host, port=port, threads=6)
