# src/editor_app/routes/ai_generate_routes.py
"""AI provider discovery, status probing, and SSE/JSON component generation routes."""

import json
import logging
import os
import queue
import threading
from typing import Any

from flask import Flask, Response, abort, jsonify, request

from .context import EditorAppContext


def _check_ollama_status(ctx: EditorAppContext, provider: str, base_url: Any):
    """Probe local/custom Ollama /api/tags endpoint safely."""
    from utils.security_utils import build_safe_target_url

    raw_url = base_url or os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
    is_valid, tags_url, err = build_safe_target_url(
        base_url=raw_url,
        target_endpoint="/api/tags",
        strip_suffix="/v1",
        default_url="http://localhost:11434/v1",
    )
    if not is_valid or not tags_url:
        return (
            jsonify(
                {
                    "provider": provider,
                    "status": "offline",
                    "details": f"Invalid Ollama URL: {err}",
                }
            ),
            400 if request.method == "POST" else 200,
        )

    try:
        resp = ctx.app_mod.requests.get(tags_url, timeout=3)
        if resp.status_code == 200:
            models_data = resp.json().get("models", [])
            installed = [m.get("name") for m in models_data if m.get("name")]
            return (
                jsonify(
                    {
                        "provider": provider,
                        "status": "online",
                        "details": "Ollama is running locally.",
                        "models": installed,
                    }
                ),
                200,
            )
        return (
            jsonify(
                {
                    "provider": provider,
                    "status": "offline",
                    "details": f"Ollama returned HTTP {resp.status_code}.",
                }
            ),
            200,
        )
    except Exception:
        return (
            jsonify(
                {
                    "provider": provider,
                    "status": "offline",
                    "details": f"Could not connect to Ollama service at {tags_url}.",
                }
            ),
            200,
        )


def _handle_ai_status(ctx: EditorAppContext):
    """Check status of the requested or default AI provider."""
    from utils.ai_provider_manager import load_ai_providers_registry

    registry = load_ai_providers_registry()
    provider = None
    base_url = None
    if request.method == "POST":
        data = request.get_json() or {}
        provider = data.get("provider")
        base_url = data.get("base_url")
    if not provider:
        provider = os.getenv("AI_PROVIDER", "ollama")

    if provider == "ollama":
        return _check_ollama_status(ctx, provider, base_url)

    provider_info = registry.get(provider, {})
    var_name = provider_info.get("env_var")
    requires_key = provider_info.get("requires_api_key", True)
    if not requires_key:
        status, details = "online", f"Provider {provider} configured."
    elif not var_name:
        status, details = "offline", f"Unknown provider {provider}"
    elif bool(os.getenv(var_name)):
        status, details = "online", f"API Key configured in environment ({var_name})."
    else:
        status, details = "missing_key", f"API key not set in .env (needs {var_name})."

    return jsonify({"provider": provider, "status": status, "details": details}), 200


def _save_credentials_if_requested(
    ctx: EditorAppContext,
    save_key: bool,
    api_key: Any,
    provider: str,
    base_url: Any,
    model: Any,
) -> bool:
    """Persist validated AI credentials to .env when requested."""
    if not save_key or not any(isinstance(v, str) for v in (api_key, base_url, model)):
        return False
    try:
        ctx.app_mod.save_api_key_to_env(
            key=api_key if isinstance(api_key, str) else None,
            provider=provider,
            base_url=base_url if isinstance(base_url, str) else None,
            model=model if isinstance(model, str) else None,
            project_root=ctx.project_root,
        )
        return True
    except Exception as exc:
        logging.error(f"Failed to save credentials to .env: {exc}")
        return False


def _stream_ai_generation(
    ctx: EditorAppContext,
    generator: Any,
    params: dict[str, Any],
    existing_groups: list[str],
    existing_comp_ids: list[str],
) -> Response:
    """Run AI generation on a background thread and stream SSE progress events."""
    event_queue: queue.Queue = queue.Queue()

    def progress_cb(step_name: str, detail_text: str):
        event_queue.put({"type": "progress", "step": step_name, "detail": detail_text})

    def worker():
        try:
            res = generator.generate_component_data(
                params["repo_url"],
                params["custom_instructions"],
                existing_groups,
                custom_component_id=params["custom_component_id"],
                progress_callback=progress_cb,
                existing_component_ids=existing_comp_ids,
            )
            k_saved = _save_credentials_if_requested(
                ctx,
                params["save_key"],
                params["api_key"],
                params["provider"],
                params["base_url"],
                params["model"],
            )
            event_queue.put(
                {
                    "type": "result",
                    "status": "success",
                    "data": res,
                    "key_saved": k_saved,
                }
            )
        except Exception as ex_gen:
            logging.error(f"AI streaming generation error: {ex_gen}")
            event_queue.put({"type": "error", "error": str(ex_gen)})

    threading.Thread(target=worker, daemon=True).start()

    def sse_generator():
        while True:
            try:
                evt = event_queue.get(timeout=330.0)
                yield f"data: {json.dumps(evt)}\n\n"
                if evt.get("type") in ("result", "error"):
                    break
            except queue.Empty:
                timeout_evt = {
                    "type": "error",
                    "error": "Request timed out waiting for AI response.",
                }
                yield f"data: {json.dumps(timeout_evt)}\n\n"
                break

    return Response(
        sse_generator(),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _map_ai_generation_exception(exc: Exception):
    """Map unexpected AI provider errors to appropriate HTTP status codes."""
    logging.error(f"Failed to generate component via AI: {exc}", exc_info=True)
    lower = str(exc).lower()
    if "timeout" in lower:
        return (
            jsonify(
                {
                    "error": "AI API Timeout",
                    "details": (
                        "The connection to the AI API timed out. "
                        "Please try again later."
                    ),
                }
            ),
            504,
        )
    if any(
        needle in lower
        for needle in (
            "connection refused",
            "could not connect",
            "apiconnectionerror",
            "connection error",
        )
    ):
        return (
            jsonify(
                {
                    "error": "AI Connection Error",
                    "details": "Failed to connect to the configured AI API provider.",
                }
            ),
            502,
        )
    if "api error" in lower or "openai" in lower:
        return (
            jsonify(
                {
                    "error": "AI API Error",
                    "details": "The AI API provider returned an error response.",
                }
            ),
            502,
        )
    return (
        jsonify(
            {
                "error": "AI Generation Failed",
                "details": "An unexpected error occurred during AI generation.",
            }
        ),
        500,
    )


def _parse_ai_generate_params(data: dict[str, Any]):
    """Validate and normalize request parameters for /api/ai/generate."""
    repo_url = data.get("repo_url")
    if not repo_url or not isinstance(repo_url, str):
        abort(400, "A valid Git repository URL is required")

    api_key = data.get("api_key")
    provider = data.get("provider") or (
        "gemini" if api_key else os.getenv("AI_PROVIDER", "ollama")
    )
    base_url = data.get("base_url")
    if base_url:
        from utils.security_utils import validate_and_sanitize_url

        is_valid_base, clean_base, base_err = validate_and_sanitize_url(base_url)
        if not is_valid_base:
            return None, (jsonify({"error": f"Invalid base_url: {base_err}"}), 400)
        base_url = clean_base

    custom_id = data.get("component_id")
    if isinstance(custom_id, str):
        custom_id = custom_id.strip() or None
    if isinstance(api_key, str):
        api_key = api_key.strip()

    return (
        {
            "repo_url": repo_url,
            "custom_instructions": data.get("custom_instructions"),
            "provider": provider,
            "api_key": api_key,
            "save_key": data.get("save_key", False),
            "base_url": base_url,
            "model": data.get("model"),
            "custom_component_id": custom_id,
            "is_stream": bool(data.get("stream", False)),
        },
        None,
    )


def _handle_ai_generate(ctx: EditorAppContext):
    """Orchestrate synchronous or SSE-streaming AI component generation."""
    params, err_resp = _parse_ai_generate_params(request.get_json() or {})
    if err_resp is not None or params is None:
        return err_resp

    try:
        cm = ctx.component_manager
        existing_groups = list(cm.get_njorddeploy_meta().get("group_rules", {}).keys())
        existing_comp_ids = list(cm.load_metadata().get("components", {}).keys())
        generator = ctx.app_mod.AIGenerator(
            api_key=params["api_key"],
            provider=params["provider"],
            base_url=params["base_url"],
            model=params["model"],
        )
        if params["is_stream"]:
            return _stream_ai_generation(
                ctx, generator, params, existing_groups, existing_comp_ids
            )

        result = generator.generate_component_data(
            params["repo_url"],
            params["custom_instructions"],
            existing_groups,
            custom_component_id=params["custom_component_id"],
            existing_component_ids=existing_comp_ids,
        )
        key_saved = _save_credentials_if_requested(
            ctx,
            params["save_key"],
            params["api_key"],
            params["provider"],
            params["base_url"],
            params["model"],
        )
        return (
            jsonify({"status": "success", "data": result, "key_saved": key_saved}),
            200,
        )
    except ValueError as ve:
        logging.warning(f"AI generation validation error: {ve}")
        err_msg = str(ve)
        if "API key missing for provider" in err_msg:
            msg = "API key missing for selected provider"
        elif "repository URL is required" in err_msg:
            msg = "A valid Git repository URL is required"
        elif "repository URL format" in err_msg:
            msg = "Invalid repository URL format"
        else:
            msg = "Invalid AI generation parameters"
        return jsonify({"error": msg}), 400
    except Exception as exc:
        return _map_ai_generation_exception(exc)


def register_ai_generate_routes(flask_app: Flask, ctx: EditorAppContext) -> None:
    """Register AI provider registry, status, and generation routes."""

    @flask_app.route("/api/ai/providers", methods=["GET"])
    def get_ai_providers():
        from utils.ai_provider_manager import load_ai_providers_registry

        return jsonify({"providers": load_ai_providers_registry()}), 200

    @flask_app.route("/api/ai/status", methods=["GET", "POST"])
    def ai_status():
        return _handle_ai_status(ctx)

    @flask_app.route("/api/ai/generate", methods=["POST"])
    def ai_generate_component():
        return _handle_ai_generate(ctx)
