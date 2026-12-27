# tests/mcp_server/test_deploy_tools.py
"""Unit and security tests for MCP target inspection, planning, and deployment."""

from __future__ import annotations

import json

from mcp_server.policy import (
    E_CREDENTIAL_IN_INPUT,
    E_DEPLOY_FAILED,
    E_INVALID_INPUT,
    E_MATRIX_UNSUPPORTED,
    E_NOT_FOUND,
    E_PLAN_MISMATCH,
    E_PLAN_REQUIRED,
    E_SSH_CONNECT,
    E_VALIDATION_FAILED,
    E_WRITE_DISABLED,
)
from tests.mcp_server.conftest import make_toolset


def test_inspect_target_read_only_and_security(mcp_env: dict) -> None:
    ts = make_toolset(mcp_env)

    sec = ts.dispatch_tool(
        "njord_inspect_target", {"target_host": "10.0.0.1", "password": "secret"}
    )
    assert sec["error"]["code"] == E_CREDENTIAL_IN_INPUT
    assert (
        ts.dispatch_tool("njord_inspect_target", {})["error"]["code"] == E_INVALID_INPUT
    )

    ok = ts.dispatch_tool("njord_inspect_target", {"target_host": "10.0.0.1"})
    assert ok["ok"] is True and ok["data"]["inspection"]["status"] == "success"

    mcp_env["ssh_mock"].connect.return_value = (False, "Auth failed")
    fail = ts.dispatch_tool("njord_inspect_target", {"target_host": "10.0.0.1"})
    assert fail["error"]["code"] == E_SSH_CONNECT


def test_plan_deployment_input_and_matrix_errors(mcp_env: dict) -> None:
    ts = make_toolset(mcp_env)

    assert (
        ts.dispatch_tool("njord_plan_deployment", {"target_host": "10.0.0.1"})["error"][
            "code"
        ]
        == E_INVALID_INPUT
    )
    assert (
        ts.dispatch_tool("njord_plan_deployment", {"components": ["grafana"]})["error"][
            "code"
        ]
        == E_INVALID_INPUT
    )
    assert (
        ts.dispatch_tool(
            "njord_plan_deployment",
            {"components": ["grafana"], "target_host": "10.0.0.1", "engine": "bad"},
        )["error"]["code"]
        == E_INVALID_INPUT
    )
    assert (
        ts.dispatch_tool(
            "njord_plan_deployment",
            {
                "components": ["grafana"],
                "target_host": "10.0.0.1",
                "target_mode": "bad",
            },
        )["error"]["code"]
        == E_INVALID_INPUT
    )
    assert (
        ts.dispatch_tool(
            "njord_plan_deployment",
            {"components": ["does-not-exist"], "target_host": "10.0.0.1"},
        )["error"]["code"]
        == E_NOT_FOUND
    )
    assert (
        ts.dispatch_tool(
            "njord_plan_deployment",
            {
                "components": ["grafana"],
                "target_host": "10.0.0.1",
                "non_secret_vars": {"GF_ADMIN_PASS": "plaintext"},
            },
        )["error"]["code"]
        == E_CREDENTIAL_IN_INPUT
    )
    assert (
        ts.dispatch_tool(
            "njord_plan_deployment",
            {
                "components": ["grafana-conflict"],
                "target_host": "10.0.0.1",
                "engine": "podman",
                "target_mode": "lxc",
            },
        )["error"]["code"]
        == E_MATRIX_UNSUPPORTED
    )
    assert (
        ts.dispatch_tool(
            "njord_plan_deployment",
            {"components": ["grafana", "grafana-conflict"], "target_host": "10.0.0.1"},
        )["error"]["code"]
        == E_VALIDATION_FAILED
    )


def test_plan_deployment_render_ports_and_remote(mcp_env: dict) -> None:
    ts = make_toolset(mcp_env)

    assert (
        ts.dispatch_tool(
            "njord_plan_deployment",
            {
                "components": ["grafana"],
                "target_host": "10.0.0.1",
                "env_file": str(mcp_env["tmp_path"] / "missing.env"),
            },
        )["error"]["code"]
        == E_INVALID_INPUT
    )
    assert (
        ts.dispatch_tool(
            "njord_plan_deployment",
            {"components": ["broken-tpl"], "target_host": "10.0.0.1"},
        )["error"]["code"]
        == E_VALIDATION_FAILED
    )
    assert (
        ts.dispatch_tool(
            "njord_plan_deployment",
            {"components": ["grafana", "port-clash"], "target_host": "10.0.0.1"},
        )["error"]["code"]
        == E_VALIDATION_FAILED
    )

    mcp_env["ssh_mock"].connect.return_value = (False, "Refused")
    assert (
        ts.dispatch_tool(
            "njord_plan_deployment",
            {
                "components": ["grafana"],
                "target_host": "10.0.0.1",
                "check_remote": True,
            },
        )["error"]["code"]
        == E_SSH_CONNECT
    )

    mcp_env["ssh_mock"].connect.return_value = (True, "OK")
    env_file = mcp_env["tmp_path"] / "deploy.env"
    env_file.write_text(
        "REQ_DOMAIN=home.lan\nGF_ADMIN_PASS=SuperSecret99\n", encoding="utf-8"
    )
    plan = ts.dispatch_tool(
        "njord_plan_deployment",
        {
            "components": ["grafana"],
            "target_host": "10.0.0.1",
            "env_file": str(env_file),
            "check_remote": True,
        },
    )
    assert plan["ok"] is True
    assert plan["data"]["ready_to_deploy"] is True
    assert plan["data"]["remote_inspection"] is not None
    assert "SuperSecret99" not in json.dumps(plan)

    plan_warn = ts.dispatch_tool(
        "njord_plan_deployment",
        {"components": ["grafana", "hw-only"], "target_host": "10.0.0.1"},
    )
    assert plan_warn["ok"] is True
    assert plan_warn["data"]["ready_to_deploy"] is False
    assert any("REQ_DOMAIN" in w for w in plan_warn["warnings"])


def test_execute_deployment_fail_closed_and_success(mcp_env: dict) -> None:
    ts_ro = make_toolset(mcp_env, allow_deploy=False)
    assert (
        ts_ro.dispatch_tool("njord_execute_deployment", {"password": "bad"})["error"][
            "code"
        ]
        == E_CREDENTIAL_IN_INPUT
    )
    assert (
        ts_ro.dispatch_tool(
            "njord_execute_deployment",
            {"plan_id": "p", "plan_sha256": "s", "confirm_target_host": "10.0.0.1"},
        )["error"]["code"]
        == E_WRITE_DISABLED
    )

    ts = make_toolset(mcp_env, allow_deploy=True)
    assert (
        ts.dispatch_tool(
            "njord_execute_deployment",
            {"plan_id": "none", "plan_sha256": "s", "confirm_target_host": "10.0.0.1"},
        )["error"]["code"]
        == E_PLAN_REQUIRED
    )

    env_file = mcp_env["tmp_path"] / "run.env"
    env_file.write_text(
        "GF_ADMIN_PASS=TopSecretValue77\nREQ_DOMAIN=lan\n", encoding="utf-8"
    )
    plan = ts.dispatch_tool(
        "njord_plan_deployment",
        {
            "components": ["grafana"],
            "target_host": "10.0.0.5",
            "env_file": str(env_file),
        },
    )["data"]

    assert (
        ts.dispatch_tool(
            "njord_execute_deployment",
            {
                "plan_id": plan["plan_id"],
                "plan_sha256": plan["plan_sha256"],
                "confirm_target_host": "10.0.0.9",
            },
        )["error"]["code"]
        == E_PLAN_MISMATCH
    )

    def mock_start(task_id, tasks, **_kwargs):
        tasks[task_id]["status"] = "completed"
        tasks[task_id]["logs"].append("Using TopSecretValue77 for bootstrap")
        tasks[task_id]["service_links"] = [
            {"name": "Grafana", "url": "http://10.0.0.5:3000"}
        ]

    mcp_env["dep_mgr"].start_deployment.side_effect = mock_start
    ok = ts.dispatch_tool(
        "njord_execute_deployment",
        {
            "plan_id": plan["plan_id"],
            "plan_sha256": plan["plan_sha256"],
            "confirm_target_host": "10.0.0.5",
        },
    )
    assert ok["ok"] is True
    assert "TopSecretValue77" not in json.dumps(ok)
    assert ok["data"]["status"] == "completed"


def test_execute_deployment_failure_paths(mcp_env: dict) -> None:
    ts = make_toolset(mcp_env, allow_deploy=True)
    env_file = mcp_env["tmp_path"] / "gone.env"
    env_file.write_text("REQ_DOMAIN=lan\n", encoding="utf-8")

    # 1. Runtime deployment failure
    plan1 = ts.dispatch_tool(
        "njord_plan_deployment",
        {"components": ["grafana"], "target_host": "10.0.0.5"},
    )["data"]

    def mock_fail(task_id, tasks, **_kwargs):
        tasks[task_id]["status"] = "failed"
        tasks[task_id]["errors"].append({"type": "Deployment:Runtime"})

    mcp_env["dep_mgr"].start_deployment.side_effect = mock_fail
    assert (
        ts.dispatch_tool(
            "njord_execute_deployment",
            {
                "plan_id": plan1["plan_id"],
                "plan_sha256": plan1["plan_sha256"],
                "confirm_target_host": "10.0.0.5",
            },
        )["error"]["code"]
        == E_DEPLOY_FAILED
    )

    # 2. Preparation failure
    plan2 = ts.dispatch_tool(
        "njord_plan_deployment",
        {"components": ["grafana"], "target_host": "10.0.0.5"},
    )["data"]
    mcp_env["setup_mgr"].prepare_deployment_package.return_value = (
        False,
        ["disk full"],
    )
    assert (
        ts.dispatch_tool(
            "njord_execute_deployment",
            {
                "plan_id": plan2["plan_id"],
                "plan_sha256": plan2["plan_sha256"],
                "confirm_target_host": "10.0.0.5",
            },
        )["error"]["code"]
        == E_DEPLOY_FAILED
    )

    # 3. env_file deleted between plan and execute
    plan3 = ts.dispatch_tool(
        "njord_plan_deployment",
        {
            "components": ["grafana"],
            "target_host": "10.0.0.5",
            "env_file": str(env_file),
        },
    )["data"]
    env_file.unlink()
    assert (
        ts.dispatch_tool(
            "njord_execute_deployment",
            {
                "plan_id": plan3["plan_id"],
                "plan_sha256": plan3["plan_sha256"],
                "confirm_target_host": "10.0.0.5",
            },
        )["error"]["code"]
        == E_INVALID_INPUT
    )
