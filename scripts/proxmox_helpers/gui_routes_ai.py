# scripts/proxmox_helpers/gui_routes_ai.py
"""Proxmox GUI routes for AI failure diagnosis, provider selection, and patching."""

from __future__ import annotations

import json
import logging
import os
from typing import Any, Tuple, Union

from flask import Flask, Response, jsonify, request
from werkzeug.utils import secure_filename

from managers.component_manager import ComponentManager

logger = logging.getLogger("proxmox_gui")


def _diagnose_batch(diagnoser: Any, payload: dict[str, Any], gui_mod: Any):
    """Runs batch AI diagnosis over failed Proxmox test records."""
    records = payload.get("records")
    if not records:
        results_file = gui_mod.project_root / "tests" / "proxmox_results.json"
        if results_file.exists():
            all_res = json.loads(results_file.read_text(encoding="utf-8"))
            records = (
                [r for r in all_res if r.get("status") == "failed"]
                if isinstance(all_res, list)
                else []
            )
        else:
            records = []

    if not records:
        return (
            jsonify(
                {"success": False, "error": "No failed test records found to analyze."}
            ),
            400,
        )

    diagnosis = diagnoser.diagnose_batch_failures(failed_records=records)
    return jsonify({"success": True, "batch": True, "diagnosis": diagnosis})


def _diagnose_single(diagnoser: Any, payload: dict[str, Any], gui_mod: Any):
    """Runs single-component AI failure diagnosis with template and log context."""
    raw_record = payload.get("record")
    record = raw_record if isinstance(raw_record, dict) else {}
    raw_comp_id = payload.get("component_id") or record.get("component_id")
    if not isinstance(raw_comp_id, str) or not raw_comp_id.strip():
        return jsonify({"success": False, "error": "component_id is required"}), 400

    comp_id = secure_filename(raw_comp_id.strip())
    templates_root = (gui_mod.project_root / "component_templates").resolve()
    tmpl_dir = (templates_root / comp_id).resolve()
    if not tmpl_dir.is_relative_to(templates_root):
        return jsonify({"success": False, "error": "Invalid component ID path."}), 400

    tmpl_file = tmpl_dir / "docker-compose.template.yml"
    tmpl_content = tmpl_file.read_text(encoding="utf-8") if tmpl_file.exists() else ""

    results_file = gui_mod.project_root / "tests" / "proxmox_results.json"
    history_records = []
    if results_file.exists():
        # noinspection PyBroadException
        try:
            raw_hist = json.loads(results_file.read_text(encoding="utf-8"))
            if isinstance(raw_hist, list):
                history_records = raw_hist
        except Exception:  # nosec B110
            pass

    diagnosis = diagnoser.diagnose_single_failure(
        test_record=record
        or {
            "component_id": comp_id,
            "error_message": payload.get("error_message", ""),
        },
        template_content=tmpl_content,
        container_logs=payload.get("logs", ""),
        history_records=history_records,
    )
    return jsonify({"success": True, "batch": False, "diagnosis": diagnosis})


def register_ai_routes(app: Flask, gui_mod: Any) -> None:
    """Register AI provider management, failure diagnosis, and patch-apply routes."""

    @app.route("/api/ai/status", methods=["GET"])
    def ai_status() -> Response:
        active_provider = os.getenv("AI_PROVIDER")
        diagnoser = gui_mod.AIFailureDiagnoser(provider=active_provider)
        return jsonify(
            {
                "configured": diagnoser.is_configured(),
                "provider": diagnoser.provider,
                "model": diagnoser.engine.model,
            }
        )

    @app.route("/api/ai/providers", methods=["GET"])
    def get_ai_providers() -> Response:
        from utils.ai_provider_manager import load_ai_providers_registry

        registry = load_ai_providers_registry()
        active_provider = os.getenv("AI_PROVIDER")
        if not active_provider:
            if os.getenv("GEMINI_API_KEY"):
                active_provider = "gemini"
            elif os.getenv("HOSTYOURAI_API_KEY"):
                active_provider = "hostyourai"
            elif os.getenv("OPENAI_API_KEY"):
                active_provider = "openai"
            elif os.getenv("ANTHROPIC_API_KEY"):
                active_provider = "anthropic"
            else:
                active_provider = "ollama"

        provider_list = []
        for p_id, p_def in registry.items():
            if not isinstance(p_def, dict):
                continue
            env_var = p_def.get("env_var")
            is_configured = (
                bool(os.getenv(env_var))
                if p_def.get("requires_api_key", True) and env_var
                else True
            )
            model_name = (
                p_def.get("configured_model") or p_def.get("default_model") or "default"
            )
            provider_list.append(
                {
                    "id": p_id,
                    "name": p_def.get("name", p_id.capitalize()),
                    "model": model_name,
                    "configured": is_configured,
                    "is_active": (p_id == active_provider),
                }
            )
        return jsonify(
            {
                "success": True,
                "active_provider": active_provider,
                "providers": provider_list,
            }
        )

    @app.route("/api/ai/select-provider", methods=["POST"])
    def select_ai_provider() -> Union[Response, Tuple[Response, int]]:
        from utils.ai_provider_manager import (
            load_ai_providers_registry,
            set_env_key_value,
        )

        raw_payload = request.get_json()
        payload = raw_payload if isinstance(raw_payload, dict) else {}
        chosen_provider = payload.get("provider")
        if not isinstance(chosen_provider, str) or not chosen_provider.strip():
            return (
                jsonify({"success": False, "error": "Provider ID is required."}),
                400,
            )

        chosen_provider = chosen_provider.strip().lower()
        registry = load_ai_providers_registry()
        if chosen_provider not in registry:
            return (
                jsonify(
                    {
                        "success": False,
                        "error": f"Unknown provider '{chosen_provider}'.",
                    }
                ),
                400,
            )

        os.environ["AI_PROVIDER"] = chosen_provider
        env_path = gui_mod.project_root / ".env"
        lines: list[str] = []
        if env_path.exists():
            with open(env_path, "r", encoding="utf-8") as f:
                lines = f.readlines()
        new_lines = set_env_key_value(lines, "AI_PROVIDER", chosen_provider)
        with open(env_path, "w", encoding="utf-8") as f:
            f.writelines(new_lines)

        return jsonify(
            {
                "success": True,
                "active_provider": chosen_provider,
                "name": registry[chosen_provider].get("name", chosen_provider),
            }
        )

    @app.route("/api/ai/diagnose", methods=["POST"])
    def ai_diagnose() -> Union[Response, Tuple[Response, int]]:
        raw_payload = request.get_json()
        payload = raw_payload if isinstance(raw_payload, dict) else {}
        chosen_provider = payload.get("provider") or os.getenv("AI_PROVIDER")
        diagnoser = gui_mod.AIFailureDiagnoser(
            provider=chosen_provider, model=payload.get("model")
        )
        if not diagnoser.is_configured():
            return (
                jsonify(
                    {
                        "success": False,
                        "error": (
                            f"AI provider '{diagnoser.provider}' is not configured. "
                            "Please check your API key in .env or choose another AI."
                        ),
                    }
                ),
                400,
            )

        # noinspection PyBroadException
        try:
            if payload.get("batch", False):
                return _diagnose_batch(diagnoser, payload, gui_mod)
            return _diagnose_single(diagnoser, payload, gui_mod)
        except Exception as exc:
            logger.error(f"AI diagnosis error: {exc}", exc_info=True)
            return jsonify({"success": False, "error": "AI diagnosis failed."}), 500

    @app.route("/api/ai/apply-patch", methods=["POST"])
    def ai_apply_patch() -> Union[Response, Tuple[Response, int]]:
        raw_payload = request.get_json()
        payload = raw_payload if isinstance(raw_payload, dict) else {}
        comp_id = payload.get("component_id")
        template_content = payload.get("template_content")
        if not isinstance(comp_id, str) or not isinstance(template_content, str):
            return (
                jsonify(
                    {
                        "success": False,
                        "error": "component_id and template_content are required.",
                    }
                ),
                400,
            )
        success = gui_mod.apply_suggested_template(
            component_id=comp_id,
            new_template_content=template_content,
            project_root=gui_mod.project_root,
        )
        return jsonify({"success": success})

    @app.route("/api/ai/apply-matrix-constraint", methods=["POST"])
    def ai_apply_matrix_constraint() -> Union[Response, Tuple[Response, int]]:
        raw_payload = request.get_json()
        payload = raw_payload if isinstance(raw_payload, dict) else {}
        comp_id = payload.get("component_id")
        if not isinstance(comp_id, str) or not comp_id.strip():
            return (
                jsonify({"success": False, "error": "component_id is required."}),
                400,
            )

        try:
            component_manager = ComponentManager(
                templates_path=str(gui_mod.project_root / "component_templates"),
                metadata_file_path=str(
                    gui_mod.project_root / "config" / "components_metadata.json"
                ),
            )
            modes = payload.get("modes")
            engines = payload.get("engines")
            notes = payload.get("notes")
            success = component_manager.update_component_matrix_constraint(
                component_id=comp_id.strip(),
                modes=modes if isinstance(modes, list) else None,
                engines=engines if isinstance(engines, list) else None,
                notes=str(notes) if notes is not None else None,
            )
            return jsonify({"success": success, "component_id": comp_id})
        except Exception as exc:
            logger.error(f"Failed to apply matrix constraint: {exc}", exc_info=True)
            return (
                jsonify(
                    {"success": False, "error": "Failed to apply matrix constraint."}
                ),
                500,
            )

    @app.route("/api/ai/apply-root-mode", methods=["POST"])
    def ai_apply_root_mode() -> Union[Response, Tuple[Response, int]]:
        raw_payload = request.get_json()
        payload = raw_payload if isinstance(raw_payload, dict) else {}
        comp_id = payload.get("component_id")
        if not isinstance(comp_id, str) or not comp_id.strip():
            return (
                jsonify({"success": False, "error": "component_id is required."}),
                400,
            )

        try:
            component_manager = ComponentManager(
                templates_path=str(gui_mod.project_root / "component_templates"),
                metadata_file_path=str(
                    gui_mod.project_root / "config" / "components_metadata.json"
                ),
            )
            update_data: dict[str, Any] = {
                "requires_root": bool(payload.get("requires_root", True)),
                "podman_mode": str(payload.get("podman_mode", "rootful")),
            }
            comp_details = component_manager.get_component_details(comp_id.strip())
            if (
                comp_details
                and comp_details.get("has_ui")
                and not comp_details.get("ui_port_variable")
            ):
                for v in comp_details.get("variables", []):
                    if isinstance(v, dict) and v.get("type") == "port":
                        update_data["ui_port_variable"] = v.get("name") or v.get("id")
                        break
            component_manager.update_component_metadata(comp_id.strip(), update_data)
            return jsonify({"success": True, "component_id": comp_id})
        except Exception as exc:
            logger.error(f"Failed to apply root mode: {exc}", exc_info=True)
            return (
                jsonify({"success": False, "error": "Failed to apply root mode."}),
                500,
            )
