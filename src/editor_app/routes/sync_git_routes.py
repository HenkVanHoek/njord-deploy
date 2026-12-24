# src/editor_app/routes/sync_git_routes.py
"""Git repository synchronization, diff inspection, and upload routes for Editor."""

import logging
from pathlib import Path

from flask import Flask, abort, jsonify, request

from utils.security_utils import sanitize_log_value

from .context import EditorAppContext

TEXT_DIFF_SUFFIXES = (
    ".yml",
    ".yaml",
    ".json",
    ".conf",
    ".rb",
    ".txt",
    ".sh",
    ".template",
)


def _collect_differing_files(local_dir: Path, remote_dir: Path) -> list[str]:
    """Compare files under local_dir and remote_dir and return differing rel paths."""
    differing: list[str] = []
    if not (local_dir.exists() and remote_dir.exists()):
        return differing

    files1 = {f.relative_to(local_dir) for f in local_dir.rglob("*") if f.is_file()}
    files2 = {f.relative_to(remote_dir) for f in remote_dir.rglob("*") if f.is_file()}
    for rel_path in files1.union(files2):
        f1 = local_dir / rel_path
        f2 = remote_dir / rel_path
        if not f1.exists() or not f2.exists():
            differing.append(str(rel_path))
            continue
        # noinspection PyBroadException
        try:
            if rel_path.suffix.lower() in TEXT_DIFF_SUFFIXES:
                c1 = (
                    f1.read_text(encoding="utf-8", errors="ignore")
                    .replace("\r\n", "\n")
                    .strip()
                )
                c2 = (
                    f2.read_text(encoding="utf-8", errors="ignore")
                    .replace("\r\n", "\n")
                    .strip()
                )
                if c1 != c2:
                    differing.append(str(rel_path))
            elif f1.read_bytes() != f2.read_bytes():
                differing.append(str(rel_path))
        except Exception:
            differing.append(str(rel_path))
    return differing


def _handle_sync_all(ctx: EditorAppContext):
    """Synchronize all components from remote with local-only safety check."""
    try:
        req_data = request.get_json(silent=True) or {}
        force = bool(req_data.get("force", False))
        preserve_local = bool(req_data.get("preserve_local", True))
        success = ctx.sync_manager.sync_all(force=force, preserve_local=preserve_local)
        if success:
            return (
                jsonify(
                    {
                        "status": "success",
                        "message": "Successfully synchronized all components",
                    }
                ),
                200,
            )
        return (
            jsonify(
                {
                    "status": "error",
                    "message": "Failed to synchronize all components",
                }
            ),
            500,
        )
    except ValueError as ve:
        logging.warning("sync_all rejected due to safety check: %s", ve)
        return (
            jsonify(
                {
                    "status": "error",
                    "message": (
                        "Sync aborted to prevent data loss: local-only "
                        "component(s) detected. Upload them first or use "
                        "force=True to overwrite."
                    ),
                    "local_only_warning": True,
                }
            ),
            400,
        )
    except Exception as e:
        logging.error(f"Failed to sync all components: {e}", exc_info=True)
        abort(500, "Internal error syncing all components")


def _handle_git_upload_component(ctx: EditorAppContext, comp_id: str):
    """Validate header and upload a single component to remote Git repo."""
    if not ctx.sync_manager.validate_metadata_header(comp_id):
        return (
            jsonify(
                {
                    "error": (
                        "Upload aborted: Metadata header is incomplete or malformed."
                    )
                }
            ),
            400,
        )
    try:
        success = ctx.sync_manager.upload_component(comp_id)
        if success:
            return (
                jsonify(
                    {
                        "status": "success",
                        "message": f"Successfully uploaded component {comp_id}",
                    }
                ),
                200,
            )
        return (
            jsonify(
                {
                    "status": "error",
                    "message": f"Failed to upload component {comp_id}",
                }
            ),
            500,
        )
    except Exception as e:
        logging.error(
            "Failed to upload component %s: %s",
            sanitize_log_value(comp_id),
            sanitize_log_value(e),
            exc_info=True,
        )
        return (
            jsonify({"error": "Failed to upload component due to an internal error"}),
            500,
        )


def _handle_git_upload_all(ctx: EditorAppContext):
    """Upload all local components and metadata to the remote Git repo."""
    try:
        if ctx.sync_manager.upload_all_components():
            return (
                jsonify(
                    {
                        "status": "success",
                        "message": "Successfully uploaded all components in bulk",
                    }
                ),
                200,
            )
        return (
            jsonify({"status": "error", "message": "Failed to upload all components"}),
            500,
        )
    except ValueError as ve:
        err_lower = str(ve).lower()
        if "validation failed" in err_lower or "incomplete" in err_lower:
            msg = "Metadata validation failed for one or more components"
        else:
            msg = "Failed to upload components due to a validation error"
        return jsonify({"error": msg}), 400
    except Exception as e:
        logging.error(f"Failed to upload all components: {e}", exc_info=True)
        return (
            jsonify(
                {"error": "Failed to upload all components due to an internal error"}
            ),
            500,
        )


def _handle_sync_diff(ctx: EditorAppContext, comp_id: str):
    """Build local vs remote template/metadata diff payload for comp_id."""
    try:
        local_tpl_path = (
            ctx.sync_manager.local_templates_path
            / comp_id
            / "docker-compose.template.yml"
        )
        remote_tpl_path = (
            ctx.sync_manager.cache_templates_path
            / comp_id
            / "docker-compose.template.yml"
        )
        local_template = (
            local_tpl_path.read_text(encoding="utf-8").replace("\r\n", "\n")
            if local_tpl_path.exists()
            else ""
        )
        remote_template = (
            remote_tpl_path.read_text(encoding="utf-8").replace("\r\n", "\n")
            if remote_tpl_path.exists()
            else ""
        )
        differing_files = _collect_differing_files(
            ctx.sync_manager.local_templates_path / comp_id,
            ctx.sync_manager.cache_templates_path / comp_id,
        )
        return (
            jsonify(
                {
                    "local_template": local_template,
                    "remote_template": remote_template,
                    "local_meta": ctx.sync_manager.get_local_component_meta(comp_id),
                    "remote_meta": ctx.sync_manager.get_remote_component_meta(comp_id),
                    "differing_files": differing_files,
                }
            ),
            200,
        )
    except Exception as e:
        logging.error(
            "Failed to get diff for component %s: %s",
            sanitize_log_value(comp_id),
            sanitize_log_value(e),
            exc_info=True,
        )
        abort(500, f"Internal error getting diff for {comp_id}")


def _handle_sync_status(ctx: EditorAppContext):
    """Return local vs cached remote sync status with initial seed metadata."""
    try:
        status_data = ctx.sync_manager.get_sync_status()
        from utils.resource_utils import get_last_seed_status

        status_data["initial_seed_info"] = get_last_seed_status()
        return jsonify(status_data), 200
    except Exception as e:
        logging.error(f"Failed to get sync status: {e}", exc_info=True)
        abort(500, "Internal error getting sync status")


def _handle_sync_check_updates(ctx: EditorAppContext):
    """Fetch remote with short timeout and return sync status or offline payload."""
    try:
        ctx.sync_manager.fetch_from_remote(timeout=3)
        status_data = ctx.sync_manager.get_sync_status()
        from utils.resource_utils import get_last_seed_status

        status_data["initial_seed_info"] = get_last_seed_status()
        return jsonify(status_data), 200
    except Exception as e:
        logging.error(f"Failed to check updates: {e}", exc_info=True)
        return (
            jsonify(
                {
                    "status": "error",
                    "is_offline": True,
                    "message": "Failed to check updates while offline.",
                }
            ),
            200,
        )


def _handle_sync_fetch(ctx: EditorAppContext):
    """Fetch latest templates from remote Git repository."""
    try:
        if ctx.sync_manager.fetch_from_remote():
            return (
                jsonify(
                    {
                        "status": "success",
                        "message": "Successfully fetched from remote repository",
                    }
                ),
                200,
            )
        return (
            jsonify(
                {
                    "status": "error",
                    "message": "Failed to fetch from remote repository",
                }
            ),
            500,
        )
    except Exception as e:
        logging.error(f"Failed to fetch remote components: {e}", exc_info=True)
        abort(500, "Internal error fetching from remote")


def _handle_sync_component(ctx: EditorAppContext, comp_id: str):
    """Synchronize a single component from the remote cache."""
    try:
        if ctx.sync_manager.sync_component(comp_id):
            return (
                jsonify(
                    {
                        "status": "success",
                        "message": f"Successfully synchronized component {comp_id}",
                    }
                ),
                200,
            )
        return (
            jsonify(
                {
                    "status": "error",
                    "message": f"Failed to synchronize component {comp_id}",
                }
            ),
            500,
        )
    except Exception as e:
        logging.error(
            "Failed to sync component %s: %s",
            sanitize_log_value(comp_id),
            sanitize_log_value(e),
            exc_info=True,
        )
        abort(500, f"Internal error syncing component {comp_id}")


def register_sync_git_routes(flask_app: Flask, ctx: EditorAppContext) -> None:
    """Register Git synchronization, diff, permission, and upload routes."""

    @flask_app.route("/api/sync/status", methods=["GET"])
    def sync_status():
        return _handle_sync_status(ctx)

    @flask_app.route("/api/sync/check-updates", methods=["GET", "POST"])
    def sync_check_updates():
        return _handle_sync_check_updates(ctx)

    @flask_app.route("/api/sync/fetch", methods=["POST"])
    def sync_fetch():
        return _handle_sync_fetch(ctx)

    @flask_app.route("/api/sync/component/<comp_id>", methods=["POST"])
    def sync_component_route(comp_id):
        return _handle_sync_component(ctx, comp_id)

    @flask_app.route("/api/sync/all", methods=["POST"])
    def sync_all_route():
        return _handle_sync_all(ctx)

    @flask_app.route("/api/sync/preflight", methods=["GET"])
    def sync_preflight_route():
        try:
            return jsonify(ctx.sync_manager.check_preflight_sync()), 200
        except Exception as e:
            logging.error(f"Failed to check preflight sync: {e}", exc_info=True)
            abort(500, "Internal error checking preflight sync")

    @flask_app.route("/api/git/check_permission", methods=["GET"])
    def git_check_permission():
        try:
            has_write, details = ctx.sync_manager.check_write_access_details()
            return jsonify({"has_write_access": has_write, "details": details}), 200
        except Exception as e:
            logging.error(f"Failed to check git permissions: {e}", exc_info=True)
            abort(500, "Internal error checking git permissions")

    @flask_app.route("/api/git/upload/<comp_id>", methods=["POST"])
    def git_upload_component(comp_id):
        return _handle_git_upload_component(ctx, comp_id)

    @flask_app.route("/api/git/upload_all", methods=["POST"])
    def git_upload_all_components():
        return _handle_git_upload_all(ctx)

    @flask_app.route("/api/sync/diff/<comp_id>", methods=["GET"])
    def sync_diff_route(comp_id):
        return _handle_sync_diff(ctx, comp_id)
