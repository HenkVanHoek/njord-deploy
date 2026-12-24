# tests/drivers/test_nixos_driver.py
"""Unit tests for NixOSTargetDriver, factory, and DeploymentManager dispatch."""

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from drivers import NixOSTargetDriver, get_target_driver
from drivers.nixos_renderer import NixConfigRenderer
from managers.component_reader import ComponentReader
from managers.deployment_manager import DeploymentManager


def _make_reader(tmp_path: Path) -> ComponentReader:
    meta_file = tmp_path / "components_metadata.json"
    meta_file.write_text(
        json.dumps({"components": {"caddy": {}, "vaultwarden": {}}}),
        encoding="utf-8",
    )
    tpl_dir = tmp_path / "templates"
    vw_dir = tpl_dir / "vaultwarden"
    (vw_dir / "template-config").mkdir(parents=True)
    (vw_dir / "template-config" / "variables.json").write_text(
        json.dumps(
            {
                "variables": [
                    {"id": "VAULTWARDEN_WEB_PORT", "default": "8088"},
                    {"id": "VAULTWARDEN_ADMIN_TOKEN", "type": "password"},
                ]
            }
        ),
        encoding="utf-8",
    )
    (vw_dir / "docker-compose.template.yml").write_text(
        """
services:
  vaultwarden:
    image: vaultwarden/server:latest
    ports:
      - "{{ VAULTWARDEN_WEB_PORT }}:80"
    environment:
      - ADMIN_TOKEN_HASH={{ VAULTWARDEN_ADMIN_TOKEN }}
""",
        encoding="utf-8",
    )
    return ComponentReader(metadata_path=meta_file, templates_path=tpl_dir)


def _make_mock_ssh(
    connect_ok: bool = True,
    upload_ok: bool = True,
    cmd_results: dict | None = None,
) -> MagicMock:
    mock_ssh = MagicMock()
    mock_ssh.connect.return_value = (
        (True, "Connected") if connect_ok else (False, "Auth failed")
    )
    if callable(upload_ok):
        mock_ssh.upload_content.side_effect = upload_ok
    else:
        mock_ssh.upload_content.return_value = (
            (True, "OK") if upload_ok else (False, "SFTP write denied")
        )

    mapping = cmd_results or {}

    def _exec(command, log_callback, check_exit_code=True):
        for prefix, res in mapping.items():
            if command.startswith(prefix) or prefix in command:
                return res
        return 0, "ok"

    mock_ssh.execute_command.side_effect = _exec
    return mock_ssh


def test_factory_and_path_validation(tmp_path: Path):
    reader = _make_reader(tmp_path)
    driver = get_target_driver("nixos", component_reader=reader)
    assert isinstance(driver, NixOSTargetDriver)
    assert driver.driver_name == "nixos"

    with pytest.raises(ValueError, match="Unsupported target driver"):
        get_target_driver("windows-registry")

    with pytest.raises(ValueError, match="configuration.nix"):
        NixOSTargetDriver(
            component_reader=reader,
            managed_nix_path="/etc/nixos/configuration.nix",
        )

    with pytest.raises(ValueError, match="Unsafe secret file path"):
        NixOSTargetDriver._validate_secret_path("/etc/nixos/configuration.nix")


def test_deploy_success_secrets_and_two_phase_rebuild(tmp_path: Path):
    reader = _make_reader(tmp_path)
    mock_ssh = _make_mock_ssh()
    driver = NixOSTargetDriver(
        component_reader=reader,
        ssh_factory=lambda **kwargs: mock_ssh,
    )
    logs: list[str] = []
    ok = driver.deploy(
        device={"ip": "10.0.0.50", "username": "root"},
        selected_components_data=[{"id": "caddy"}, {"id": "vaultwarden"}],
        global_vars={"VAULTWARDEN_ADMIN_TOKEN": "top-secret-token-value"},
        log_callback=logs.append,
        test_only=False,
    )
    assert ok is True

    # Verify SFTP uploads: secret first, then /etc/nixos/njordnix-apps.nix
    upload_calls = mock_ssh.upload_content.call_args_list
    assert len(upload_calls) == 2
    secret_bytes, secret_path = upload_calls[0][0]
    nix_bytes, nix_path = upload_calls[1][0]
    assert secret_path == "/etc/njordnix/secrets/vaultwarden_ADMIN_TOKEN_HASH"
    assert secret_bytes == b"ADMIN_TOKEN_HASH=top-secret-token-value\n"
    assert nix_path == "/etc/nixos/njordnix-apps.nix"
    assert b"top-secret-token-value" not in nix_bytes
    assert b"/etc/njordnix/secrets/vaultwarden_ADMIN_TOKEN_HASH" in nix_bytes

    # Verify strict command sequence: perms -> test -> switch
    cmds = [call[0][0] for call in mock_ssh.execute_command.call_args_list]
    assert any(
        "chown root:root /etc/njordnix/secrets/vaultwarden_ADMIN_TOKEN_HASH" in c
        and "chmod 0600 /etc/njordnix/secrets/vaultwarden_ADMIN_TOKEN_HASH" in c
        for c in cmds
    )
    dry_idx = cmds.index("nixos-rebuild dry-build")
    test_idx = cmds.index("nixos-rebuild test")
    switch_idx = cmds.index("nixos-rebuild switch")
    assert dry_idx < test_idx < switch_idx
    assert all(
        "configuration.nix" not in str(c) or "Imported once" in str(c) for c in cmds
    )
    mock_ssh.close.assert_called_once()


def test_deploy_test_only_skips_switch(tmp_path: Path):
    reader = _make_reader(tmp_path)
    mock_ssh = _make_mock_ssh()
    driver = NixOSTargetDriver(
        component_reader=reader,
        ssh_factory=lambda **kwargs: mock_ssh,
    )
    logs: list[str] = []
    ok = driver.deploy(
        device={"ip": "10.0.0.50"},
        selected_components_data=[{"id": "caddy"}],
        global_vars={},
        log_callback=logs.append,
        test_only=True,
    )
    assert ok is True
    cmds = [call[0][0] for call in mock_ssh.execute_command.call_args_list]
    assert "nixos-rebuild test" in cmds
    assert "nixos-rebuild switch" not in cmds


def test_deploy_aborts_switch_when_nixos_rebuild_test_fails(tmp_path: Path):
    reader = _make_reader(tmp_path)
    mock_ssh = _make_mock_ssh(cmd_results={"nixos-rebuild test": (1, "syntax error")})
    driver = NixOSTargetDriver(
        component_reader=reader,
        ssh_factory=lambda **kwargs: mock_ssh,
    )
    logs: list[str] = []
    ok = driver.deploy(
        device={"ip": "10.0.0.50"},
        selected_components_data=[{"id": "caddy"}],
        global_vars={},
        log_callback=logs.append,
    )
    assert ok is False
    cmds = [call[0][0] for call in mock_ssh.execute_command.call_args_list]
    assert "nixos-rebuild test" in cmds
    assert "nixos-rebuild switch" not in cmds
    assert any("Aborting before 'nixos-rebuild switch'" in msg for msg in logs)
    mock_ssh.close.assert_called_once()


def test_deploy_failure_scenarios(tmp_path: Path):
    reader = _make_reader(tmp_path)

    # 1. No components selected
    driver = NixOSTargetDriver(component_reader=reader)
    logs: list[str] = []
    assert driver.deploy({"ip": "10.0.0.50"}, [], {}, logs.append) is False

    # 2. SSH connection failure
    ssh_fail = _make_mock_ssh(connect_ok=False)
    driver_conn_fail = NixOSTargetDriver(
        component_reader=reader, ssh_factory=lambda **kw: ssh_fail
    )
    assert (
        driver_conn_fail.deploy({"ip": "10.0.0.50"}, [{"id": "caddy"}], {}, logs.append)
        is False
    )

    # 3. Directory preparation failure
    ssh_dir_fail = _make_mock_ssh(cmd_results={"mkdir -p": (1, "denied")})
    assert (
        NixOSTargetDriver(
            component_reader=reader, ssh_factory=lambda **kw: ssh_dir_fail
        ).deploy({"ip": "10.0.0.50"}, [{"id": "caddy"}], {}, logs.append)
        is False
    )

    # 4. Secret SFTP upload failure
    ssh_sec_up_fail = _make_mock_ssh(upload_ok=False)
    assert (
        NixOSTargetDriver(
            component_reader=reader, ssh_factory=lambda **kw: ssh_sec_up_fail
        ).deploy(
            {"ip": "10.0.0.50"},
            [{"id": "vaultwarden"}],
            {"VAULTWARDEN_ADMIN_TOKEN": "example-secret-token"},
            logs.append,
        )
        is False
    )

    # 5. Secret chmod/chown failure
    ssh_sec_perm_fail = _make_mock_ssh(cmd_results={"chmod 0600": (1, "chmod err")})
    assert (
        NixOSTargetDriver(
            component_reader=reader, ssh_factory=lambda **kw: ssh_sec_perm_fail
        ).deploy(
            {"ip": "10.0.0.50"},
            [{"id": "vaultwarden"}],
            {"VAULTWARDEN_ADMIN_TOKEN": "example-secret-token"},
            logs.append,
        )
        is False
    )

    # 6. Nix file upload failure
    ssh_nix_up_fail = _make_mock_ssh(upload_ok=False)
    assert (
        NixOSTargetDriver(
            component_reader=reader, ssh_factory=lambda **kw: ssh_nix_up_fail
        ).deploy({"ip": "10.0.0.50"}, [{"id": "caddy"}], {}, logs.append)
        is False
    )

    # 7. Nix file chmod/chown failure
    ssh_nix_perm_fail = _make_mock_ssh(cmd_results={"chmod 0644": (1, "perm err")})
    assert (
        NixOSTargetDriver(
            component_reader=reader, ssh_factory=lambda **kw: ssh_nix_perm_fail
        ).deploy({"ip": "10.0.0.50"}, [{"id": "caddy"}], {}, logs.append)
        is False
    )

    # 8. nixos-rebuild switch failure
    ssh_switch_fail = _make_mock_ssh(cmd_results={"nixos-rebuild switch": (2, "err")})
    assert (
        NixOSTargetDriver(
            component_reader=reader, ssh_factory=lambda **kw: ssh_switch_fail
        ).deploy({"ip": "10.0.0.50"}, [{"id": "caddy"}], {}, logs.append)
        is False
    )


def test_deployment_manager_nixos_dispatch(tmp_path: Path, monkeypatch):
    reader = _make_reader(tmp_path)
    dm = DeploymentManager(component_manager=reader)
    mock_driver = MagicMock()
    mock_driver.deploy.side_effect = [True, False]
    monkeypatch.setattr(
        "drivers.target_driver.get_target_driver",
        lambda target_type, **kw: mock_driver,
    )

    tasks_ok = {"t_ok": {"status": "pending", "logs": []}}
    dm.start_deployment(
        task_id="t_ok",
        tasks=tasks_ok,
        output_path=str(tmp_path),
        devices=[{"ip": "10.0.0.51", "target_type": "nixos"}],
        selected_components_data=[{"id": "caddy"}],
        global_vars={},
    )
    assert tasks_ok["t_ok"]["status"] == "completed"

    tasks_fail = {"t_fail": {"status": "pending", "logs": []}}
    dm.start_deployment(
        task_id="t_fail",
        tasks=tasks_fail,
        output_path=str(tmp_path),
        devices=[{"ip": "10.0.0.52", "target_type": "nixos"}],
        selected_components_data=[{"id": "caddy"}],
        global_vars={},
    )
    assert tasks_fail["t_fail"]["status"] == "failed"
    assert isinstance(NixConfigRenderer(reader), NixConfigRenderer)


def test_deploy_dry_build_failure_local_warning_and_skip(tmp_path: Path):
    reader = _make_reader(tmp_path)

    # 1. dry-build failure aborts before nixos-rebuild test or switch
    ssh_dry_fail = _make_mock_ssh(
        cmd_results={"nixos-rebuild dry-build": (1, "error: undefined variable")}
    )
    fail_logs: list[str] = []
    ok_fail = NixOSTargetDriver(
        component_reader=reader,
        ssh_factory=lambda **kw: ssh_dry_fail,
    ).deploy({"ip": "10.0.0.50"}, [{"id": "caddy"}], {}, fail_logs.append)
    assert ok_fail is False
    fail_cmds = [call[0][0] for call in ssh_dry_fail.execute_command.call_args_list]
    assert "nixos-rebuild dry-build" in fail_cmds
    assert "nixos-rebuild test" not in fail_cmds
    assert "nixos-rebuild switch" not in fail_cmds
    assert any("Aborting before 'nixos-rebuild test'" in msg for msg in fail_logs)

    # 2. dry-build detecting local derivation builds logs a warning and proceeds
    ssh_local_build = _make_mock_ssh(
        cmd_results={
            "nixos-rebuild dry-build": (0, "these 2 derivations will be built:")
        }
    )
    warn_logs: list[str] = []
    ok_warn = NixOSTargetDriver(
        component_reader=reader,
        ssh_factory=lambda **kw: ssh_local_build,
    ).deploy({"ip": "10.0.0.50"}, [{"id": "caddy"}], {}, warn_logs.append)
    assert ok_warn is True
    assert any("require local compilation" in msg for msg in warn_logs)

    # 3. NIXOS_SKIP_DRY_BUILD skips nixos-rebuild dry-build cleanly
    ssh_skip = _make_mock_ssh()
    skip_logs: list[str] = []
    ok_skip = NixOSTargetDriver(
        component_reader=reader,
        ssh_factory=lambda **kw: ssh_skip,
    ).deploy(
        {"ip": "10.0.0.50"},
        [{"id": "caddy"}],
        {"NIXOS_SKIP_DRY_BUILD": "true"},
        skip_logs.append,
    )
    assert ok_skip is True
    skip_cmds = [call[0][0] for call in ssh_skip.execute_command.call_args_list]
    assert "nixos-rebuild dry-build" not in skip_cmds
    assert "nixos-rebuild test" in skip_cmds


def test_verify_activated_services_recovery_and_failure(tmp_path: Path):
    reader = _make_reader(tmp_path)
    templates_dir = reader.templates_path / "vaultwarden"
    (templates_dir / "docker-compose.template.yml").write_text(
        """
services:
  vaultwarden:
    image: vaultwarden/server:latest
    ports:
      - "8088:80"
    volumes:
      - "/var/run/docker.sock:/var/run/docker.sock"
""",
        encoding="utf-8",
    )

    from drivers.nixos_schema import NixSchemaValidator
    from drivers.nixos_upstream_sync import build_catalog_db

    db_path = tmp_path / "verify_catalog.db"
    build_catalog_db(
        options_data={
            "services.onlyoffice.enable": {"type": "boolean"},
            "services.onlyoffice.securityNonceFile": {"type": "string"},
        },
        packages_data=None,
        db_path=db_path,
    )
    validator = NixSchemaValidator(db_path=db_path)

    # 1. Self-heal succeeds when first is-active fails then second succeeds
    calls = {"is_active": 0}
    ssh_heal = _make_mock_ssh()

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
    heal_cmds = [c[0][0] for c in ssh_heal.execute_command.call_args_list]
    assert any("systemctl restart podman.socket" in c for c in heal_cmds)
    assert any("onlyoffice-docservice.service" in c for c in heal_cmds)

    # 2. Aborts before switch when units remain inactive after test
    ssh_test_unhealthy = _make_mock_ssh(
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

    # 3. Fails after switch if units fail during final switch activation
    switch_calls = {"is_active": 0}
    ssh_switch_unhealthy = _make_mock_ssh()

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
                    "literal": {
                        "name": "Literal",
                        "ui_port_variable": "8123",
                    },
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
    from drivers.nixos_schema import NixSchemaValidator
    from drivers.nixos_upstream_sync import build_catalog_db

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
    reader = _make_reader(tmp_path)
    ssh_diag = _make_mock_ssh(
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
    cmds = [c[0][0] for c in ssh_diag.execute_command.call_args_list]
    assert any("journalctl -u hwtool.service" in c for c in cmds)


def test_driver_warns_on_nixos_channel_series_mismatch(tmp_path: Path):
    from drivers.nixos_schema import NixSchemaValidator
    from drivers.nixos_upstream_sync import build_catalog_db

    db_path = tmp_path / "channel_catalog.db"
    build_catalog_db(
        options_data={"services.nginx.enable": {"type": "boolean"}},
        packages_data=None,
        db_path=db_path,
        channel="nixos-25.11",
    )
    reader = _make_reader(tmp_path)
    ssh_mismatch = _make_mock_ssh(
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

    ssh_probe_fail = _make_mock_ssh(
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
