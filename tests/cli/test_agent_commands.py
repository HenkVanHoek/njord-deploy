# tests/cli/test_agent_commands.py
"""Unit tests for agent-friendly CLI dry-run, JSON output, and component validation."""

from __future__ import annotations

import io
import json
from contextlib import redirect_stdout
from unittest.mock import MagicMock, patch

from cli.agent_commands import plan_cli_deployment, validate_component_cli
from cli.runner import main

VALID_TPL = (
    '# status: "tested"\n'
    '# last_tested_version: "1.0"\n'
    '# platform_notes: "Docker"\n'
    '# breaking_changes: "None"\n'
    "services:\n"
    "  app:\n"
    "    image: alpine:latest\n"
    "    container_name: njorddeploy-app\n"
    "    networks:\n"
    "      - njorddeploy_net\n"
    "networks:\n"
    "  njorddeploy_net:\n"
    "    external: true\n"
)


def _mock_cm():
    cm = MagicMock()
    comp = {
        "id": "demo",
        "name": "Demo",
        "group": "utilities",
        "description": "Demo app",
        "has_configuration": False,
        "required_variables": [],
    }
    cm.get_all_components.return_value = [comp]
    cm.get_component_details.side_effect = lambda cid: comp if cid == "demo" else None
    cm.get_component_template_content.return_value = VALID_TPL
    return cm


def test_plan_cli_deployment_cases() -> None:
    cm = _mock_cm()

    assert plan_cli_deployment(cm, {})["error"]["code"] == "E_INVALID_INPUT"
    assert (
        plan_cli_deployment(cm, {"target": {"ip": "10.0.0.1"}})["error"]["code"]
        == "E_INVALID_INPUT"
    )
    assert (
        plan_cli_deployment(
            cm,
            {
                "devices": [{"ip": "10.0.0.1"}],
                "components": ["demo"],
                "engine": "invalid",
            },
        )["error"]["code"]
        == "E_INVALID_INPUT"
    )
    assert (
        plan_cli_deployment(
            cm, {"target": {"ip": "10.0.0.1"}, "components": ["unknown"]}
        )["error"]["code"]
        == "E_NOT_FOUND"
    )

    ok = plan_cli_deployment(
        cm, {"target": {"ip": "10.0.0.1"}, "components": ["demo"], "engine": "docker"}
    )
    assert ok["ok"] is True
    assert ok["mode"] == "dry_run"
    assert ok["render_summary"]["demo"]["ok"] is True

    # Render failure
    cm.get_component_template_content.return_value = "{% if broken"
    fail = plan_cli_deployment(
        cm, {"target": {"ip": "10.0.0.1"}, "components": ["demo"], "engine": "docker"}
    )
    assert fail["ok"] is False
    assert fail["error"]["code"] == "E_VALIDATION_FAILED"


def test_validate_component_cli_cases() -> None:
    cm = _mock_cm()
    assert validate_component_cli(cm, "missing")["error"]["code"] == "E_NOT_FOUND"

    ok = validate_component_cli(cm, "demo")
    assert ok["ok"] is True and ok["error"] is None

    # Failing validation
    cm.get_component_template_content.return_value = "services:\n  a:\n    image: x\n"
    bad = validate_component_cli(cm, "demo")
    assert bad["ok"] is False
    assert bad["error"]["code"] == "E_VALIDATION_FAILED"

    # Sovereignty blocker
    cm.get_component_template_content.return_value = (
        VALID_TPL + "\n# https://upstash.io\n"
    )
    sov = validate_component_cli(cm, "demo")
    assert sov["ok"] is False
    assert sov["error"]["code"] == "E_SOVEREIGNTY_BLOCKED"


@patch("cli.runner.NjordCliRunner")
def test_cli_main_dry_run_json_and_validate(mock_runner_cls) -> None:
    mock_runner = MagicMock()
    mock_runner.component_mgr = _mock_cm()
    mock_runner.deploy.return_value = True
    mock_runner_cls.return_value = mock_runner

    # --validate-component
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = main(["--validate-component", "demo", "--json"])
    assert rc == 0
    assert json.loads(buf.getvalue())["ok"] is True

    # --deploy --dry-run --json
    buf2 = io.StringIO()
    with redirect_stdout(buf2):
        rc2 = main(
            [
                "--deploy",
                "--ip",
                "10.0.0.2",
                "--components",
                "demo",
                "--dry-run",
                "--json",
            ]
        )
    assert rc2 == 0
    payload2 = json.loads(buf2.getvalue())
    assert payload2["ok"] is True
    assert payload2["mode"] == "dry_run"
    mock_runner.deploy.assert_not_called()

    # --deploy --json (non-dry-run)
    buf3 = io.StringIO()
    with redirect_stdout(buf3):
        rc3 = main(["--deploy", "--ip", "10.0.0.2", "--components", "demo", "--json"])
    assert rc3 == 0
    payload3 = json.loads(buf3.getvalue())
    assert payload3["ok"] is True
    assert payload3["mode"] == "deploy"

    # --backup without --components exercises _split_components(None)
    mock_runner.backup.return_value = {"status": "success"}
    assert main(["--backup", "--ip", "10.0.0.2"]) == 0
