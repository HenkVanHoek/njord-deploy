# src/editor_app/routes/component_routes.py
"""Editor shell, shared CSS fallback, and Component CRUD/template/config routes."""

import logging
import os
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request, send_from_directory

from utils.resource_utils import resource_path
from utils.security_utils import sanitize_log_value

from .context import EditorAppContext


def _serve_shared_css_asset(ctx: EditorAppContext, filename: str):
    """Locate and serve a shared CSS file from editor or configurator static dirs."""
    editor_pkg_dir = Path(ctx.app_mod.__file__).parent
    candidate_dirs = [
        resource_path("src/editor_app/static/css"),
        resource_path("src/configurator_app/static/css"),
        ctx.project_root / "src" / "editor_app" / "static" / "css",
        ctx.project_root / "src" / "configurator_app" / "static" / "css",
        editor_pkg_dir / "static" / "css",
        editor_pkg_dir.parent / "configurator_app" / "static" / "css",
    ]
    for css_dir in candidate_dirs:
        if (css_dir / filename).exists():
            return send_from_directory(css_dir, filename)
    abort(404, f"{filename} not found")


def _register_component_crud_routes(flask_app: Flask, ctx: EditorAppContext) -> None:
    """Register core component list/get/create/update/delete/mark-tested endpoints."""
    cm = ctx.component_manager

    @flask_app.route("/api/components", methods=["GET"])
    def list_components():
        include_vars = request.args.get("include_variables", "false").lower() == "true"
        all_comps = cm.get_all_components(include_variables=include_vars)
        return jsonify({comp["id"]: comp for comp in all_comps}), 200

    @flask_app.route("/api/components/<comp_id>", methods=["GET"])
    def get_component(comp_id):
        details = cm.get_component_details(comp_id)
        if details:
            return jsonify(details), 200
        abort(404, f"Component '{comp_id}' not found")

    @flask_app.route("/api/components/<comp_id>", methods=["PUT"])
    def update_component(comp_id):
        data = request.get_json() or {}
        try:
            cm.update_component_metadata(comp_id, data)
            return jsonify({"status": "updated"}), 200
        except KeyError:
            abort(404, f"Component '{comp_id}' not found")
        except ValueError as e:
            logging.warning(
                "Invalid metadata for %s: %s",
                sanitize_log_value(comp_id),
                sanitize_log_value(e),
            )
            return jsonify({"error": "Invalid component metadata"}), 400
        except Exception as e:
            logging.error(
                "Failed to update metadata for %s: %s",
                sanitize_log_value(comp_id),
                sanitize_log_value(e),
                exc_info=True,
            )
            abort(500, "Internal error updating component metadata")

    @flask_app.route("/api/components", methods=["POST"])
    def add_component():
        data = request.get_json() or {}
        component_id = data.get("id")
        if not component_id or not isinstance(component_id, str):
            abort(400, "A valid Component ID string is required")
        meta = data.get("meta") or {}
        name = meta.get("name", component_id.capitalize())
        try:
            cm.create_component(component_id, name)
            if meta:
                cm.update_component_metadata(component_id, meta)
            return jsonify({"status": "created"}), 201
        except ValueError:
            abort(409, "Component already exists or invalid ID format")
        except Exception as e:
            logging.error(
                "Failed to create component %s: %s",
                sanitize_log_value(component_id),
                sanitize_log_value(e),
                exc_info=True,
            )
            abort(500, "Internal error creating component")

    @flask_app.route("/api/components/<comp_id>", methods=["DELETE"])
    def delete_component(comp_id):
        try:
            cm.delete_component(comp_id)
            return jsonify({"status": "deleted"}), 200
        except KeyError:
            abort(404, f"Component '{comp_id}' not found")
        except Exception as e:
            logging.error(
                "Failed to delete component %s: %s",
                sanitize_log_value(comp_id),
                sanitize_log_value(e),
                exc_info=True,
            )
            abort(500, "Internal error deleting component")

    @flask_app.route("/api/components/<comp_id>/mark-tested", methods=["POST"])
    def mark_component_tested_route(comp_id):
        try:
            data = request.get_json(silent=True) or {}
            cm.mark_component_tested(
                comp_id, test_status=data.get("test_status", "stable")
            )
            return (
                jsonify(
                    {
                        "status": "success",
                        "message": f"Component '{comp_id}' marked as tested",
                    }
                ),
                200,
            )
        except KeyError:
            abort(404, f"Component '{comp_id}' not found")
        except Exception as e:
            logging.error(
                "Failed to mark component %s as tested: %s",
                sanitize_log_value(comp_id),
                sanitize_log_value(e),
                exc_info=True,
            )
            abort(500, f"Internal error marking component {comp_id} as tested")


def _register_component_files_routes(flask_app: Flask, ctx: EditorAppContext) -> None:
    """Register variables, template, companion configs, and validation routes."""
    cm = ctx.component_manager

    @flask_app.route("/api/components/<comp_id>/variables", methods=["PUT"])
    def update_vars(comp_id):
        payload = request.get_json() or {}
        if not isinstance(payload, dict):
            abort(400, "Payload must be a dictionary")
        try:
            cm.update_component_variables(comp_id, payload)
            return jsonify({"status": "updated"}), 200
        except Exception as e:
            logging.error(
                "Failed to save variables for %s: %s",
                sanitize_log_value(comp_id),
                sanitize_log_value(e),
                exc_info=True,
            )
            abort(500, "Internal error saving component variables")

    @flask_app.route("/api/components/<comp_id>/template", methods=["GET"])
    def get_component_template(comp_id):
        try:
            return cm.get_component_template_content(comp_id), 200
        except Exception as e:
            logging.error(
                "Failed to read template for %s: %s",
                sanitize_log_value(comp_id),
                sanitize_log_value(e),
                exc_info=True,
            )
            abort(500, "Internal error reading component template")

    @flask_app.route("/api/components/<comp_id>/template", methods=["PUT"])
    def update_component_template(comp_id):
        try:
            cm.update_component_template_content(
                comp_id, request.get_data(as_text=True)
            )
            return jsonify({"status": "updated"}), 200
        except Exception as e:
            logging.error(
                "Failed to save template for %s: %s",
                sanitize_log_value(comp_id),
                sanitize_log_value(e),
                exc_info=True,
            )
            abort(500, "Internal error saving component template")

    @flask_app.route("/api/components/<comp_id>/configs", methods=["GET"])
    def get_component_configs(comp_id):
        try:
            return jsonify({"configs": cm.get_component_configs(comp_id)}), 200
        except Exception as e:
            logging.error(
                "Failed to read configs for %s: %s",
                sanitize_log_value(comp_id),
                sanitize_log_value(e),
                exc_info=True,
            )
            abort(500, "Internal error reading component configs")

    @flask_app.route(
        "/api/components/<comp_id>/configs/<path:filename>", methods=["PUT"]
    )
    def save_component_config(comp_id, filename):
        try:
            if cm.save_component_config(
                comp_id, filename, request.get_data(as_text=True)
            ):
                return jsonify({"status": "saved"}), 200
            abort(500, "Failed to save configuration template")
        except Exception as e:
            logging.error(
                "Failed to save config %s for %s: %s",
                sanitize_log_value(filename),
                sanitize_log_value(comp_id),
                sanitize_log_value(e),
                exc_info=True,
            )
            abort(500, "Internal error saving component config")

    @flask_app.route(
        "/api/components/<comp_id>/configs/<path:filename>", methods=["DELETE"]
    )
    def delete_component_config(comp_id, filename):
        try:
            if cm.delete_component_config(comp_id, filename):
                return jsonify({"status": "deleted"}), 200
            abort(500, "Failed to delete configuration template")
        except Exception as e:
            logging.error(
                "Failed to delete config %s for %s: %s",
                sanitize_log_value(filename),
                sanitize_log_value(comp_id),
                sanitize_log_value(e),
                exc_info=True,
            )
            abort(500, "Internal error deleting component config")


def _register_component_meta_routes(flask_app: Flask, ctx: EditorAppContext) -> None:
    """Register validation, conflict gatekeeper, group assignment, and ordering."""
    cm = ctx.component_manager

    @flask_app.route("/api/components/<comp_id>/validate", methods=["POST"])
    def validate_component(comp_id):
        data = request.get_json() or {}
        try:
            cm.validate_component_configuration(
                comp_id, data.get("template_content", ""), data.get("variables", [])
            )
            return (
                jsonify(
                    {"status": "valid", "message": "Template validation successful!"}
                ),
                200,
            )
        except ValueError as e:
            logging.warning(
                "Validation failed for %s: %s",
                sanitize_log_value(comp_id),
                sanitize_log_value(e),
            )
            return jsonify({"error": "Template validation failed"}), 400
        except Exception as e:
            logging.error(
                "Unexpected validation error for %s: %s",
                sanitize_log_value(comp_id),
                sanitize_log_value(e),
                exc_info=True,
            )
            abort(500, "Unexpected validation error occurred")

    @flask_app.route(
        "/api/components/<comp_id>/validate_metadata_conflicts", methods=["POST"]
    )
    def validate_metadata_conflicts(comp_id):
        data = request.get_json() or {}
        try:
            cm.validate_metadata_conflicts(comp_id, data.get("conflicts_with", []))
            return jsonify({"status": "valid"}), 200
        except ValueError as e:
            logging.warning(
                "Metadata conflicts validation failed: %s", sanitize_log_value(e)
            )
            return jsonify({"error": "Metadata conflict validation failed"}), 400
        except Exception as e:
            logging.error(
                "Unexpected validation error for %s: %s",
                sanitize_log_value(comp_id),
                sanitize_log_value(e),
                exc_info=True,
            )
            abort(500, "Unexpected validation error occurred")

    @flask_app.route("/api/components/<comp_id>/group", methods=["PUT"])
    def update_component_group_route(comp_id):
        data = request.get_json() or {}
        new_group = data.get("group")
        if not new_group or not isinstance(new_group, str):
            abort(400, "Group ID is required and must be a string")
        try:
            cm.update_component_group(comp_id, new_group)
            return jsonify({"status": "updated"}), 200
        except KeyError:
            abort(404, f"Component '{comp_id}' not found")
        except Exception as e:
            logging.error(
                "Failed to update group for %s: %s",
                sanitize_log_value(comp_id),
                sanitize_log_value(e),
                exc_info=True,
            )
            abort(500, "Internal error updating component group")

    @flask_app.route("/api/components/order", methods=["PUT"])
    def update_components_order_route():
        new_order = request.get_json()
        if not isinstance(new_order, list):
            abort(400, "Payload must be a list of component IDs")
        try:
            cm.update_components_order(new_order)
            return jsonify({"status": "updated"}), 200
        except Exception as e:
            logging.error(f"Failed to update components order: {e}", exc_info=True)
            abort(500, "Internal error updating component ordering")


def register_component_routes(flask_app: Flask, ctx: EditorAppContext) -> None:
    """Register Editor UI shell, shared CSS assets, and component API routes."""

    @flask_app.route("/static/css/njorddeploy-style.css")
    def serve_shared_css():
        return _serve_shared_css_asset(ctx, "njorddeploy-style.css")

    @flask_app.route("/static/css/tokens.css")
    def serve_tokens_css():
        return _serve_shared_css_asset(ctx, "tokens.css")

    @flask_app.route("/")
    def index():
        has_gemini_key = bool(os.environ.get("GEMINI_API_KEY"))
        return render_template("editor.html", has_gemini_key=has_gemini_key)

    _register_component_crud_routes(flask_app, ctx)
    _register_component_files_routes(flask_app, ctx)
    _register_component_meta_routes(flask_app, ctx)
