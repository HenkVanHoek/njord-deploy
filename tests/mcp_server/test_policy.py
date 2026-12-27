# tests/mcp_server/test_policy.py
"""Unit tests for MCP fail-closed security policy, PlanStore, and secret hygiene."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from mcp_server.policy import (
    E_PLAN_MISMATCH,
    E_PLAN_REQUIRED,
    McpSecurityPolicy,
    PlanStore,
    compute_plan_digest,
    error_response,
    load_local_env_file,
    ok_response,
)


def test_response_envelopes() -> None:
    ok = ok_response({"x": 1}, warnings=["w1"])
    assert ok == {"ok": True, "data": {"x": 1}, "warnings": ["w1"], "error": None}

    err = error_response("E_TEST", "boom", details={"k": "v"}, warnings=["w2"])
    assert err["ok"] is False
    assert err["error"]["code"] == "E_TEST"
    assert err["error"]["details"] == {"k": "v"}
    assert err["warnings"] == ["w2"]


def test_policy_from_env_defaults_fail_closed(monkeypatch) -> None:
    monkeypatch.delenv("NJORD_MCP_ALLOW_DEPLOY", raising=False)
    monkeypatch.delenv("NJORD_MCP_ALLOW_COMPONENT_WRITE", raising=False)

    pol = McpSecurityPolicy.from_env()
    assert pol.allow_deploy is False
    assert pol.allow_component_write is False

    monkeypatch.setenv("NJORD_MCP_ALLOW_DEPLOY", "true")
    monkeypatch.setenv("NJORD_MCP_ALLOW_COMPONENT_WRITE", "1")
    pol_env = McpSecurityPolicy.from_env()
    assert pol_env.allow_deploy is True
    assert pol_env.allow_component_write is True

    pol_override = McpSecurityPolicy.from_env(
        allow_deploy=False, allow_component_write=False, plan_ttl_seconds=10
    )
    assert pol_override.allow_deploy is False
    assert pol_override.allow_component_write is False
    assert pol_override.plan_ttl_seconds == 30


def test_check_no_plaintext_secrets() -> None:
    pol = McpSecurityPolicy()
    assert pol.check_no_plaintext_secrets({"target_host": "10.0.0.1"}) is None
    assert (
        pol.check_no_plaintext_secrets(
            {"password": "", "non_secret_vars": {"X": "", "TZ": "Europe/Amsterdam"}}
        )
        is None
    )

    err_top = pol.check_no_plaintext_secrets({"ssh_password": "secret-val"})
    assert err_top is not None and "ssh_password" in err_top

    err_pw_var = pol.check_no_plaintext_secrets(
        {"non_secret_vars": {"CUSTOM_KEY": "abc"}}, password_var_ids={"CUSTOM_KEY"}
    )
    assert err_pw_var is not None and "CUSTOM_KEY" in err_pw_var

    err_marker = pol.check_no_plaintext_secrets(
        {"non_secret_vars": {"DB_ADMIN_PASSWORD": "abc"}}
    )
    assert err_marker is not None and "DB_ADMIN_PASSWORD" in err_marker


def test_sanitize_output_recursive() -> None:
    pol = McpSecurityPolicy()
    raw = {
        "msg": "echo 'MySudoPass' | sudo -S ls",
        "items": ["token='InlineTok'", 42, "custom=UltraSecret123"],
    }
    clean = pol.sanitize_output(raw, extra_secrets=["UltraSecret123"])
    assert "MySudoPass" not in clean["msg"]
    assert "InlineTok" not in clean["items"][0]
    assert clean["items"][1] == 42
    assert "UltraSecret123" not in clean["items"][2]


def test_load_local_env_file(tmp_path: Path) -> None:
    missing_vars, missing_err = load_local_env_file(str(tmp_path / "nope.env"))
    assert missing_vars == {}
    assert missing_err is not None

    env_path = tmp_path / "secrets.env"
    env_path.write_text(
        '# comment\n\nNO_EQUALS\n=empty_key\nFOO=bar\nQUOTED="hello world"\n',
        encoding="utf-8",
    )
    loaded, err = load_local_env_file(str(env_path))
    assert err is None
    assert loaded == {"FOO": "bar", "QUOTED": "hello world"}


def test_plan_store_lifecycle_and_expiry() -> None:
    store = PlanStore(ttl_seconds=60)
    payload = {"target_host": "192.168.1.50", "components": ["grafana"]}
    token = store.create_plan(payload)
    assert token["plan_sha256"] == compute_plan_digest(payload)

    # Wrong digest
    consumed, err = store.consume_plan(token["plan_id"], "badhash", "192.168.1.50")
    assert consumed is None and err is not None and err[0] == E_PLAN_MISMATCH

    # Wrong host
    consumed, err = store.consume_plan(
        token["plan_id"], token["plan_sha256"], "10.0.0.99"
    )
    assert consumed is None and err is not None and err[0] == E_PLAN_MISMATCH

    # Valid consume (one-shot)
    consumed, err = store.consume_plan(
        token["plan_id"], token["plan_sha256"], "192.168.1.50"
    )
    assert err is None and consumed == payload

    # Replay fails
    consumed, err = store.consume_plan(
        token["plan_id"], token["plan_sha256"], "192.168.1.50"
    )
    assert consumed is None and err is not None and err[0] == E_PLAN_REQUIRED

    # Expired plan purged
    with patch("mcp_server.policy.time.monotonic", return_value=100.0):
        exp_token = store.create_plan(payload)
    with patch("mcp_server.policy.time.monotonic", return_value=500.0):
        consumed, err = store.consume_plan(
            exp_token["plan_id"], exp_token["plan_sha256"], "192.168.1.50"
        )
    assert consumed is None and err is not None and err[0] == E_PLAN_REQUIRED
