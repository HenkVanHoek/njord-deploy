# src/configurator_app/routes/core_engine_routes.py
"""Core health, index, Swagger/OpenAPI, i18n, container engine, and NixOS routes."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import Any

from flask import (
    Flask,
    Response,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
)

from configurator_app.openapi import get_openapi_spec
from configurator_app.routes.context import AppContext
from utils.auth_utils import is_api_request
from utils.i18n import SUPPORTED_LOCALES
from utils.resource_utils import get_project_version, is_server_mode
from utils.security_utils import get_safe_redirect_target


def _handle_set_language(lang_code: str) -> Any:
    """Set active session language and response cookie."""
    clean_code = lang_code.strip().lower()
    if clean_code not in SUPPORTED_LOCALES:
        return jsonify({"error": f"Unsupported language: {clean_code}"}), 400

    selected_locale = "nl" if clean_code == "nl" else "en"
    session["lang"] = selected_locale

    target = request.args.get("next") or request.referrer or "/"
    safe_target = get_safe_redirect_target(target, request.host_url) or "/"

    is_browser_nav = not request.path.startswith("/api/")
    if is_browser_nav and (request.method == "GET" or not is_api_request()):
        resp = redirect(safe_target)
        resp.set_cookie(
            "njord_lang",
            selected_locale,
            max_age=365 * 86400,
            samesite="Lax",
            httponly=True,
        )
        return resp

    json_resp = jsonify({"status": "success", "language": selected_locale})
    json_resp.set_cookie(
        "njord_lang",
        selected_locale,
        max_age=365 * 86400,
        samesite="Lax",
        httponly=True,
    )
    return json_resp


def _handle_switch_engine(ctx: AppContext) -> Any:
    """Switch active container engine dynamically and persist to .env."""
    data = request.get_json(force=True) or {}
    new_engine = data.get("engine", "").strip().lower()
    if new_engine not in ("docker", "podman"):
        return (
            jsonify(
                {"error": "Invalid container engine. Must be 'docker' or 'podman'."}
            ),
            400,
        )

    os.environ["CONTAINER_ENGINE"] = new_engine
    env_path = ctx.app_mod.Path(ctx.project_root) / ".env"
    # noinspection PyBroadException
    try:
        current_content = ""
        if env_path.exists():
            with open(env_path, "r", encoding="utf-8") as f:
                current_content = f.read()

        updated = False
        new_lines = []
        for line in current_content.splitlines():
            if line.strip().startswith("CONTAINER_ENGINE="):
                new_lines.append(f'CONTAINER_ENGINE="{new_engine}"')
                updated = True
            else:
                new_lines.append(line)
        if not updated:
            new_lines.append(f'CONTAINER_ENGINE="{new_engine}"')

        with open(env_path, "w", encoding="utf-8") as f:
            f.write("\n".join(new_lines) + "\n")

        return (
            jsonify(
                {
                    "status": "success",
                    "engine": new_engine,
                    "message": (
                        f"Container engine successfully switched to "
                        f"{new_engine.upper()}."
                    ),
                }
            ),
            200,
        )
    except Exception as exc:
        logging.error(f"Failed to persist engine setting: {exc}", exc_info=True)
        return jsonify({"error": "Failed to persist engine setting."}), 500


def _handle_nixos_preview(ctx: AppContext) -> Any:
    """Render and schema-validate NixOS config preview without deploying."""
    data = request.get_json(force=True) or {}
    selected_components = data.get("selected_components", [])
    global_vars = data.get("global_vars", {})

    if not isinstance(selected_components, list) or not selected_components:
        return jsonify({"error": "selected_components must be a non-empty list"}), 400
    if not isinstance(global_vars, dict):
        global_vars = {}

    # noinspection PyBroadException
    try:
        from drivers import NixConfigRenderer

        renderer = NixConfigRenderer(component_reader=ctx.component_manager.reader)
        result = renderer.render_components(
            [str(c) for c in selected_components], global_vars
        )
        return (
            jsonify(
                {
                    "nix_content": result.nix_content,
                    "rendered_components": result.rendered_components,
                    "secret_paths": [s.remote_path for s in result.secret_files],
                    "firewall_tcp_ports": result.firewall_tcp_ports,
                    "firewall_udp_ports": result.firewall_udp_ports,
                    "warnings": result.warnings,
                }
            ),
            200,
        )
    except Exception as exc:
        logging.warning("NixOS preview generation failed: %s", exc)
        return jsonify({"error": "Failed to generate NixOS preview."}), 400


def _handle_nixos_catalog() -> Any:
    """Return searchable, paginated NixOS options or Nixpkgs packages."""
    from drivers import NixOSCatalog

    kind = request.args.get("kind", "services").strip().lower()
    query = request.args.get("q", "").strip()
    category = request.args.get("category", "all").strip()
    include_system = request.args.get("include_system", "false").lower() == "true"
    verified_only = request.args.get("verified_only", "false").lower() == "true"
    include_unfree = request.args.get("include_unfree", "true").lower() == "true"
    include_broken = request.args.get("include_broken", "false").lower() == "true"
    try:
        page = int(request.args.get("page", "1"))
    except ValueError:
        page = 1
    try:
        page_size = int(request.args.get("page_size", "24"))
    except ValueError:
        page_size = 24

    catalog = NixOSCatalog()
    if kind == "packages":
        payload = catalog.search_packages(
            query=query,
            category=category,
            include_unfree=include_unfree,
            include_broken=include_broken,
            page=page,
            page_size=page_size,
        )
    else:
        payload = catalog.search(
            query=query,
            category=category,
            include_system=include_system,
            verified_only=verified_only,
            page=page,
            page_size=page_size,
        )
    payload["kind"] = "packages" if kind == "packages" else "services"
    payload["sync_status"] = catalog.get_sync_status()
    return jsonify(payload), 200


def _handle_health_check(ctx: AppContext) -> Any:
    """Return health status, active mode, and catalog size."""
    mode = "service" if is_server_mode() else "standalone"
    all_components = ctx.component_manager.reader.get_all_components()
    catalog_count = len(all_components) if isinstance(all_components, dict) else 0
    return (
        jsonify(
            {
                "status": "ok",
                "version": get_project_version(),
                "mode": mode,
                "services_catalog": catalog_count,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        ),
        200,
    )


def _handle_engine_status() -> Any:
    """Return active container engine and remote component repository status."""
    from managers.sync_manager import SyncManager
    from utils.container_engine import ContainerEngine

    engine = ContainerEngine()
    repo_config = SyncManager.get_repo_config()
    return jsonify(
        {
            "engine": engine.engine,
            "is_docker": engine.is_docker,
            "is_podman": engine.is_podman,
            "supported_engines": ["docker", "podman"],
            "repo_url": repo_config.get("url"),
            "repo_branch": repo_config.get("branch"),
            "is_remote_sync_enabled": repo_config.get("is_enabled"),
        }
    )


def _handle_sync_nixos_catalog() -> Any:
    """Download upstream NixOS channel options.json & packages.json index."""
    from drivers import sync_upstream_catalog

    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        data = {}
    channel = data.get("channel")
    include_packages = bool(data.get("include_packages", True))
    # noinspection PyBroadException
    try:
        summary = sync_upstream_catalog(
            channel=str(channel) if channel else None,
            include_packages=include_packages,
        )
        return jsonify({"status": "success", **summary}), 200
    except ValueError as exc:
        logging.warning("Invalid NixOS catalog sync request: %s", exc)
        return jsonify({"error": "Invalid NixOS catalog sync parameters."}), 400
    except Exception as exc:
        logging.error("NixOS catalog sync failed: %s", exc, exc_info=True)
        return jsonify({"error": "Catalog sync failed due to an internal error."}), 500


def _handle_validate_repository() -> Any:
    """Validate connectivity to a candidate components repository URL."""
    from managers.sync_manager import SyncManager

    data = request.get_json(force=True) or {}
    repo_url = str(data.get("url", "")).strip()
    branch = str(data.get("branch", "main")).strip()
    token = str(data.get("token", "")).strip()
    if not repo_url:
        return (
            jsonify({"valid": False, "message": "Repository URL cannot be empty."}),
            400,
        )
    is_valid, msg = SyncManager.validate_remote_repo(repo_url, branch, token or None)
    return jsonify({"valid": is_valid, "message": msg}), (200 if is_valid else 400)


def _handle_first_run_status(ctx: AppContext) -> Any:
    """Return whether first-run onboarding is pending."""
    env_path = ctx.app_mod.Path(ctx.project_root) / ".env"
    is_first_run = not env_path.exists()
    if env_path.exists():
        # noinspection PyBroadException
        try:
            content = env_path.read_text(encoding="utf-8")
            if "CONTAINER_ENGINE=" in content or "COMPONENTS_REPO_URL=" in content:
                is_first_run = False
        except Exception as exc:
            logging.debug(f"Could not read .env: {exc}")
    return jsonify({"first_run": is_first_run})


def register_core_engine_routes(flask_app: Flask, ctx: AppContext) -> None:
    """Register core UI, health, OpenAPI, i18n, engine, and NixOS routes."""

    @flask_app.route("/health", methods=["GET"])
    @flask_app.route("/api/health", methods=["GET"])
    @flask_app.route("/api/v1/health", methods=["GET"])
    def health_check():
        return _handle_health_check(ctx)

    @flask_app.route("/", methods=["GET"])
    def index():
        from managers.sync_manager import SyncManager
        from utils.container_engine import get_configured_engine

        return render_template(
            "index.html",
            container_engine=get_configured_engine(),
            repo_config=SyncManager.get_repo_config(),
        )

    @flask_app.route("/api/docs", methods=["GET"])
    def api_docs_page():
        return render_template("swagger.html")

    @flask_app.route("/api/openapi.json", methods=["GET"])
    def openapi_spec_json():
        return jsonify(get_openapi_spec()), 200

    @flask_app.route("/robots.txt", methods=["GET"])
    def robots_txt() -> Response:
        return send_from_directory(
            flask_app.static_folder or "static", "robots.txt", mimetype="text/plain"
        )

    @flask_app.route("/llms.txt", methods=["GET"])
    def llms_txt() -> Response:
        return send_from_directory(
            flask_app.static_folder or "static", "llms.txt", mimetype="text/markdown"
        )

    @flask_app.route("/llms-full.txt", methods=["GET"])
    def llms_full_txt() -> Response:
        return send_from_directory(
            flask_app.static_folder or "static",
            "llms-full.txt",
            mimetype="text/markdown",
        )

    @flask_app.route("/api/engine-status", methods=["GET"])
    def get_engine_status():
        return _handle_engine_status()

    @flask_app.route("/api/v1/set-language/<lang_code>", methods=["POST", "GET"])
    @flask_app.route("/set-language/<lang_code>", methods=["POST", "GET"])
    def set_language(lang_code: str):
        return _handle_set_language(lang_code)

    @flask_app.route("/api/engine-switch", methods=["POST"])
    def switch_engine():
        return _handle_switch_engine(ctx)

    @flask_app.route("/api/nixos/preview", methods=["POST"])
    def preview_nixos_config():
        return _handle_nixos_preview(ctx)

    @flask_app.route("/api/nixos/catalog", methods=["GET"])
    def get_nixos_catalog():
        return _handle_nixos_catalog()

    @flask_app.route("/api/nixos/catalog/sync", methods=["POST"])
    def sync_nixos_catalog():
        return _handle_sync_nixos_catalog()

    @flask_app.route("/api/validate-repo", methods=["POST"])
    def validate_repository():
        return _handle_validate_repository()

    @flask_app.route("/api/first-run-status", methods=["GET"])
    def first_run_status():
        return _handle_first_run_status(ctx)
