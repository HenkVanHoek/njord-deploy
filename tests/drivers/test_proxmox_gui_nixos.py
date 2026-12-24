# tests/drivers/test_proxmox_gui_nixos.py
"""Unit tests for NixOS integration in scripts/proxmox_gui.py."""

import json
from unittest.mock import MagicMock, patch

from scripts.proxmox_gui import TestRunnerManager, create_app


def test_proxmox_gui_config_and_run_nixos():
    app = create_app()
    app.config["TESTING"] = True
    client = app.test_client()

    cfg_res = client.get("/api/config")
    assert cfg_res.status_code == 200
    cfg = json.loads(cfg_res.data)
    assert cfg["templates"]["nixos_vm"] == 915

    comps_res = client.get("/api/components")
    assert comps_res.status_code == 200
    comps = json.loads(comps_res.data)
    by_id = {c["id"]: c for c in comps}
    assert by_id["caddy"]["nixos_support"] == "native"
    assert by_id["vaultwarden"]["nixos_support"] == "oci"
    assert by_id["uptime-kuma"]["nixos_status"] in ("untested", "tested", "failed")

    cat_res = client.get("/api/nixos/catalog?q=caddy&page=abc&page_size=xyz")
    assert cat_res.status_code == 200
    cat_data = json.loads(cat_res.data)
    assert cat_data["total"] == 1
    assert cat_data["items"][0]["service_id"] == "caddy"

    with patch.object(TestRunnerManager, "start_test", return_value=True) as mock_start:
        run_res = client.post(
            "/api/run",
            data=json.dumps(
                {
                    "target_type": "components",
                    "components": ["caddy", "vaultwarden"],
                    "engine": "nixos",
                    "mode": "lxc",
                    "node": "pve",
                    "template_id": "915",
                }
            ),
            content_type="application/json",
        )
        assert run_res.status_code == 200
        mock_start.assert_called_once()
        assert mock_start.call_args.kwargs["engine"] == "nixos"
        assert mock_start.call_args.kwargs["mode"] == "vm"


def test_proxmox_gui_runner_mgr_nixos_cmd_and_log_parsing():
    mgr = TestRunnerManager()
    events = []
    mgr.emit_event = events.append

    mgr._inspect_log_line(
        "VM 107 obtained IP 192.168.178.33; waiting for SSH...", _engine="nixos"
    )
    assert mgr.current_vmid == "107"
    assert mgr.current_ip == "192.168.178.33"

    mgr._inspect_log_line(
        "[PASS] combined (caddy, vaultwarden): All NixOS invariants passed.",
        _engine="nixos",
    )
    mgr._inspect_log_line(
        "[FAIL] custom (vaultwarden): Service failed.",
        _engine="nixos",
    )
    assert mgr.current_run_passed == 1
    assert mgr.current_run_failures == 1
    assert any(
        e.get("type") == "record" and e["record"]["engine"] == "NIXOS" for e in events
    )

    import io
    import threading

    done_evt = threading.Event()
    fake_proc = MagicMock()
    fake_proc.stdout = io.StringIO("[PASS] native-caddy (caddy): ok\n")
    fake_proc.returncode = 0
    fake_proc.wait.side_effect = lambda: done_evt.set() or 0
    with patch("scripts.proxmox_gui.subprocess.Popen", return_value=fake_proc) as popen:
        started = mgr.start_test(
            target_type="components",
            components=["caddy"],
            engine="nixos",
            mode="vm",
            node="pve",
            template_id="915",
        )
        assert started is True
        assert done_evt.wait(timeout=2.0)
        cmd = popen.call_args[0][0]
        assert any("proxmox_nixos_test_runner.py" in part for part in cmd)
        assert "--template-id" in cmd
        assert "915" in cmd
        assert "--components" in cmd
        assert "caddy" in cmd


def test_proxmox_gui_nixos_results_and_event_replay(tmp_path, monkeypatch):
    """Covers /api/results NixOS loading, clearing, dedup, and SSE replay."""
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir(parents=True)
    nix_file = tests_dir / "proxmox_nixos_results.json"
    nix_file.write_text(
        json.dumps(
            {
                "caddy": {
                    "status": "tested",
                    "last_tested": "2026-12-07T21:45:00+00:00",
                    "vmid": 107,
                    "ip": "10.99.0.22",
                    "details": "All NixOS invariants and service checks passed.",
                },
                "immich": {
                    "status": "failed",
                    "last_tested": "2026-12-07T21:42:54+00:00",
                    "vmid": 107,
                    "ip": "10.99.0.22",
                    "details": "Unit podman-immich-server failed.",
                },
            }
        ),
        encoding="utf-8",
    )

    class _FakeRoot:
        def __truediv__(self, other):
            return tmp_path / other

    monkeypatch.setattr("scripts.proxmox_gui.project_root", _FakeRoot())

    mgr = TestRunnerManager()
    mgr.is_running = True
    mgr.emit_event({"type": "log", "content": "early bootstrap line"})
    sub_q = mgr.register_subscriber()
    replayed = sub_q.get_nowait()
    assert replayed["content"] == "early bootstrap line"
    mgr.unregister_subscriber(sub_q)

    # Deduplication: ✅ Component caddy + [PASS] caddy (caddy) only counts once
    mgr._inspect_log_line(
        "Testing component: caddy (Engine: NIXOS, Mode: VM)", _engine="nixos"
    )
    mgr._inspect_log_line("✅ Component caddy verified successfully!", _engine="nixos")
    mgr._inspect_log_line("[PASS] caddy (caddy): ok", _engine="nixos")
    assert mgr.current_run_passed == 1

    app = create_app()
    app.config["TESTING"] = True
    client = app.test_client()

    res = client.get("/api/results")
    assert res.status_code == 200
    rows = json.loads(res.data)
    by_comp = {r["component_id"]: r for r in rows}
    assert by_comp["caddy"]["engine"] == "NIXOS"
    assert by_comp["caddy"]["status"] == "success"
    assert by_comp["caddy"]["vmid"] == 107
    assert by_comp["immich"]["status"] == "failed"
    assert by_comp["immich"]["report_file"] == "PROXMOX_NIXOS_immich.md"
    assert "podman-immich-server" in by_comp["immich"]["error_message"]

    rep_res = client.get("/api/report?file=PROXMOX_NIXOS_caddy.md")
    assert rep_res.status_code == 200
    rep_json = json.loads(rep_res.data)
    assert rep_json["success"] is True
    assert "NixOS Proxmox Test Report" in rep_json["report"]

    with patch(
        "scripts.proxmox_gui._render_html_to_pdf_bytes",
        return_value=b"%PDF-1.4 nixos-test",
    ):
        pdf_res = client.get("/api/report/pdf?file=PROXMOX_NIXOS_caddy.md")
        assert pdf_res.status_code == 200
        assert pdf_res.content_type == "application/pdf"
        assert pdf_res.data.startswith(b"%PDF-")

    clr = client.post("/api/results/clear")
    assert clr.status_code == 200
    assert json.loads(nix_file.read_text(encoding="utf-8")) == {}

    pkg_res = client.get("/api/nixos/catalog?kind=packages&q=ripgrep")
    assert pkg_res.status_code == 200
    assert json.loads(pkg_res.data)["kind"] == "packages"

    with patch(
        "drivers.sync_upstream_catalog",
        return_value={"channel": "nixos-25.11", "packages_count": 50},
    ):
        s_ok = client.post(
            "/api/nixos/catalog/sync",
            data=json.dumps(["non-dict"]),
            content_type="application/json",
        )
        assert s_ok.status_code == 200

    with patch("drivers.sync_upstream_catalog", side_effect=ValueError("bad channel")):
        s_400 = client.post("/api/nixos/catalog/sync", json={"channel": "bad!"})
        assert s_400.status_code == 400

    with patch("drivers.sync_upstream_catalog", side_effect=RuntimeError("boom")):
        s_500 = client.post("/api/nixos/catalog/sync", json={})
        assert s_500.status_code == 500
