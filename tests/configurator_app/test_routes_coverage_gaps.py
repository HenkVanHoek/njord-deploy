# tests/configurator_app/test_routes_coverage_gaps.py
"""Unit tests closing defensive fallback coverage gaps in configurator routes."""

from __future__ import annotations

import itertools
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from configurator_app.app import analyze_snapshot, create_app
from configurator_app.routes import (
    proxmox_config_routes,
    proxmox_lxc_routes,
    proxmox_vm_routes,
)


def test_analyze_snapshot_skips_malformed_ports():
    """Port entries without ':' or non-numeric host ports are safely skipped."""
    components = [
        {"id": "demo", "name": "Demo", "ports": ["8080", "abc:80", "9090:9090"]}
    ]
    snapshot = {
        "used_ports": {80: "nginx"},
        "resources": {"ram": {"total_mb": 4096}, "disk": {"avail_gb": 50}},
    }
    conflicts, warnings = analyze_snapshot(components, snapshot, False)
    assert conflicts == {"ports": [], "volumes": []}
    assert warnings == []


def test_catalog_get_required_variables_skips_unknown_component():
    """Unknown component IDs in /get-required-variables are gracefully skipped."""
    app = create_app({"TESTING": True})
    client = app.test_client()
    res = client.post(
        "/get-required-variables",
        data=json.dumps({"selected_components": ["nonexistent-component-xyz"]}),
        content_type="application/json",
    )
    assert res.status_code == 200
    assert json.loads(res.data) == {"components": {}}


def test_first_run_status_handles_unreadable_env(tmp_path: Path):
    """Unreadable .env file in /api/first-run-status falls back cleanly."""
    env_file = tmp_path / ".env"
    env_file.write_text("CONTAINER_ENGINE=docker\n", encoding="utf-8")

    app = create_app({"TESTING": True})
    client = app.test_client()

    with (
        patch("configurator_app.app.Path", return_value=tmp_path),
        patch.object(Path, "read_text", side_effect=OSError("permission denied")),
    ):
        res = client.get("/api/first-run-status")
    assert res.status_code == 200
    assert json.loads(res.data) == {"first_run": False}


def test_proxmox_config_routes_extract_lxc_ipv4_none_and_append_new_env(
    tmp_path: Path,
):
    """_extract_lxc_ipv4 returns None on loopback only; save appends new keys."""
    mock_client = MagicMock()
    mock_client.get.return_value = {"data": [{"name": "eth0", "inet": "127.0.0.1/8"}]}
    extract_fn = getattr(proxmox_config_routes, "_extract_lxc_ipv4")
    assert extract_fn(mock_client, "pve", 101) is None

    env_path = tmp_path / ".env"
    env_path.write_text("# empty env\n", encoding="utf-8")

    app = create_app({"TESTING": True})
    client = app.test_client()
    with (
        patch("configurator_app.app.Path", return_value=tmp_path),
        patch.dict("os.environ", {}, clear=False),
    ):
        res = client.post(
            "/api/config/proxmox/save",
            data=json.dumps(
                {
                    "host": "https://192.168.1.51:8006",
                    "node": "pve",
                    "user": "root@pam",
                    "token_id": "tok",
                    "token_secret": "sec",
                }
            ),
            content_type="application/json",
        )
    assert res.status_code == 200
    written = env_path.read_text(encoding="utf-8")
    assert 'PROXMOX_HOST="https://192.168.1.51:8006"' in written


def test_proxmox_lxc_routes_defensive_fallbacks():
    """Empty aplinfo template name and zero-deadline task wait return cleanly."""
    mock_client = MagicMock()
    mock_client.get.return_value = {
        "data": [{"package": "debian-12-standard", "template": ""}]
    }
    download_fn = getattr(proxmox_lxc_routes, "_download_default_lxc_template")
    assert download_fn(mock_client, "pve", "local") == ""

    wait_fn = getattr(proxmox_lxc_routes, "_wait_proxmox_task")
    assert wait_fn(mock_client, "pve", "UPID:demo", deadline_sec=0) is None


def test_proxmox_vm_routes_clone_defensive_fallbacks():
    """Empty clone UPID and expired clone wait deadline return None cleanly."""
    mock_client = MagicMock()
    mock_client.clone_vm.return_value = {"data": None}
    clone_fn = getattr(proxmox_vm_routes, "_clone_and_wait_vm")
    assert clone_fn(mock_client, "pve", 911, 200, "test-vm") is None

    mock_client.clone_vm.return_value = {"data": "UPID:clone"}
    with patch(
        "configurator_app.routes.proxmox_vm_routes.time.time",
        side_effect=itertools.count(start=0.0, step=300.0),
    ):
        assert clone_fn(mock_client, "pve", 911, 200, "test-vm") is None
