# src/editor_app/routes/catalog_admin_routes.py
"""Group management, package management, and BCrypt hash helper routes."""

import logging

from flask import Flask, abort, jsonify, request

from utils.security_utils import sanitize_log_value

from .context import EditorAppContext


def register_catalog_admin_routes(flask_app: Flask, ctx: EditorAppContext) -> None:
    """Register group, package, and auth-hash generation API routes."""
    cm = ctx.component_manager

    @flask_app.route("/api/groups/order", methods=["PUT"])
    def update_groups_order_route():
        new_order = request.get_json()
        if not isinstance(new_order, list):
            abort(400, "Payload must be a list of group IDs")
        try:
            cm.update_group_order(new_order)
            return jsonify({"status": "updated"}), 200
        except Exception as e:
            logging.error(f"Failed to update groups order: {e}", exc_info=True)
            abort(500, "Internal error updating groups order")

    @flask_app.route("/api/groups/<group_id>/rename", methods=["PUT"])
    def rename_group_route(group_id):
        data = request.get_json() or {}
        new_name = data.get("name")
        if not new_name or not isinstance(new_name, str):
            abort(400, "New name is required and must be a string")
        try:
            cm.rename_group(group_id, new_name)
            return jsonify({"status": "updated"}), 200
        except ValueError:
            abort(404, "Group not found or rename failed")
        except Exception as e:
            logging.error(
                "Failed to rename group %s: %s",
                sanitize_log_value(group_id),
                sanitize_log_value(e),
                exc_info=True,
            )
            abort(500, "Internal error renaming group")

    @flask_app.route("/api/groups/<group_id>", methods=["DELETE"])
    def delete_group_route(group_id):
        try:
            cm.delete_group(group_id)
            return jsonify({"status": "deleted"}), 200
        except ValueError:
            abort(400, "Failed to delete group")
        except Exception as e:
            logging.error(
                "Failed to delete group %s: %s",
                sanitize_log_value(group_id),
                sanitize_log_value(e),
                exc_info=True,
            )
            abort(500, "Internal error deleting group")

    @flask_app.route("/api/groups", methods=["GET"])
    def list_groups():
        try:
            meta = cm.get_njorddeploy_meta()
            return jsonify(meta.get("group_rules", {})), 200
        except Exception as e:
            logging.error(f"Failed to list groups: {e}", exc_info=True)
            abort(500, "Internal error listing groups")

    @flask_app.route("/api/packages", methods=["GET"])
    def list_packages():
        return jsonify(cm.get_all_packages()), 200

    @flask_app.route("/api/packages/<pkg_id>", methods=["PUT"])
    def update_package(pkg_id):
        data = request.get_json() or {}
        raw_name = data.get("name")
        name = str(raw_name) if raw_name else pkg_id.capitalize()
        try:
            if pkg_id not in cm.get_all_packages():
                cm.create_package(pkg_id, name)
            cm.update_package_metadata(pkg_id, data)
            return jsonify({"status": "updated"}), 200
        except Exception as e:
            logging.error(
                "Failed to update package %s: %s",
                sanitize_log_value(pkg_id),
                sanitize_log_value(e),
                exc_info=True,
            )
            abort(400, "Failed to update package metadata")

    @flask_app.route("/api/packages/<pkg_id>", methods=["DELETE"])
    def delete_package(pkg_id):
        try:
            cm.delete_package(pkg_id)
            return jsonify({"status": "deleted"}), 200
        except ValueError:
            abort(400, "Failed to delete package")
        except Exception as e:
            logging.error(
                "Failed to delete package %s: %s",
                sanitize_log_value(pkg_id),
                sanitize_log_value(e),
                exc_info=True,
            )
            abort(500, "Internal error deleting package")

    @flask_app.route("/api/generate_auth_hash", methods=["POST"])
    def generate_auth_hash():
        data = request.get_json() or {}
        username = data.get("username")
        password = data.get("password")
        if (
            not username
            or not password
            or not isinstance(username, str)
            or not isinstance(password, str)
        ):
            abort(400, "Username and password are required and must be strings")

        import bcrypt

        hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())
        return (
            jsonify({"hashed_user_string": f"{username}:{hashed.decode('utf-8')}"}),
            200,
        )
