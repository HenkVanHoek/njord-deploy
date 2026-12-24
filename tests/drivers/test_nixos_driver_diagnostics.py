# tests/drivers/test_nixos_driver_diagnostics.py
"""Unit tests for NixOS service activation verification, links, and diagnostics."""

import json
from pathlib import Path

from drivers import NixOSTargetDriver
from drivers.nixos_schema import NixSchemaValidator
from drivers.nixos_upstream_sync import build_catalog_db
from managers.component_reader import ComponentReader
from managers.deployment_manager import DeploymentManager
from tests.drivers._nixos_test_helpers import (
    make_mock_ssh,
    make_reader,
    make_verify_env,
)


def test_verify_activated_services_self_heal_recovery(tmp_path: Path):
    """Verify podman.socket restart self-heals transiently inactive systemd units."""
    reader, validator = make_verify_env(tmp_path)
    calls = {"is_active": 0}
    ssh_heal = make_mock_ssh()

    def _exec_heal(command, log_callback, check_exit_code=True):
        if "systemctl is-active" in command:
            calls["is_active"] += 1
            return (3, "inactive") if calls["is_active"] == 1 else (0, "active")
        return (0, "ok")

    ssh_heal.execute_command.side_effect = _exec_heal
    logs_heal: list[str] = []
    ok_heal = NixOSTargetDriver(
        component_reader=reader,
        schema_validator=validator,
        ssh_factory=lambda **kw: ssh_heal,
    ).deploy(
        {"ip": "10.0.0.50"},
        [{"id": "vaultwarden"}, {"id": "nixsvc:onlyoffice"}],
        {},
        logs_heal.append,
        test_only=True,
    )
    assert ok_heal is True
    heal_cmds = [c.args[0] for c in ssh_heal.execute_command.call_args_list]
    assert any("systemctl restart podman.socket" in c for c in heal_cmds)
    assert any("onlyoffice-docservice.service" in c for c in heal_cmds)


def test_verify_activated_services_failure_aborts_and_reports(tmp_path: Path):
    """Verify persistent inactive units abort before switch and fail after switch."""
    reader, validator = make_verify_env(tmp_path)

    ssh_test_unhealthy = make_mock_ssh(
        cmd_results={"systemctl is-active": (3, "failed")}
    )
    logs_test_fail: list[str] = []
    ok_test_fail = NixOSTargetDriver(
        component_reader=reader,
        schema_validator=validator,
        ssh_factory=lambda **kw: ssh_test_unhealthy,
    ).deploy(
        {"ip": "10.0.0.50"},
        [{"id": "vaultwarden"}],
        {},
        logs_test_fail.append,
        test_only=False,
    )
    assert ok_test_fail is False
    assert any("Aborting before 'nixos-rebuild switch'" in m for m in logs_test_fail)

    switch_calls = {"is_active": 0}
    ssh_switch_unhealthy = make_mock_ssh()

    def _exec_switch_unhealthy(command, log_callback, check_exit_code=True):
        if "systemctl is-active" in command:
            switch_calls["is_active"] += 1
            return (0, "active") if switch_calls["is_active"] == 1 else (3, "failed")
        return (0, "ok")

    ssh_switch_unhealthy.execute_command.side_effect = _exec_switch_unhealthy
    logs_sw_fail: list[str] = []
    ok_sw_fail = NixOSTargetDriver(
        component_reader=reader,
        schema_validator=validator,
        ssh_factory=lambda **kw: ssh_switch_unhealthy,
    ).deploy(
        {"ip": "10.0.0.50"},
        [{"id": "vaultwarden"}],
        {},
        logs_sw_fail.append,
        test_only=False,
    )
    assert ok_sw_fail is False
    assert any("failed to reach active state" in m for m in logs_sw_fail)


def test_nixos_service_links_population(tmp_path: Path):
    """Verify NixOS service link resolution from metadata, defaults, and literals."""
    meta_file = tmp_path / "components_metadata.json"
    meta_file.write_text(
        json.dumps(
            {
                "components": {
                    "portainer": {
                        "name": "Portainer",
                        "protocol": "https",
                        "ui_port_variable": "PORTAINER_WEB_PORT",
                    },
                    "homarr": {
                        "name": "Homarr",
                        "protocol": "http",
                        "ui_port_variable": "HOMARR_WEB_PORT",
                    },
                    "literal": {"name": "Literal", "ui_port_variable": "8123"},
                    "noport": {"name": "NoPort"},
                }
            }
        ),
        encoding="utf-8",
    )
    tpl_dir = tmp_path / "templates"
    (tpl_dir / "homarr" / "template-config").mkdir(parents=True)
    (tpl_dir / "homarr" / "template-config" / "variables.json").write_text(
        json.dumps({"variables": [{"id": "HOMARR_WEB_PORT", "default": "7575"}]}),
        encoding="utf-8",
    )
    reader = ComponentReader(metadata_path=meta_file, templates_path=tpl_dir)
    dm = DeploymentManager(component_manager=reader)
    dm.tasks["t_links"] = {"status": "completed", "logs": [], "service_links": []}
    dm._populate_nixos_service_links(
        task_id="t_links",
        host_ip="192.168.178.166",
        selected_components_data=[
            "invalid-item",
            {"id": "nixpkg:htop"},
            {"id": "nixsvc:onlyoffice", "name": "OnlyOffice"},
            {"id": "nixsvc:onlyoffice", "name": "OnlyOfficeDup"},
            {"id": "nixsvc:unknown"},
            {"id": "portainer", "name": "Portainer"},
            {"id": "portainer", "name": "PortainerDup"},
            {"id": "homarr"},
            {"id": "literal"},
            {"id": "noport"},
        ],
        global_vars={"PORTAINER_WEB_PORT": "9443"},
    )
    urls = [entry["url"] for entry in dm.tasks["t_links"]["service_links"]]
    assert urls == [
        "http://192.168.178.166:80",
        "https://192.168.178.166:9443",
        "http://192.168.178.166:7575",
        "http://192.168.178.166:8123",
    ]


def test_driver_logs_warnings_and_failed_systemd_diagnostics(tmp_path: Path):
    """Verify hardware warnings and failed systemd unit journalctl diagnostics."""
    db_path = tmp_path / "diag_catalog.db"
    build_catalog_db(
        options_data={
            "services.hwtool.enable": {
                "type": "boolean",
                "declarations": ["nixos/modules/services/hardware/hwtool.nix"],
            },
        },
        packages_data=None,
        db_path=db_path,
    )
    reader = make_reader(tmp_path)
    ssh_diag = make_mock_ssh(
        cmd_results={
            "nixos-rebuild test": (1, "failed"),
            "systemctl --failed": (0, "hwtool.service loaded failed failed hwtool"),
        }
    )
    logs: list[str] = []
    ok = NixOSTargetDriver(
        component_reader=reader,
        schema_validator=NixSchemaValidator(db_path=db_path),
        ssh_factory=lambda **kw: ssh_diag,
    ).deploy({"ip": "10.0.0.50"}, [{"id": "nixsvc:hwtool"}], {}, logs.append)
    assert ok is False
    assert any(m.startswith("WARNING:") and "hardware/devices" in m for m in logs)
    assert any("DIAGNOSTIC: Failed systemd units" in m for m in logs)
    cmds = [c.args[0] for c in ssh_diag.execute_command.call_args_list]
    assert any("journalctl -u hwtool.service" in c for c in cmds)


def test_driver_warns_on_nixos_channel_series_mismatch(tmp_path: Path):
    """Verify host NixOS series vs catalog channel mismatch logs a clear warning."""
    db_path = tmp_path / "channel_catalog.db"
    build_catalog_db(
        options_data={"services.nginx.enable": {"type": "boolean"}},
        packages_data=None,
        db_path=db_path,
        channel="nixos-25.11",
    )
    reader = make_reader(tmp_path)
    ssh_mismatch = make_mock_ssh(
        cmd_results={
            "cat /run/current-system/nixos-version": (
                0,
                "25.05.813814.ac62194c3917 (Warbler)",
            ),
        }
    )
    logs: list[str] = []
    ok = NixOSTargetDriver(
        component_reader=reader,
        schema_validator=NixSchemaValidator(db_path=db_path),
        ssh_factory=lambda **kw: ssh_mismatch,
    ).deploy(
        {"ip": "10.0.0.50"},
        [{"id": "nixsvc:nginx"}],
        {},
        logs.append,
        test_only=True,
    )
    assert ok is True
    assert any(
        "WARNING: Target host runs NixOS 25.05" in m and "nixos-25.11" in m
        for m in logs
    )

    ssh_probe_fail = make_mock_ssh(
        cmd_results={"cat /run/current-system/nixos-version": (1, "")}
    )
    logs_fail: list[str] = []
    ok_fail = NixOSTargetDriver(
        component_reader=reader,
        schema_validator=NixSchemaValidator(db_path=db_path),
        ssh_factory=lambda **kw: ssh_probe_fail,
    ).deploy(
        {"ip": "10.0.0.50"},
        [{"id": "nixsvc:nginx"}],
        {},
        logs_fail.append,
        test_only=True,
    )
    assert ok_fail is True
    assert not any("WARNING: Target host runs NixOS" in m for m in logs_fail)
