# tests/drivers/test_nixos_driver_deploy.py
"""Unit tests for NixOSTargetDriver deploy lifecycle, factory, and dispatch."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from drivers import NixOSTargetDriver, get_target_driver
from drivers.nixos_renderer import NixConfigRenderer
from managers.deployment_manager import DeploymentManager
from tests.drivers._nixos_test_helpers import make_mock_ssh, make_reader


def test_factory_and_path_validation(tmp_path: Path):
    """Verify target driver factory lookup and managed Nix path guardrails."""
    reader = make_reader(tmp_path)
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
    """Verify SFTP secret upload, permissions, and dry-build/test/switch ordering."""
    reader = make_reader(tmp_path)
    mock_ssh = make_mock_ssh()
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

    upload_calls = mock_ssh.upload_content.call_args_list
    assert len(upload_calls) == 2
    first_call, second_call = upload_calls
    secret_bytes, secret_path = first_call.args
    nix_bytes, nix_path = second_call.args
    assert secret_path == "/etc/njordnix/secrets/vaultwarden_ADMIN_TOKEN_HASH"
    assert secret_bytes == b"ADMIN_TOKEN_HASH=top-secret-token-value\n"
    assert nix_path == "/etc/nixos/njordnix-apps.nix"
    assert b"top-secret-token-value" not in nix_bytes
    assert b"/etc/njordnix/secrets/vaultwarden_ADMIN_TOKEN_HASH" in nix_bytes

    cmds = [call.args[0] for call in mock_ssh.execute_command.call_args_list]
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
    """Verify test_only=True executes nixos-rebuild test without switch."""
    reader = make_reader(tmp_path)
    mock_ssh = make_mock_ssh()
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
    cmds = [call.args[0] for call in mock_ssh.execute_command.call_args_list]
    assert "nixos-rebuild test" in cmds
    assert "nixos-rebuild switch" not in cmds


def test_deploy_aborts_switch_when_nixos_rebuild_test_fails(tmp_path: Path):
    """Verify nixos-rebuild test failure aborts before switch and closes SSH."""
    reader = make_reader(tmp_path)
    mock_ssh = make_mock_ssh(cmd_results={"nixos-rebuild test": (1, "syntax error")})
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
    cmds = [call.args[0] for call in mock_ssh.execute_command.call_args_list]
    assert "nixos-rebuild test" in cmds
    assert "nixos-rebuild switch" not in cmds
    assert any("Aborting before 'nixos-rebuild switch'" in msg for msg in logs)
    mock_ssh.close.assert_called_once()


def test_deploy_failure_scenarios(tmp_path: Path):
    """Verify deploy fails gracefully on connection, upload, chmod, and switch."""
    reader = make_reader(tmp_path)
    logs: list[str] = []
    assert (
        NixOSTargetDriver(component_reader=reader).deploy(
            {"ip": "10.0.0.50"}, [], {}, logs.append
        )
        is False
    )

    secret_vars = {"VAULTWARDEN_ADMIN_TOKEN": "example-secret-token"}
    cases = [
        (make_mock_ssh(connect_ok=False), [{"id": "caddy"}], {}),
        (
            make_mock_ssh(cmd_results={"mkdir -p": (1, "denied")}),
            [{"id": "caddy"}],
            {},
        ),
        (make_mock_ssh(upload_ok=False), [{"id": "vaultwarden"}], secret_vars),
        (
            make_mock_ssh(cmd_results={"chmod 0600": (1, "chmod err")}),
            [{"id": "vaultwarden"}],
            secret_vars,
        ),
        (make_mock_ssh(upload_ok=False), [{"id": "caddy"}], {}),
        (
            make_mock_ssh(cmd_results={"chmod 0644": (1, "perm err")}),
            [{"id": "caddy"}],
            {},
        ),
        (
            make_mock_ssh(cmd_results={"nixos-rebuild switch": (2, "err")}),
            [{"id": "caddy"}],
            {},
        ),
    ]
    for mock_ssh, comps, env_vars in cases:
        driver = NixOSTargetDriver(
            component_reader=reader, ssh_factory=lambda _ssh=mock_ssh, **kw: _ssh
        )
        assert driver.deploy({"ip": "10.0.0.50"}, comps, env_vars, logs.append) is False


def test_deployment_manager_nixos_dispatch(tmp_path: Path, monkeypatch):
    """Verify DeploymentManager dispatches nixos targets to get_target_driver."""
    reader = make_reader(tmp_path)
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
    """Verify dry-build failure aborts, local compilation warns, and skip flag works."""
    reader = make_reader(tmp_path)

    ssh_dry_fail = make_mock_ssh(
        cmd_results={"nixos-rebuild dry-build": (1, "error: undefined variable")}
    )
    fail_logs: list[str] = []
    ok_fail = NixOSTargetDriver(
        component_reader=reader, ssh_factory=lambda **kw: ssh_dry_fail
    ).deploy({"ip": "10.0.0.50"}, [{"id": "caddy"}], {}, fail_logs.append)
    assert ok_fail is False
    fail_cmds = [call.args[0] for call in ssh_dry_fail.execute_command.call_args_list]
    assert "nixos-rebuild dry-build" in fail_cmds
    assert "nixos-rebuild test" not in fail_cmds
    assert "nixos-rebuild switch" not in fail_cmds
    assert any("Aborting before 'nixos-rebuild test'" in msg for msg in fail_logs)

    ssh_local_build = make_mock_ssh(
        cmd_results={
            "nixos-rebuild dry-build": (0, "these 2 derivations will be built:")
        }
    )
    warn_logs: list[str] = []
    ok_warn = NixOSTargetDriver(
        component_reader=reader, ssh_factory=lambda **kw: ssh_local_build
    ).deploy({"ip": "10.0.0.50"}, [{"id": "caddy"}], {}, warn_logs.append)
    assert ok_warn is True
    assert any("require local compilation" in msg for msg in warn_logs)

    ssh_skip = make_mock_ssh()
    skip_logs: list[str] = []
    ok_skip = NixOSTargetDriver(
        component_reader=reader, ssh_factory=lambda **kw: ssh_skip
    ).deploy(
        {"ip": "10.0.0.50"},
        [{"id": "caddy"}],
        {"NIXOS_SKIP_DRY_BUILD": "true"},
        skip_logs.append,
    )
    assert ok_skip is True
    skip_cmds = [call.args[0] for call in ssh_skip.execute_command.call_args_list]
    assert "nixos-rebuild dry-build" not in skip_cmds
    assert "nixos-rebuild test" in skip_cmds
