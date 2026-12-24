# src/configurator_app/routes/saas_billing_routes.py
"""SaaS multi-tenancy server nodes, agent installer/heartbeat, and billing routes."""

from __future__ import annotations

from typing import Any

from flask import Flask, Response, jsonify, request, session

from configurator_app.routes.context import AppContext
from utils.auth_utils import get_client_ip


def _resolve_current_user_id(ctx: AppContext) -> int:
    """Resolve logged-in user's ID, defaulting to primary admin ID 1."""
    user_name = session.get("user")
    user = ctx.db_mgr.get_user_by_username(user_name) if user_name else None
    return int(user["id"]) if user else 1


def _request_base_url() -> str:
    """Build external base URL respecting reverse-proxy forwarded headers."""
    proto = request.headers.get("X-Forwarded-Proto", request.scheme)
    host = request.headers.get("X-Forwarded-Host", request.host)
    return f"{proto}://{host}".rstrip("/")


def _handle_add_user_server(ctx: AppContext) -> Any:
    """Register a new server node and return its agent installation command."""
    user_id = _resolve_current_user_id(ctx)
    can_add, err = ctx.billing_mgr.can_user_add_server(user_id)
    if not can_add:
        return jsonify({"error": err, "upgrade_required": True}), 403

    data = request.get_json(silent=True) or request.form.to_dict() or {}
    name = str(data.get("name", "")).strip() or "My Server"
    conn_type = str(data.get("connection_type", "agent"))
    ip = str(data.get("ip", "")).strip() or None

    server = ctx.agent_mgr.register_node(
        user_id=user_id, server_name=name, connection_type=conn_type, ip=ip
    )
    hub_url = request.host_url.rstrip("/")
    install_cmd = ctx.agent_mgr.generate_install_command(server["agent_token"], hub_url)
    return (
        jsonify(
            {
                "status": "success",
                "server": server,
                "install_command": install_cmd,
            }
        ),
        201,
    )


def _handle_start_checkout(ctx: AppContext) -> Any:
    """Create a Stripe Checkout Session to upgrade the active user's plan."""
    user_id = _resolve_current_user_id(ctx)
    data = request.get_json(silent=True) or {}
    interval = data.get("interval", request.args.get("interval", "monthly"))
    price_id = data.get("price_id", request.args.get("price_id"))

    base_url = _request_base_url()
    checkout_url, err = ctx.billing_mgr.create_checkout_session(
        user_id,
        f"{base_url}/?billing=success",
        f"{base_url}/?billing=cancel",
        interval=interval,
        price_id=price_id,
    )
    if err or not checkout_url:
        return jsonify({"error": err or "Could not create checkout session"}), 400
    return jsonify({"status": "success", "checkout_url": checkout_url})


def _handle_start_portal(ctx: AppContext) -> Any:
    """Create a Stripe Customer Portal redirect URL."""
    user_id = _resolve_current_user_id(ctx)
    return_url = f"{_request_base_url()}/?billing=portal_return"
    portal_url, err = ctx.billing_mgr.create_customer_portal_session(
        user_id, return_url
    )
    if err or not portal_url:
        return jsonify({"error": err or "Could not open billing portal"}), 400
    return jsonify({"status": "success", "portal_url": portal_url})


def register_saas_billing_routes(flask_app: Flask, ctx: AppContext) -> None:
    """Register server inventory, node agent, Stripe billing, and Chatwoot webhooks."""

    @flask_app.route("/api/servers", methods=["GET"])
    def list_user_servers():
        servers = ctx.db_mgr.list_servers_for_user(_resolve_current_user_id(ctx))
        return jsonify({"status": "success", "servers": servers})

    @flask_app.route("/api/servers/add", methods=["POST"])
    def add_user_server():
        return _handle_add_user_server(ctx)

    @flask_app.route("/install-agent", methods=["GET"])
    @flask_app.route("/install-agent.sh", methods=["GET"])
    @flask_app.route("/api/agent/install", methods=["GET"])
    def download_agent_installer():
        script = ctx.agent_mgr.generate_install_script(
            hub_url=request.host_url.rstrip("/"),
            agent_token=request.args.get("token", ""),
        )
        return Response(script, mimetype="text/x-shellscript")

    @flask_app.route("/api/agent/heartbeat", methods=["POST"])
    def agent_heartbeat():
        token = request.headers.get("X-Njord-Agent-Token") or request.args.get("token")
        if not token:
            return jsonify({"error": "Missing agent token"}), 401
        success, msg = ctx.agent_mgr.process_heartbeat(
            token, request.get_json(silent=True) or {}, get_client_ip(request)
        )
        if not success:
            return jsonify({"error": msg}), 401
        return jsonify({"status": "acknowledged", "message": msg})

    @flask_app.route("/api/billing/status", methods=["GET"])
    def billing_status():
        info = ctx.billing_mgr.get_user_plan_info(_resolve_current_user_id(ctx))
        return jsonify({"status": "success", "billing": info})

    @flask_app.route("/api/billing/checkout", methods=["POST"])
    def start_checkout():
        return _handle_start_checkout(ctx)

    @flask_app.route("/api/billing/portal", methods=["POST"])
    def start_portal():
        return _handle_start_portal(ctx)

    @flask_app.route("/api/v1/billing/webhook", methods=["POST"])
    @flask_app.route("/api/billing/webhook", methods=["POST"])
    @flask_app.route("/api/stripe/webhook", methods=["POST"])
    def stripe_webhook():
        success, msg = ctx.billing_mgr.handle_webhook_event(
            request.get_data(), request.headers.get("Stripe-Signature", "")
        )
        if not success:
            return jsonify({"error": msg}), 400
        return jsonify({"status": "processed", "message": msg})

    @flask_app.route("/api/v1/chatwoot/webhook", methods=["POST"])
    @flask_app.route("/api/chatwoot/webhook", methods=["POST"])
    def chatwoot_webhook():
        success, msg = ctx.chatwoot_bot_mgr.handle_webhook_event(
            request.get_data(),
            signature_header=request.headers.get("X-Chatwoot-Signature"),
        )
        if not success:
            return jsonify({"error": msg}), 400
        return jsonify({"status": "processed", "message": msg})
