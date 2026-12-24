# src/configurator_app/routes/auth_routes.py
"""Authentication, first-run setup, session, and API key management routes."""

from __future__ import annotations

import logging
import time
from typing import Any

from flask import Flask, jsonify, redirect, render_template, request, session, url_for

from configurator_app.routes.context import AppContext
from utils.auth_utils import get_client_ip, hash_password, is_api_request
from utils.security_utils import get_safe_redirect_target

PUBLIC_ROUTES: frozenset[str] = frozenset(
    {
        "/health",
        "/api/health",
        "/api/v1/health",
        "/login",
        "/api/login",
        "/logout",
        "/api/logout",
        "/setup",
        "/api/setup",
        "/register",
        "/api/register",
        "/install-agent",
        "/install-agent.sh",
        "/api/agent/install",
        "/api/agent/heartbeat",
        "/api/stripe/webhook",
        "/api/billing/webhook",
        "/api/v1/billing/webhook",
        "/api/chatwoot/webhook",
        "/api/v1/chatwoot/webhook",
        "/api/first-run-status",
        "/api/v1/set-language",
    }
)


def _is_public_request(path: str) -> bool:
    """Return True when the incoming request path does not require auth."""
    return (
        path.startswith("/static/")
        or path in PUBLIC_ROUTES
        or path.startswith("/api/v1/set-language")
    )


def _sync_session_plan(ctx: AppContext) -> None:
    """Keep active session plan synchronized with the database user record."""
    # noinspection PyBroadException
    try:
        user_rec = ctx.db_mgr.get_user_by_username(session.get("user"))
        if user_rec and user_rec.get("plan"):
            session["plan"] = user_rec.get("plan")
    except Exception as ex:
        logging.debug("Session plan sync skipped: %s", ex)


def _enforce_authentication_impl(flask_app: Flask, ctx: AppContext) -> Any:
    """Global before_request filter enforcing session or API-key auth."""
    if _is_public_request(request.path):
        return None

    app_mod = ctx.app_mod
    if flask_app.config.get("AUTH_ENABLED") is False or not app_mod.is_auth_enabled():
        return None

    if not app_mod.is_admin_configured():
        if is_api_request():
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
        _sync_session_plan(ctx)
        return None

    api_token = app_mod.extract_api_key_from_request(request)
    if api_token and app_mod.verify_api_key(api_token):
        return None

    if is_api_request():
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


def _handle_process_setup(ctx: AppContext) -> Any:
    """Initialize the administrator account on first run."""
    app_mod = ctx.app_mod
    if app_mod.is_admin_configured():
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

    valid_user, user_err = app_mod.validate_username(username)
    if not valid_user:
        return jsonify({"error": user_err or "Invalid username"}), 400

    valid_pass, pass_err = app_mod.validate_password_strength(password)
    if not valid_pass:
        return jsonify({"error": pass_err or "Weak password"}), 400

    if confirm_password and password != confirm_password:
        return jsonify({"error": "Passwords do not match."}), 400

    pw_hash = hash_password(password)
    auth_data = app_mod.save_auth_config(username=username, password_hash=pw_hash)

    session.clear()
    session["user"] = username
    session["logged_in"] = True
    session["login_time"] = time.time()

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


def _handle_process_login(ctx: AppContext) -> Any:
    """Authenticate credentials with rate limiting and establish a session."""
    app_mod = ctx.app_mod
    client_ip = get_client_ip(request)
    is_limited, retry_after = app_mod.GLOBAL_RATE_LIMITER.is_rate_limited(client_ip)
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

    if not app_mod.verify_credentials(username, password):
        app_mod.GLOBAL_RATE_LIMITER.record_failure(client_ip)
        return jsonify({"error": "Invalid username or password."}), 401

    app_mod.GLOBAL_RATE_LIMITER.record_success(client_ip)
    session.clear()
    session["user"] = username
    session["logged_in"] = True
    session["login_time"] = time.time()

    next_url = request.args.get("next") or "/"
    return (
        jsonify({"status": "authenticated", "user": username, "redirect": next_url}),
        200,
    )


def _handle_regenerate_api_key(ctx: AppContext) -> Any:
    """Regenerate the REST API token for the administrator."""
    app_mod = ctx.app_mod
    if app_mod.is_auth_enabled():
        if not (session.get("logged_in") and session.get("user")):
            token = app_mod.extract_api_key_from_request(request)
            if not token or not app_mod.verify_api_key(token):
                return jsonify({"error": "Unauthorized"}), 401

    config = app_mod.load_auth_config()
    if not config:
        return jsonify({"error": "Administrator not configured."}), 400

    new_key = app_mod.generate_api_key()
    app_mod.save_auth_config(
        username=config["username"],
        password_hash=config["password_hash"],
        api_key=new_key,
    )
    return (
        jsonify(
            {
                "status": "success",
                "message": "API key successfully regenerated.",
                "api_key": new_key,
            }
        ),
        200,
    )


def _handle_change_password(ctx: AppContext) -> Any:
    """Update the administrator password after validating current credentials."""
    app_mod = ctx.app_mod
    if app_mod.is_auth_enabled():
        if not (session.get("logged_in") and session.get("user")):
            return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json(silent=True) or {}
    current_pw = str(data.get("current_password", ""))
    new_pw = str(data.get("new_password", ""))
    confirm_pw = str(data.get("confirm_password", ""))

    config = app_mod.load_auth_config()
    if not config:
        return jsonify({"error": "Administrator not configured."}), 400

    username = config["username"]
    if not app_mod.verify_credentials(username, current_pw):
        return jsonify({"error": "Current password is incorrect."}), 400

    valid_pass, pass_err = app_mod.validate_password_strength(new_pw)
    if not valid_pass:
        return jsonify({"error": pass_err or "Weak new password."}), 400

    if confirm_pw and new_pw != confirm_pw:
        return jsonify({"error": "New passwords do not match."}), 400

    new_hash = hash_password(new_pw)
    app_mod.save_auth_config(username=username, password_hash=new_hash)
    return (
        jsonify({"status": "success", "message": "Password changed successfully."}),
        200,
    )


def _handle_registration(ctx: AppContext) -> Any:
    """Register a new tenant user with a Free tier plan."""
    app_mod = ctx.app_mod
    data = request.get_json(silent=True) or request.form.to_dict() or {}
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    email = str(data.get("email", "")).strip() or None

    valid_user, user_err = app_mod.validate_username(username)
    if not valid_user:
        return jsonify({"error": user_err or "Invalid username"}), 400

    valid_pass, pass_err = app_mod.validate_password_strength(password)
    if not valid_pass:
        return jsonify({"error": pass_err or "Weak password"}), 400

    if ctx.db_mgr.get_user_by_username(username):
        return jsonify({"error": "Username already taken."}), 409

    if email and ctx.db_mgr.get_user_by_email(email):
        return jsonify({"error": "Email address already registered."}), 409

    pw_hash = hash_password(password)
    api_key = app_mod.generate_api_key()
    new_user = ctx.db_mgr.create_user(
        username=username,
        password_hash=pw_hash,
        email=email,
        role="user",
        plan="free",
        api_key=api_key,
    )

    session.clear()
    session["user"] = username
    session["user_id"] = new_user["id"]
    session["role"] = "user"
    session["plan"] = "free"
    session["logged_in"] = True
    session["login_time"] = time.time()

    return (
        jsonify(
            {
                "status": "success",
                "message": "Account created successfully.",
                "user": username,
                "plan": "free",
                "redirect": "/",
            }
        ),
        201,
    )


def register_auth_routes(flask_app: Flask, ctx: AppContext) -> None:
    """Register authentication, setup, login, and registration endpoints."""
    app_mod = ctx.app_mod

    @flask_app.before_request
    def enforce_authentication():
        return _enforce_authentication_impl(flask_app, ctx)

    @flask_app.route("/setup", methods=["GET"])
    def setup_wizard():
        if app_mod.is_admin_configured():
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
        if not app_mod.is_admin_configured() and app_mod.is_auth_enabled():
            return redirect(url_for("setup_wizard"))
        if session.get("logged_in") and session.get("user"):
            safe_target = get_safe_redirect_target(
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
        if is_api_request():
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
                    "auth_enabled": app_mod.is_auth_enabled(),
                    "admin_configured": app_mod.is_admin_configured(),
                }
            ),
            200,
        )

    @flask_app.route("/api/auth/regenerate-api-key", methods=["POST"])
    def regenerate_api_key_route():
        return _handle_regenerate_api_key(ctx)

    @flask_app.route("/api/auth/change-password", methods=["POST"])
    def change_password_route():
        return _handle_change_password(ctx)

    @flask_app.route("/register", methods=["GET"])
    def register_page():
        if session.get("logged_in") and session.get("user"):
            return redirect(url_for("index"))
        return render_template("register.html")

    @flask_app.route("/register", methods=["POST"])
    @flask_app.route("/api/register", methods=["POST"])
    def process_registration():
        return _handle_registration(ctx)
