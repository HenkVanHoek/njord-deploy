# src/configurator_app/settings_help_routes.py
"""Modular routes and JSON APIs for Settings and Lazy Help Documentation."""

import logging
import os
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, render_template, request

from utils.auth_utils import is_admin_configured, is_auth_enabled, load_auth_config
from utils.resource_utils import resource_path

HELP_DOCS: tuple[dict[str, str], ...] = (
    {
        "slug": "beginners-quick-start",
        "title": "Beginner's Quick Start",
        "path": "docs/GETTING_STARTED_FOR_BEGINNERS.md",
    },
    {
        "slug": "configurator-feature-tour",
        "title": "Configurator Feature Tour",
        "path": "docs/CONFIGURATOR_FEATURE_GUIDE.md",
    },
    {
        "slug": "editor-feature-tour",
        "title": "Editor Feature Tour",
        "path": "docs/EDITOR_FEATURE_GUIDE.md",
    },
    {
        "slug": "introduction",
        "title": "Introduction",
        "path": "README.md",
    },
    {
        "slug": "rest-api-reference",
        "title": "REST API Reference",
        "path": "docs/API_REFERENCE.md",
    },
    {
        "slug": "user-network-guide",
        "title": "User & Network Guide",
        "path": "docs/USER_GUIDE.md",
    },
    {
        "slug": "contributing-guide",
        "title": "Contributing Guide",
        "path": "CONTRIBUTING.md",
    },
    {
        "slug": "helper-utilities",
        "title": "Helper Utilities",
        "path": "UTILITIES.md",
    },
)

HELP_DOCS_BY_SLUG: dict[str, dict[str, str]] = {doc["slug"]: doc for doc in HELP_DOCS}


def _get_env_path() -> Path:
    """Return the project root .env file path."""
    return Path(__file__).resolve().parent.parent.parent / ".env"


def _parse_env_vars(raw_content: str) -> dict[str, str]:
    """Parse key-value pairs from raw .env text."""
    env_vars: dict[str, str] = {}
    for line in raw_content.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, val = stripped.split("=", 1)
        env_vars[key.strip()] = val.strip().strip("\"'")
    return env_vars


def _read_env_file(env_path: Path) -> tuple[dict[str, str], str, bool]:
    """Read and parse .env file safely, returning (env_vars, raw_content, ok)."""
    raw_content = ""
    if env_path.exists():
        try:
            with open(env_path, "r", encoding="utf-8") as f:
                raw_content = f.read()
        except Exception as exc:
            logging.error(f"Error reading .env: {exc}")
            return {}, "", False
    return _parse_env_vars(raw_content), raw_content, True


def _read_help_doc_content(rel_path: str) -> tuple[str, int, str | None]:
    """Read a single documentation markdown file lazily."""
    doc_path = resource_path(rel_path)
    if not doc_path.exists():
        return "Documentation file not found.", 404, "Documentation file not found."
    try:
        with open(doc_path, "r", encoding="utf-8") as f:
            return f.read(), 200, None
    except Exception as exc:
        logging.error("Failed to read help document %s: %s", rel_path, exc)
        return (
            "Failed to read documentation file.",
            500,
            "Failed to read documentation file.",
        )


def _handle_help_page() -> Any:
    """Render Help page lazily with only the first documentation tab loaded."""
    first_doc, *remaining_docs = HELP_DOCS
    first_content, _status, _err = _read_help_doc_content(first_doc["path"])
    doc_topics: list[dict[str, Any]] = [
        {
            "slug": first_doc["slug"],
            "title": first_doc["title"],
            "is_active": True,
            "content": first_content,
        }
    ]
    for doc in remaining_docs:
        doc_topics.append(
            {
                "slug": doc["slug"],
                "title": doc["title"],
                "is_active": False,
                "content": "",
            }
        )
    return render_template("help.html", doc_topics=doc_topics)


def _handle_help_doc_api(slug: str) -> Any:
    """Return markdown content for a single help topic lazily as JSON."""
    doc = HELP_DOCS_BY_SLUG.get(slug)
    if not doc:
        return jsonify({"error": "Documentation topic not found."}), 404

    content, status_code, error_msg = _read_help_doc_content(doc["path"])
    if status_code != 200:
        return jsonify({"error": error_msg}), status_code

    return (
        jsonify(
            {
                "status": "success",
                "slug": doc["slug"],
                "title": doc["title"],
                "content": content,
            }
        ),
        200,
    )


def _handle_settings_page() -> Any:
    """Render settings page with parsed environment and auth metadata."""
    env_vars, _raw_content, _ok = _read_env_file(_get_env_path())
    auth_config = load_auth_config() or {}
    auth_info = {
        "auth_enabled": is_auth_enabled(),
        "admin_configured": is_admin_configured(),
        "username": auth_config.get("username", "admin"),
        "api_key": auth_config.get("api_key", ""),
    }
    return render_template("settings.html", env_vars=env_vars, auth_info=auth_info)


def _handle_settings_get_api() -> Any:
    """Return parsed settings and raw .env content lazily as JSON."""
    env_vars, raw_content, ok = _read_env_file(_get_env_path())
    if not ok:
        return jsonify({"error": "Failed to read .env file."}), 500
    return (
        jsonify(
            {"status": "success", "env_vars": env_vars, "raw_content": raw_content}
        ),
        200,
    )


def _save_raw_env(env_path: Path, raw_content: str) -> Any:
    """Persist raw .env content and synchronize os.environ."""
    # noinspection PyBroadException
    try:
        with open(env_path, "w", encoding="utf-8") as f:
            f.write(raw_content)

        parsed_vars = _parse_env_vars(raw_content)
        for key, val in parsed_vars.items():
            os.environ[key] = val

        return (
            jsonify(
                {
                    "status": "success",
                    "message": "Settings updated successfully",
                    "env_vars": parsed_vars,
                    "raw_content": raw_content,
                }
            ),
            200,
        )
    except Exception as exc:
        logging.error(f"Failed to save .env file: {exc}", exc_info=True)
        return jsonify({"error": "Failed to save .env file."}), 500


def _save_form_env(env_path: Path, new_vars: Any) -> Any:
    """Merge form-submitted settings into existing .env non-destructively."""
    if not isinstance(new_vars, dict):
        return jsonify({"error": "Invalid settings payload"}), 400

    # noinspection PyBroadException
    try:
        current_content = ""
        if env_path.exists():
            with open(env_path, "r", encoding="utf-8") as f:
                current_content = f.read()
        updated_keys: set[str] = set()
        new_lines: list[str] = []

        for line in current_content.splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and "=" in stripped:
                key, _val = stripped.split("=", 1)
                key = key.strip()
                if key in new_vars:
                    val_str = str(new_vars[key])
                    new_lines.append(f'{key}="{val_str}"')
                    updated_keys.add(key)
                    os.environ[key] = val_str
                    continue
            new_lines.append(line)

        for key, val in new_vars.items():
            if key not in updated_keys:
                val_str = str(val)
                new_lines.append(f'{key}="{val_str}"')
                os.environ[key] = val_str

        new_content = "\n".join(new_lines) + "\n"
        with open(env_path, "w", encoding="utf-8") as f:
            f.write(new_content)

        return (
            jsonify(
                {
                    "status": "success",
                    "message": "Settings updated successfully",
                    "env_vars": _parse_env_vars(new_content),
                    "raw_content": new_content,
                }
            ),
            200,
        )
    except Exception as exc:
        logging.error(f"Failed to update settings: {exc}", exc_info=True)
        return jsonify({"error": "Failed to update settings."}), 500


def _handle_settings_post_api() -> Any:
    """Dispatch raw or form settings updates."""
    data = request.get_json(silent=True) or {}
    mode = data.get("mode")
    env_path = _get_env_path()
    if mode == "raw":
        return _save_raw_env(env_path, str(data.get("raw_content", "")))
    if mode == "form":
        return _save_form_env(env_path, data.get("settings", {}))
    return jsonify({"error": "Invalid update mode"}), 400


def register_settings_help_routes(flask_app: Flask) -> None:
    """Register Help and Settings page routes plus their JSON APIs."""

    @flask_app.route("/help", methods=["GET"])
    def help_page():
        return _handle_help_page()

    @flask_app.route("/api/help/<slug>", methods=["GET"])
    def get_help_doc_api(slug: str):
        return _handle_help_doc_api(slug)

    @flask_app.route("/settings", methods=["GET"])
    def settings_page():
        return _handle_settings_page()

    @flask_app.route("/api/settings", methods=["GET"])
    def get_settings_api():
        return _handle_settings_get_api()

    @flask_app.route("/api/settings", methods=["POST"])
    def update_settings():
        return _handle_settings_post_api()
