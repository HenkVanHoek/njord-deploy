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


def test_nixos_catalog_endpoint(nixos_client):
    res = nixos_client.get("/api/nixos/catalog?q=caddy&page=1&page_size=10")
    assert res.status_code == 200
    data = json.loads(res.data)
    assert data["total"] == 1
    assert data["items"][0]["service_id"] == "caddy"

    # Invalid numeric query params gracefully default
    res_bad = nixos_client.get(
        "/api/nixos/catalog?page=abc&page_size=xyz&include_system=true"
    )
    assert res_bad.status_code == 200
    data_bad = json.loads(res_bad.data)
    assert data_bad["page"] == 1
    assert data_bad["page_size"] == 24
