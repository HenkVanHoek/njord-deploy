# tests/drivers/test_proxmox_nixos_test_runner.py
"""Unit tests for scripts/proxmox_nixos_test_runner.py."""

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from managers.component_reader import ComponentReader
from scripts.proxmox_nixos_test_runner import (
    NixScenarioResult,
    build_curated_nixos_queue,
    build_proxmox_client,
    parse_args,
    run_nixos_test_suite,
    save_verified_nixos_registry,
    verify_nixos_invariants,
    wait_for_ssh,
    wait_for_task,
    wait_for_vm_ip,
)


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


def test_parse_args_and_build_client(monkeypatch):
    args = parse_args(["--components", "caddy,vaultwarden", "--test-only", "--keep-vm"])
    assert args.components == "caddy,vaultwarden"
    assert args.test_only is True
    assert args.keep_vm is True

    monkeypatch.setattr("scripts.proxmox_nixos_test_runner.load_dotenv", lambda: None)
    monkeypatch.setenv("PROXMOX_HOST", "https://10.0.0.2:8006")
    monkeypatch.setenv("PROXMOX_NODE", "pve")
    monkeypatch.setenv("PROXMOX_USER", "root@pam")
    monkeypatch.setenv("PROXMOX_TOKEN_ID", "tok")
    monkeypatch.setenv("PROXMOX_TOKEN_SECRET", "placeholder-secret")
    monkeypatch.setenv("PROXMOX_NIXOS_TEMPLATE_ID", "915")

    client, node, tpl_id = build_proxmox_client()
    assert client.host == "https://10.0.0.2:8006"
    assert node == "pve"
    assert tpl_id == 915

    monkeypatch.delenv("PROXMOX_TOKEN_SECRET", raising=False)
    with pytest.raises(RuntimeError, match="Proxmox API credentials missing"):
        build_proxmox_client()


def test_wait_helpers():
    mock_client = MagicMock()
    mock_client.get.side_effect = [
        {"data": {"status": "running"}},
        {"data": {"status": "stopped", "exitstatus": "OK"}},
    ]
    wait_for_task(
        mock_client, "pve", "UPID:pve:123", timeout=10, sleep_fn=lambda _: None
    )

    mock_client.get.side_effect = [
        {"data": {"status": "stopped", "exitstatus": "ERROR"}}
    ]
    with pytest.raises(RuntimeError, match="exitstatus: ERROR"):
        wait_for_task(
            mock_client, "pve", "UPID:pve:123", timeout=10, sleep_fn=lambda _: None
        )

    mock_client.get.side_effect = [{"data": {"status": "running"}}]
    with pytest.raises(TimeoutError):
        wait_for_task(
            mock_client, "pve", "UPID:pve:123", timeout=0, sleep_fn=lambda _: None
        )

    mock_client.get_vm_ip.side_effect = [None, "10.99.0.15"]
    assert (
        wait_for_vm_ip(mock_client, "pve", 200, timeout=10, sleep_fn=lambda _: None)
        == "10.99.0.15"
    )

    mock_client.get_vm_ip.side_effect = ["192.168.178.51"]
    with pytest.raises(RuntimeError, match="Safety interlock"):
        wait_for_vm_ip(mock_client, "pve", 200, timeout=10, sleep_fn=lambda _: None)

    mock_client.get_vm_ip.side_effect = [None]
    with pytest.raises(TimeoutError):
        wait_for_vm_ip(mock_client, "pve", 200, timeout=0, sleep_fn=lambda _: None)


def test_wait_for_ssh_and_invariants():
    good_ssh = MagicMock()
    good_ssh.connect.return_value = (True, "ok")
    bad_ssh = MagicMock()
    bad_ssh.connect.return_value = (False, "refused")

    calls = iter([bad_ssh, good_ssh])
    res_ssh = wait_for_ssh(
        "10.99.0.15",
        timeout=10,
        ssh_factory=lambda **kw: next(calls),
        sleep_fn=lambda _: None,
    )
    assert res_ssh is good_ssh
    bad_ssh.close.assert_called_once()

    with pytest.raises(TimeoutError):
        wait_for_ssh(
            "10.99.0.15",
            timeout=0,
            ssh_factory=lambda **kw: bad_ssh,
            sleep_fn=lambda _: None,
        )

    def _exec_ok(cmd, cb, check_exit_code=True):
        if "sha256sum" in cmd:
            return 0, "abc123  /etc/nixos/configuration.nix"
        if "stat -c" in cmd:
            return 0, "600 root:root"
        if "grep -Fq" in cmd:
            return 1, ""
        if "systemctl is-active" in cmd:
            return next(svc_states)
        return 0, "ok"

    svc_states = iter([(3, "activating"), (0, "active"), (0, "active")])
    good_ssh.execute_command.side_effect = _exec_ok
    ok, msg = verify_nixos_invariants(
        ssh=good_ssh,
        config_hash_before="abc123",
        expected_components=["caddy", "vaultwarden"],
        expected_secret_paths=["/etc/njordnix/secrets/vaultwarden_ADMIN_TOKEN_HASH"],
        secret_values=["placeholder-secret"],
        test_only=False,
        service_timeout=30,
        sleep_fn=lambda _: None,
    )
    assert ok is True

    # Modified configuration.nix fails invariant check
    ok_changed, msg_changed = verify_nixos_invariants(
        ssh=good_ssh,
        config_hash_before="different_hash",
        expected_components=["caddy"],
        expected_secret_paths=[],
        secret_values=[],
        test_only=True,
    )
    assert ok_changed is False
    assert "configuration.nix changed" in msg_changed


def test_run_nixos_test_suite_happy_and_cleanup(tmp_path: Path):
    reader = _make_reader(tmp_path)
    mock_client = MagicMock()
    mock_client.get_next_vmid.return_value = 999
    mock_client.clone_vm.return_value = {"data": "UPID:pve:clone"}
    mock_client.start_vm.return_value = {"data": "UPID:pve:start"}
    mock_client.stop_vm.return_value = {"data": "UPID:pve:stop"}
    mock_client.get.return_value = {"data": {"status": "stopped", "exitstatus": "OK"}}
    mock_client.get_vm_ip.return_value = "10.99.0.25"

    mock_ssh = MagicMock()
    mock_ssh.connect.return_value = (True, "ok")
    mock_ssh.upload_content.return_value = (True, "ok")

    def _exec(cmd, cb, check_exit_code=True):
        if "sha256sum" in cmd:
            return 0, "deadbeef  /etc/nixos/configuration.nix"
        if "stat -c" in cmd:
            return 0, "600 root:root"
        if "grep -Fq" in cmd:
            return 1, ""
        if "systemctl is-active" in cmd:
            return 0, "active"
        return 0, "ok"

    mock_ssh.execute_command.side_effect = _exec

    results = run_nixos_test_suite(
        client=mock_client,
        node="pve",
        template_id=915,
        scenarios=[
            ("native-caddy", ["caddy"], {}),
            (
                "oci-vaultwarden",
                ["vaultwarden"],
                {"VAULTWARDEN_ADMIN_TOKEN": "placeholder-token-value"},
            ),
        ],
        test_only=False,
        keep_vm=False,
        reader=reader,
        ssh_factory=lambda **kw: mock_ssh,
        sleep_fn=lambda _: None,
    )
    assert len(results) == 2
    assert all(r.passed for r in results)
    mock_client.stop_vm.assert_called_once_with(node="pve", vmid=999)
    mock_client.destroy_vm.assert_called_once_with(node="pve", vmid=999)

    from scripts.proxmox_nixos_test_runner import save_nixos_results

    out_json = tmp_path / "proxmox_nixos_results.json"
    saved_path = save_nixos_results(results, results_file=out_json)
    assert saved_path == out_json
    saved_data = json.loads(out_json.read_text(encoding="utf-8"))
    assert saved_data["caddy"]["status"] == "tested"
    assert saved_data["vaultwarden"]["status"] == "tested"
    assert saved_data["caddy"]["vmid"] == 999
    assert saved_data["caddy"]["ip"] == "10.99.0.25"


def test_nixos_failure_diagnostics_and_combined_flag(tmp_path: Path):
    """Covers _collect_failure_diagnostics and failure recording paths."""
    from scripts.proxmox_nixos_test_runner import _collect_failure_diagnostics

    args_comb = parse_args(["--components", "caddy,vaultwarden", "--combined"])
    assert args_comb.combined is True

    down_ssh = MagicMock()
    down_ssh.connect.return_value = (False, "refused")
    down_msg = _collect_failure_diagnostics(
        ip="10.99.0.30",
        ssh_factory=lambda **kw: down_ssh,
        sleep_fn=lambda _: None,
    )
    assert "diagnostics unavailable" in down_msg

    ok_ssh = MagicMock()
    ok_ssh.connect.return_value = (True, "ok")

    def _diag_exec(cmd, cb, check_exit_code=True):
        if "systemctl --failed" in cmd:
            return 0, "podman-immich-server.service loaded failed failed\n"
        if "journalctl" in cmd:
            return 0, "Error: statfs /etc/localtime: no such file or directory\n"
        return 0, ""

    ok_ssh.execute_command.side_effect = _diag_exec
    diag_msg = _collect_failure_diagnostics(
        ip="10.99.0.30",
        ssh_factory=lambda **kw: ok_ssh,
        sleep_fn=lambda _: None,
    )
    assert "podman-immich-server.service" in diag_msg
    assert "statfs /etc/localtime" in diag_msg

    # Also test deploy failure branch in run_nixos_test_suite
    reader = _make_reader(tmp_path)
    mock_client = MagicMock()
    mock_client.get_next_vmid.return_value = 998
    mock_client.clone_vm.return_value = {"data": "UPID:pve:c"}
    mock_client.start_vm.return_value = {"data": "UPID:pve:s"}
    mock_client.stop_vm.return_value = {"data": "UPID:pve:x"}
    mock_client.get.return_value = {"data": {"status": "stopped", "exitstatus": "OK"}}
    mock_client.get_vm_ip.return_value = "10.99.0.31"

    fail_ssh = MagicMock()
    fail_ssh.connect.return_value = (True, "ok")
    fail_ssh.upload_content.return_value = (True, "ok")

    def _fail_exec(cmd, cb, check_exit_code=True):
        if "sha256sum" in cmd:
            return 0, "deadbeef  /etc/nixos/configuration.nix"
        if "nixos-rebuild test" in cmd:
            return 1, "failed"
        if "systemctl --failed" in cmd:
            return 0, ""
        return 0, "ok"

    fail_ssh.execute_command.side_effect = _fail_exec
    res = run_nixos_test_suite(
        client=mock_client,
        node="pve",
        template_id=915,
        scenarios=[("caddy", ["caddy"], {})],
        reader=reader,
        ssh_factory=lambda **kw: fail_ssh,
        sleep_fn=lambda _: None,
    )
    assert len(res) == 1
    assert res[0].passed is False
    assert res[0].vmid == 998
    assert res[0].ip == "10.99.0.31"


def test_curated_nixos_queue_and_registry_persistence(tmp_path: Path):
    from drivers.nixos_catalog import NixOSCatalog
    from drivers.nixos_upstream_sync import build_catalog_db

    meta_file = tmp_path / "meta.json"
    meta_file.write_text(
        json.dumps(
            {
                "components": {
                    "caddy": {},
                    "vaultwarden": {},
                    "smartd": {},
                    "hwmod": {},
                    "reqmod": {},
                }
            }
        ),
        encoding="utf-8",
    )
    reader = ComponentReader(metadata_path=meta_file, templates_path=tmp_path)
    db_path = tmp_path / "queue_catalog.db"
    build_catalog_db(
        options_data={
            "services.caddy.enable": {"type": "boolean"},
            "services.vaultwarden.enable": {"type": "boolean"},
            "services.smartd.enable": {"type": "boolean"},
            "services.hwmod.enable": {
                "type": "boolean",
                "declarations": ["nixos/modules/services/hardware/hwmod.nix"],
            },
            "services.reqmod.enable": {"type": "boolean"},
            "services.reqmod.domain": {"type": "string"},
        },
        packages_data=None,
        db_path=db_path,
    )
    cat = NixOSCatalog(db_path=db_path)
    queue, skipped = build_curated_nixos_queue(
        catalog=cat,
        reader=reader,
        verified_ids={"caddy"},
        limit=2,
        include_hardware=False,
    )
    assert queue == ["nixsvc:smartd", "nixsvc:vaultwarden"]
    assert ("caddy", "already_verified") in skipped
    assert ("hwmod", "hardware_dependent") in skipped
    assert ("reqmod", "requires_options:domain") in skipped

    reg_path = tmp_path / "verified.json"
    save_verified_nixos_registry(
        [
            NixScenarioResult("s1", ["nixsvc:vaultwarden"], True, "ok"),
            NixScenarioResult("s2", ["nixsvc:broken"], False, "fail"),
        ],
        registry_path=reg_path,
    )
    saved = json.loads(reg_path.read_text(encoding="utf-8"))
    assert "vaultwarden" in saved["verified"]
    assert "broken" not in saved["verified"]

    # Ensure SECRET_OPTION_RE matches nested secret keys & openFirewall is allowed
    db2 = tmp_path / "queue_secret_subopts.db"
    meta2 = tmp_path / "meta2.json"
    meta2.write_text(
        json.dumps({"components": {"bookstack": {}, "transmission": {}}}),
        encoding="utf-8",
    )
    build_catalog_db(
        options_data={
            "services.bookstack.enable": {"type": "boolean"},
            "services.bookstack.settings.APP_KEY_FILE": {"type": "absolute path"},
            "services.transmission.enable": {"type": "boolean"},
            "services.transmission.openFirewall": {"type": "boolean"},
        },
        packages_data=None,
        db_path=db2,
    )
    q2, _ = build_curated_nixos_queue(
        catalog=NixOSCatalog(db_path=db2),
        reader=ComponentReader(metadata_path=meta2, templates_path=tmp_path),
        verified_ids=set(),
        limit=10,
    )
    assert "nixsvc:bookstack" in q2
    assert "nixsvc:transmission" in q2
