# tests/configurator_app/test_nixos_routes.py
"""Unit tests for Configurator NixOS preview endpoint."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from configurator_app.app import create_app
from managers.component_reader import ComponentReader


@pytest.fixture
def nixos_client(tmp_path: Path):
    meta_file = tmp_path / "components_metadata.json"
    meta_file.write_text(
        json.dumps({"components": {"caddy": {"component_version": "2.11.9"}}}),
        encoding="utf-8",
    )
    tpl_dir = tmp_path / "templates"
    caddy_cfg = tpl_dir / "caddy" / "template-config"
    caddy_cfg.mkdir(parents=True)
    (caddy_cfg / "variables.json").write_text(
        json.dumps(
            {
                "variables": [
                    {"id": "CADDY_HTTP_PORT", "default": "80"},
                    {"id": "CADDY_HTTPS_PORT", "default": "443"},
                ]
            }
        ),
        encoding="utf-8",
    )
    reader = ComponentReader(metadata_path=meta_file, templates_path=tpl_dir)

    with (
        patch("src.configurator_app.app.ComponentManager") as mock_cm_cls,
        patch("src.configurator_app.app.SetupManager"),
        patch("src.configurator_app.app.NodeScanner"),
        patch("src.configurator_app.app.DeploymentManager"),
    ):
        mock_cm_cls.return_value.reader = reader
        app = create_app({"TESTING": True, "SECRET_KEY": "test-key"})
        yield app.test_client()


def test_nixos_preview_success_and_validation_errors(nixos_client):
    res = nixos_client.post(
        "/api/nixos/preview",
        data=json.dumps(
            {
                "selected_components": ["caddy"],
                "global_vars": {
                    "CADDY_HOST": "apps.example.com",
                    "CADDY_API_TOKEN": "placeholder-preview-token",
                },
            }
        ),
        content_type="application/json",
    )
    assert res.status_code == 200
    payload = json.loads(res.data)
    assert "services.caddy = {" in payload["nix_content"]
    assert "placeholder-preview-token" not in payload["nix_content"]
    assert payload["rendered_components"] == {"caddy": "native"}
    assert payload["secret_paths"] == ["/etc/njordnix/secrets/caddy_api_token"]
    assert payload["firewall_tcp_ports"] == [80, 443]
    assert payload["firewall_udp_ports"] == [443]

    # Empty / non-list selected_components -> 400
    bad_empty = nixos_client.post(
        "/api/nixos/preview",
        data=json.dumps({"selected_components": []}),
        content_type="application/json",
    )
    assert bad_empty.status_code == 400

    # Non-dict global_vars + missing component template -> 400 from renderer
    bad_comp = nixos_client.post(
        "/api/nixos/preview",
        data=json.dumps(
            {
                "selected_components": ["does-not-exist"],
                "global_vars": "ignored-non-dict",
            }
        ),
        content_type="application/json",
    )
    assert bad_comp.status_code == 400
    assert "error" in json.loads(bad_comp.data)


def test_nixos_catalog_endpoint(nixos_client, tmp_path: Path):
    res = nixos_client.get("/api/nixos/catalog?q=caddy&page=1&page_size=10")
    assert res.status_code == 200
    data = json.loads(res.data)
    assert data["total"] == 1
    assert data["items"][0]["service_id"] == "caddy"
    assert data["items"][0]["is_verified"] is True

    res_ver = nixos_client.get("/api/nixos/catalog?verified_only=true")
    assert res_ver.status_code == 200
    assert all(item["is_verified"] for item in json.loads(res_ver.data)["items"])

    # Invalid numeric query params gracefully default
    res_bad = nixos_client.get(
        "/api/nixos/catalog?page=abc&page_size=xyz&include_system=true"
    )
    assert res_bad.status_code == 200
    data_bad = json.loads(res_bad.data)
    assert data_bad["page"] == 1
    assert data_bad["page_size"] == 24
    assert data_bad["kind"] == "services"
    assert data_bad["sync_status"]["synced"] is False

    pkg_res = nixos_client.get("/api/nixos/catalog?kind=packages&q=ripgrep")
    assert pkg_res.status_code == 200
    pkg_data = json.loads(pkg_res.data)
    assert pkg_data["kind"] == "packages"
    assert pkg_data["total"] == 0

    with patch(
        "drivers.sync_upstream_catalog",
        return_value={"channel": "nixos-25.11", "packages_count": 100},
    ) as mock_sync:
        sync_ok = nixos_client.post(
            "/api/nixos/catalog/sync",
            data=json.dumps({"channel": "nixos-25.11"}),
            content_type="application/json",
        )
        assert sync_ok.status_code == 200
        assert json.loads(sync_ok.data)["packages_count"] == 100
        mock_sync.assert_called_once()

        sync_non_dict = nixos_client.post(
            "/api/nixos/catalog/sync",
            data=json.dumps(["ignored"]),
            content_type="application/json",
        )
        assert sync_non_dict.status_code == 200

    with patch(
        "drivers.sync_upstream_catalog", side_effect=ValueError("Invalid channel")
    ):
        sync_400 = nixos_client.post("/api/nixos/catalog/sync", json={"channel": "!"})
        assert sync_400.status_code == 400

    with patch(
        "drivers.sync_upstream_catalog", side_effect=RuntimeError("network down")
    ):
        sync_500 = nixos_client.post("/api/nixos/catalog/sync", json={})
        assert sync_500.status_code == 500

    val_ok = nixos_client.post(
        "/validate-selection",
        json={"selected_components": ["nixsvc:adguardhome", "nixpkg:ripgrep"]},
    )
    assert val_ok.status_code == 200

    val_bad = nixos_client.post(
        "/validate-selection",
        json={"selected_components": ["nixpkg:bad;rm"]},
    )
    assert val_bad.status_code == 400

    with patch("src.configurator_app.app.NodeScanner") as mock_ns_cls:
        mock_ns = mock_ns_cls.return_value
        mock_ns.get_system_snapshot.return_value = (
            {
                "docker_is_active": False,
                "containers": [],
                "native_processes": [],
                "resources": {
                    "ram": {"total_mb": 4096, "used_mb": 256},
                    "disk": {"size": "32G", "pcent": "5%"},
                },
            },
            None,
        )
        analyze_res = nixos_client.post(
            "/api/v1/system/analyze",
            json={
                "devices": [
                    {
                        "ip": "192.168.178.166",
                        "username": "",
                        "password": "",
                        "target_type": "nixos",
                    }
                ],
                "components": [{"id": "nixsvc:onlyoffice", "name": "onlyoffice"}],
            },
        )
        assert analyze_res.status_code == 200
        mock_ns_cls.assert_called_once_with(username="root", password="")

    from drivers.nixos_upstream_sync import build_catalog_db

    db_file = tmp_path / "test_req_vars_nixos.db"
    build_catalog_db(
        options_data={
            "services.graydemo.enable": {"type": "boolean"},
            "services.graydemo.graylogServer": {
                "type": "string",
                "description": "Graylog server host",
            },
        },
        packages_data=None,
        db_path=db_file,
    )
    with patch.dict("os.environ", {"NJORD_NIXOS_CATALOG_DB": str(db_file)}):
        req_res = nixos_client.post(
            "/get-required-variables",
            json={"selected_components": ["nixsvc:graydemo"]},
        )
        assert req_res.status_code == 200
        req_data = json.loads(req_res.data)["components"]
        assert "nixsvc:graydemo" in req_data
        assert (
            req_data["nixsvc:graydemo"]["variables"][0]["id"]
            == "NIXSVC__graydemo__graylogServer"
        )


def test_create_proxmox_nixos_vm_and_discovery_tabs(nixos_client, monkeypatch):
    from unittest.mock import MagicMock

    page = nixos_client.get("/")
    assert page.status_code == 200
    html = page.data.decode("utf-8")
    for marker in (
        'id="discovery-method-tabs"',
        'id="tab-discovery-network"',
        'id="tab-discovery-proxmox-new"',
        'id="tab-discovery-proxmox-existing"',
        'id="method_proxmox_nixos"',
        'id="nixos_template_manual"',
    ):
        assert marker in html

    monkeypatch.setenv("PROXMOX_HOST", "https://localhost:8006")
    monkeypatch.setenv("PROXMOX_USER", "root@pam")
    monkeypatch.setenv("PROXMOX_TOKEN_ID", "tok")
    monkeypatch.setenv("PROXMOX_TOKEN_SECRET", "sec")
    monkeypatch.setenv("PROXMOX_NODE", "pve")
    monkeypatch.setenv("PROXMOX_NIXOS_TEMPLATE_ID", "915")

    with (
        patch("time.sleep", return_value=None),
        patch("utils.proxmox_client.ProxmoxClient") as mock_pve_cls,
        patch("managers.ssh_manager.SSHManager") as mock_ssh_cls,
    ):
        mock_pve = mock_pve_cls.return_value
        mock_pve.get.side_effect = [
            {
                "data": [
                    {"vmid": 912, "name": "debian-clean", "template": 1},
                    {"vmid": 915, "name": "nixos-test-template", "template": 1},
                ]
            },
            {"data": []},
            {"data": {"status": "stopped", "exitstatus": "OK"}},
        ]
        res_tpl = nixos_client.post("/api/proxmox/list-templates", json={})
        assert res_tpl.status_code == 200
        tpl_json = json.loads(res_tpl.data)
        assert tpl_json["default_nixos_template_id"] == 915
        assert len(tpl_json["templates"]) == 2

        mock_pve.get_next_vmid.return_value = 118
        mock_pve.clone_vm.return_value = {"data": "UPID:pve:nix01"}
        mock_pve.get_vm_ip.return_value = "192.168.178.188"

        mock_ssh = mock_ssh_cls.return_value
        mock_ssh.connect.return_value = (True, "Connected")
        mock_ssh.execute_command.return_value = (0, "ok")
        mock_ssh.get_ssh_key.return_value = MagicMock(
            get_name=lambda: "ssh-ed25519",
            get_base64=lambda: "AAAA_KEY",
        )

        res_nix = nixos_client.post(
            "/api/proxmox/create-vm",
            data=json.dumps(
                {
                    "target_type": "nixos",
                    "hostname": "njord nixos",
                    "cores": 2,
                    "memory": 4096,
                }
            ),
            content_type="application/json",
        )
        assert res_nix.status_code == 201
        payload = json.loads(res_nix.data)
        assert payload["status"] == "success"
        assert payload["target_type"] == "nixos"
        assert payload["username"] == "root"
        assert payload["password"] == ""
        assert payload["ip"] == "192.168.178.188"
        assert payload["vmid"] == 118

        mock_pve.clone_vm.assert_called_once_with(
            node="pve",
            vmid=915,
            newid=118,
            name="njord-nixos",
            full=False,
        )
        cfg_kwargs = mock_pve.configure_vm.call_args.kwargs["config_data"]
        assert "ciuser" not in cfg_kwargs
        assert "ide2" not in cfg_kwargs
        mock_ssh.execute_command.assert_called_once()
        exec_cmd = mock_ssh.execute_command.call_args[0][0]
        assert exec_cmd == "test -f /etc/nixos/configuration.nix"


def test_get_container_logs_nixos_target(nixos_client):
    with patch("managers.ssh_manager.SSHManager") as mock_ssh_cls:
        mock_ssh = mock_ssh_cls.return_value
        mock_ssh.connect.return_value = (True, "Connected")
        mock_ssh.execute_command.side_effect = lambda cmd, cb, **kw: (
            cb("nixos log line\n"),
            (0, "nixos log line"),
        )[1]

        res_svc = nixos_client.post(
            "/get-container-logs",
            json={
                "ip": "192.168.178.166",
                "username": "root",
                "password": "",
                "target_type": "nixos",
                "container_name": "nixsvc:onlyoffice",
            },
        )
        assert res_svc.status_code == 200
        assert "nixos log line" in json.loads(res_svc.data)["logs"]
        svc_cmd = mock_ssh.execute_command.call_args[0][0]
        assert "journalctl -u" in svc_cmd
        assert "-u nginx" in svc_cmd

        res_ctr = nixos_client.post(
            "/get-container-logs",
            json={
                "ip": "192.168.178.166",
                "username": "root",
                "password": "",
                "target_type": "nixos",
                "container_name": "homarr",
            },
        )
        assert res_ctr.status_code == 200
        ctr_cmd = mock_ssh.execute_command.call_args[0][0]
        assert "podman logs --tail 200 homarr" in ctr_cmd
        assert "journalctl -u podman-homarr" in ctr_cmd

        res_bad = nixos_client.post(
            "/get-container-logs",
            json={
                "ip": "192.168.178.166",
                "username": "root",
                "password": "",
                "target_type": "nixos",
                "container_name": "bad;rm",
            },
        )
        assert res_bad.status_code == 400
