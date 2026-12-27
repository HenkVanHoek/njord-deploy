# tests/mcp_server/test_component_tools.py
"""Unit tests for MCP catalog discovery, validation, and component draft tools."""

from __future__ import annotations

from mcp_server.deploy_tools import collect_password_var_ids
from mcp_server.policy import (
    E_ALREADY_EXISTS,
    E_INVALID_INPUT,
    E_NOT_FOUND,
    E_SOVEREIGNTY_BLOCKED,
    E_VALIDATION_FAILED,
    E_WRITE_DISABLED,
)
from mcp_server.tools import _extract_header_fields, _extract_host_port
from tests.mcp_server.conftest import GRAFANA_TEMPLATE, make_toolset


def test_helper_functions() -> None:
    assert _extract_host_port("8080:80/tcp") == "8080"
    assert _extract_host_port("127.0.0.1:9090:90") == "9090"
    assert _extract_host_port("80") is None
    assert collect_password_var_ids(
        [
            {
                "required_variables": [
                    {"type": "password"},
                    {"id": "PW", "type": "password"},
                ]
            }
        ]
    ) == {"PW"}
    headers = _extract_header_fields('\n# status: "tested"\n# no_colon\nservices:\n')
    assert headers == {"status": "tested"}
    assert _extract_header_fields('# status: "beta"\n') == {"status": "beta"}


def test_toolset_lists_7_tools_and_unknown_dispatch(mcp_env: dict) -> None:
    ts = make_toolset(mcp_env)
    assert len(ts.list_tools()) == 7
    res = ts.dispatch_tool("nonexistent_tool", {})
    assert res["ok"] is False
    assert res["error"]["code"] == E_NOT_FOUND


def test_list_components_filters(mcp_env: dict) -> None:
    ts = make_toolset(mcp_env)

    res = ts.dispatch_tool("njord_list_components", {})
    ids = {c["id"] for c in res["data"]["components"]}
    assert "grafana" in ids and "hw-only" not in ids

    res_inc = ts.dispatch_tool(
        "njord_list_components",
        {"include_untestable": True, "group": "iot", "query": "usb"},
    )
    assert res_inc["data"]["count"] == 1
    assert res_inc["data"]["components"][0]["untestable_reason"] == "USB required."
    assert (
        ts.dispatch_tool("njord_list_components", {"query": "zzz_no_match"})["data"][
            "count"
        ]
        == 0
    )

    res_pod = ts.dispatch_tool(
        "njord_list_components", {"engine": "podman", "target_mode": "lxc"}
    )
    assert "grafana-conflict" not in {c["id"] for c in res_pod["data"]["components"]}

    res_lxc = ts.dispatch_tool(
        "njord_list_components", {"engine": "docker", "target_mode": "lxc"}
    )
    assert "grafana-conflict" not in {c["id"] for c in res_lxc["data"]["components"]}

    assert (
        ts.dispatch_tool("njord_list_components", {"engine": "lxc"})["error"]["code"]
        == E_INVALID_INPUT
    )
    assert (
        ts.dispatch_tool("njord_list_components", {"target_mode": "bare"})["error"][
            "code"
        ]
        == E_INVALID_INPUT
    )


def test_get_component_masks_password_defaults(mcp_env: dict) -> None:
    ts = make_toolset(mcp_env)
    assert (
        ts.dispatch_tool("njord_get_component", {})["error"]["code"] == E_INVALID_INPUT
    )
    assert (
        ts.dispatch_tool("njord_get_component", {"component_id": "nope"})["error"][
            "code"
        ]
        == E_NOT_FOUND
    )

    res = ts.dispatch_tool("njord_get_component", {"component_id": "grafana"})
    assert res["ok"] is True
    assert res["data"]["template_headers"]["status"] == "tested"
    pw_vars = [v for v in res["data"]["variables"] if v["id"] == "GF_ADMIN_PASS"]
    assert pw_vars[0]["default"] == "<set-via-env-file>"


def test_validate_component_catalog_and_inline(mcp_env: dict) -> None:
    ts = make_toolset(mcp_env, allow_component_write=False)

    assert (
        ts.dispatch_tool("njord_validate_component", {})["error"]["code"]
        == E_INVALID_INPUT
    )
    assert (
        ts.dispatch_tool("njord_validate_component", {"component_id": "missing"})[
            "error"
        ]["code"]
        == E_NOT_FOUND
    )
    val_ok = ts.dispatch_tool("njord_validate_component", {"component_id": "grafana"})
    assert val_ok["ok"] is True and val_ok["data"]["valid"] is True

    sov_bad = ts.dispatch_tool(
        "njord_validate_component",
        {
            "component_id": "papermark",
            "metadata": {
                "name": "Papermark",
                "group": "monitoring",
                "description": "Cloud tethered",
                "has_configuration": False,
            },
            "docker_compose": GRAFANA_TEMPLATE,
            "variables": [],
        },
    )
    assert sov_bad["error"]["code"] == E_SOVEREIGNTY_BLOCKED


def test_create_component_draft_fail_closed_and_write(mcp_env: dict) -> None:
    ts_ro = make_toolset(mcp_env, allow_component_write=False)
    assert (
        ts_ro.dispatch_tool("njord_create_component_draft", {})["error"]["code"]
        == E_WRITE_DISABLED
    )

    ts = make_toolset(mcp_env, allow_component_write=True)
    assert (
        ts.dispatch_tool("njord_create_component_draft", {"component_id": "x"})[
            "error"
        ]["code"]
        == E_INVALID_INPUT
    )

    draft_args = {
        "component_id": "new-app",
        "metadata": {
            "name": "New App",
            "group": "monitoring",
            "description": "Fresh component",
            "image_name": "ghcr.io/example/new-app",
            "component_version": "1.0.0",
            "has_configuration": True,
            "has_ui": True,
            "ui_port_variable": "NEW_PORT",
            "protocol": "http",
        },
        "docker_compose": GRAFANA_TEMPLATE.replace("grafana", "new-app").replace(
            "GRAFANA_PORT", "NEW_PORT"
        ),
        "variables": [
            {
                "id": "NEW_PORT",
                "type": "port",
                "default": "8090",
                "description": "Web port",
            }
        ],
        "config_templates": {"starter.conf": "mode=local\n"},
    }

    assert (
        ts.dispatch_tool(
            "njord_create_component_draft", dict(draft_args, component_id="papermark")
        )["error"]["code"]
        == E_SOVEREIGNTY_BLOCKED
    )
    assert (
        ts.dispatch_tool(
            "njord_create_component_draft",
            dict(draft_args, docker_compose="services:\n  a:\n    image: alpine\n"),
        )["error"]["code"]
        == E_VALIDATION_FAILED
    )

    created = ts.dispatch_tool("njord_create_component_draft", draft_args)
    assert created["ok"] is True and created["data"]["created"] is True
    assert (
        mcp_env["tmp_path"]
        / "templates"
        / "new-app"
        / "template-config"
        / "starter.conf"
    ).exists()

    assert (
        ts.dispatch_tool("njord_create_component_draft", draft_args)["error"]["code"]
        == E_ALREADY_EXISTS
    )

    no_cfg = dict(draft_args, overwrite=True)
    no_cfg.pop("config_templates")
    updated = ts.dispatch_tool("njord_create_component_draft", no_cfg)
    assert updated["ok"] is True and updated["data"]["created"] is False
