# src/editor_app/routes/auth_routes.py
"""Authentication middleware, setup/login/logout, and i18n routes for Editor."""

from flask import Flask, jsonify, redirect, render_template, request, session, url_for

from .context import EditorAppContext

PUBLIC_ROUTES = {
    "/login",
    "/api/login",
    "/logout",
    "/api/logout",
    "/setup",
    "/api/setup",
    "/api/v1/set-language",
    "/set-language",
}


def _is_public_path(path: str) -> bool:
    """Return True if path is exempted from authentication."""
    return (
        path.startswith("/static/")
        or path in PUBLIC_ROUTES
        or path.startswith("/api/v1/set-language")
        or path.startswith("/set-language")
    )


def _handle_enforce_auth(flask_app: Flask, ctx: EditorAppContext):
    """Global before_request filter enforcing session or API-key auth."""
    mod = ctx.app_mod
    if _is_public_path(request.path):
        return None
    if flask_app.config.get("AUTH_ENABLED") is False or not mod.is_auth_enabled():
        return None

    if not mod.is_admin_configured():
        if mod.is_api_request():
            return (
                jsonify(
                    {
                        "error": "Setup required",
                        "setup_required": True,
                        "message": (
                            "NjordDeploy initial administrator setup is required."
                        ),
                    }
                ),
                401,
            )
        return redirect(url_for("setup_wizard"))

    if session.get("logged_in") and session.get("user"):
        return None

    token = mod.extract_api_key_from_request(request)
    if token and mod.verify_api_key(token):
        return None

    if mod.is_api_request():
        return (
            jsonify(
                {
                    "error": "Unauthorized",
                    "message": (
                        "Authentication required. Provide a valid session or "
                        "API key via X-Njord-API-Key header."
                    ),
                }
            ),
            401,
        )

    next_url = request.full_path if request.method == "GET" else "/"
    return redirect(url_for("login_page", next=next_url))


def _handle_set_language(ctx: EditorAppContext, lang_code: str):
    """Set active session language and persist locale cookie."""
    mod = ctx.app_mod
    clean_code = lang_code.strip().lower()
    if clean_code not in mod.SUPPORTED_LOCALES:
        return jsonify({"error": f"Unsupported language: {clean_code}"}), 400

    selected_locale = "nl" if clean_code == "nl" else "en"
    session["lang"] = selected_locale

    target = request.args.get("next") or request.referrer or "/"
    safe_target = mod.get_safe_redirect_target(target, request.host_url) or "/"
    is_browser_nav = not request.path.startswith("/api/")
    if is_browser_nav and (request.method == "GET" or not mod.is_api_request()):
        resp = redirect(safe_target)
    else:
        resp = jsonify({"status": "success", "language": selected_locale})

    resp.set_cookie(
        "njord_lang",
        selected_locale,
        max_age=365 * 86400,
        samesite="Lax",
        httponly=True,
    )
    return resp


def _handle_process_setup(ctx: EditorAppContext):
    """Create the initial administrator credentials and log the user in."""
    mod = ctx.app_mod
    if mod.is_admin_configured():
        return (
            jsonify(
                {
                    "error": "Setup already completed",
                    "message": "NjordDeploy administrator is already configured.",
                }
            ),
            403,
        )

    data = request.get_json(silent=True) or request.form.to_dict() or {}
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    confirm_password = str(data.get("confirm_password", ""))

    valid_user, user_err = mod.validate_username(username)
    if not valid_user:
        return jsonify({"error": user_err or "Invalid username"}), 400

    valid_pass, pass_err = mod.validate_password_strength(password)
    if not valid_pass:
        return jsonify({"error": pass_err or "Weak password"}), 400

    if confirm_password and password != confirm_password:
        return jsonify({"error": "Passwords do not match."}), 400

    pw_hash = mod.hash_password(password)
    auth_data = mod.save_auth_config(username=username, password_hash=pw_hash)
    session.clear()
    session["user"] = username
    session["logged_in"] = True

    return (
        jsonify(
            {
                "status": "success",
                "message": "Administrator account configured successfully.",
                "api_key": auth_data.get("api_key"),
                "redirect": "/",
            }
        ),
        200,
    )


def _handle_process_login(ctx: EditorAppContext):
    """Authenticate an administrator with rate-limit protection."""
    mod = ctx.app_mod
    client_ip = mod.get_client_ip(request)
    is_limited, retry_after = mod.GLOBAL_RATE_LIMITER.is_rate_limited(client_ip)
    if is_limited:
        return (
            jsonify(
                {
                    "error": (
                        "Too many failed login attempts. "
                        f"Please try again in {retry_after} seconds."
                    ),
                    "retry_after": retry_after,
                }
            ),
            429,
        )

    data = request.get_json(silent=True) or request.form.to_dict() or {}
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    if not username or not password:
        return jsonify({"error": "Username and password are required."}), 400

    if not mod.verify_credentials(username, password):
        mod.GLOBAL_RATE_LIMITER.record_failure(client_ip)
        return jsonify({"error": "Invalid username or password."}), 401

    mod.GLOBAL_RATE_LIMITER.record_success(client_ip)
    session.clear()
    session["user"] = username
    session["logged_in"] = True
    return (
        jsonify(
            {
                "status": "authenticated",
                "user": username,
                "redirect": request.args.get("next") or "/",
            }
        ),
        200,
    )


def register_auth_routes(flask_app: Flask, ctx: EditorAppContext) -> None:
    """Register authentication filter, setup/login/logout, and language routes."""
    mod = ctx.app_mod

    @flask_app.before_request
    def enforce_authentication():
        return _handle_enforce_auth(flask_app, ctx)

    @flask_app.route("/api/v1/set-language/<lang_code>", methods=["POST", "GET"])
    @flask_app.route("/set-language/<lang_code>", methods=["POST", "GET"])
    def set_language(lang_code: str):
        return _handle_set_language(ctx, lang_code)

    @flask_app.route("/setup", methods=["GET"])
    def setup_wizard():
        if mod.is_admin_configured():
            if session.get("logged_in"):
                return redirect(url_for("index"))
            return redirect(url_for("login_page"))
        return render_template("setup.html")

    @flask_app.route("/setup", methods=["POST"])
    @flask_app.route("/api/setup", methods=["POST"])
    def process_setup():
        return _handle_process_setup(ctx)

    @flask_app.route("/login", methods=["GET"])
    def login_page():
        if not mod.is_admin_configured() and mod.is_auth_enabled():
            return redirect(url_for("setup_wizard"))
        if session.get("logged_in") and session.get("user"):
            safe_target = mod.get_safe_redirect_target(
                request.args.get("next"), default_target=url_for("index")
            )
            return redirect(safe_target)
        return render_template("login.html")

    @flask_app.route("/login", methods=["POST"])
    @flask_app.route("/api/login", methods=["POST"])
    def process_login():
        return _handle_process_login(ctx)

    @flask_app.route("/logout", methods=["GET", "POST"])
    @flask_app.route("/api/logout", methods=["POST"])
    def logout():
        session.clear()
        if mod.is_api_request():
            return jsonify({"status": "logged_out"}), 200
        return redirect(url_for("login_page"))

    @flask_app.route("/api/auth/status", methods=["GET"])
    def auth_status():
        return (
            jsonify(
                {
                    "authenticated": bool(
                        session.get("logged_in") and session.get("user")
                    ),
                    "user": session.get("user"),
                    "auth_enabled": mod.is_auth_enabled(),
                    "admin_configured": mod.is_admin_configured(),
                }
            ),
            200,
        )
