# tests/configurator_app/test_settings_help_ajax_contracts.py
"""Backend JSON contract, auth, and lazy-loading tests for Settings & Help APIs."""

import json
from pathlib import Path
from unittest.mock import mock_open, patch

import pytest

from src.configurator_app.app import create_app
from src.configurator_app.settings_help_routes import HELP_DOCS


def _build_test_app(tmp_path: Path, auth_enabled: bool = False):
    """Create an isolated Flask app instance for settings/help contract tests."""
    meta_path = tmp_path / "components_metadata.json"
    meta_path.write_text(
        json.dumps({"components": {}, "packages": {}, "_njorddeploy": {}}),
        encoding="utf-8",
    )
    tmpl_dir = tmp_path / "component_templates"
    tmpl_dir.mkdir(parents=True, exist_ok=True)
    return create_app(
        {
            "TESTING": True,
            "AUTH_ENABLED": auth_enabled,
            "SECRET_KEY": "ajax-contract-test-secret",
            "TEMPLATES_PATH": str(tmpl_dir),
            "METADATA_FILE_PATH": str(meta_path),
        }
    )


@pytest.fixture
def client(tmp_path):
    """Test client with auth disabled for functional contract checks."""
    app = _build_test_app(tmp_path, auth_enabled=False)
    return app.test_client()


def test_help_page_lazy_loads_only_first_tab(client):
    """GET /help must preload only the active first tab and mark hidden tabs lazy."""
    resp = client.get("/help")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    first_doc, *hidden_docs = HELP_DOCS
    assert f'id="markdown-raw-{first_doc["slug"]}"' in html
    assert f'data-doc-slug="{first_doc["slug"]}"' in html

    for hidden in hidden_docs:
        assert f'id="markdown-raw-{hidden["slug"]}"' not in html
        assert f'id="panel-{hidden["slug"]}"' in html
        assert 'data-loaded="false"' in html


def test_api_help_doc_contract_and_error_paths(client):
    """GET /api/help/<slug> returns JSON contract and handles 404/500 cleanly."""
    # 1. Valid topic
    resp_ok = client.get("/api/help/introduction")
    assert resp_ok.status_code == 200
    data = resp_ok.get_json()
    assert data["status"] == "success"
    assert data["slug"] == "introduction"
    assert data["title"] == "Introduction"
    assert isinstance(data["content"], str)
    assert len(data["content"]) > 0

    # 2. Unknown slug -> 404 JSON
    resp_unknown = client.get("/api/help/non-existent-topic")
    assert resp_unknown.status_code == 404
    assert "error" in resp_unknown.get_json()

    # 3. Missing file -> 404 JSON
    with patch.object(Path, "exists", return_value=False):
        resp_missing = client.get("/api/help/contributing-guide")
        assert resp_missing.status_code == 404
        assert resp_missing.get_json()["error"] == "Documentation file not found."

    # 4. Read OSError -> 500 JSON
    with (
        patch.object(Path, "exists", return_value=True),
        patch("builtins.open", side_effect=OSError("disk read error")),
    ):
        resp_err = client.get("/api/help/contributing-guide")
        assert resp_err.status_code == 500
        assert resp_err.get_json()["error"] == "Failed to read documentation file."


def test_settings_page_does_not_eagerly_embed_raw_env(client, tmp_path):
    """GET /settings must not eagerly embed raw .env content in the hidden Raw tab."""
    env_file = tmp_path / ".env"
    env_file.write_text(
        'SECRET_TEST_KEY="sentinel-raw-only-value"\nDOMAIN="example.local"\n',
        encoding="utf-8",
    )
    with patch(
        "src.configurator_app.settings_help_routes._get_env_path",
        return_value=env_file,
    ):
        resp = client.get("/settings")
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)
        assert "sentinel-raw-only-value" not in html
        assert "example.local" in html
        assert 'id="raw_content_input"' in html


def test_api_settings_get_and_post_contracts(client):
    """GET and POST /api/settings return structured JSON for in-place DOM updates."""
    env_text = '# Header\nDOMAIN="njord.local"\nTZ="Europe/Amsterdam"\n'

    # 1. GET /api/settings success
    with (
        patch.object(Path, "exists", return_value=True),
        patch("builtins.open", mock_open(read_data=env_text)),
    ):
        res_get = client.get("/api/settings")
        assert res_get.status_code == 200
        payload = res_get.get_json()
        assert payload["status"] == "success"
        assert payload["env_vars"]["DOMAIN"] == "njord.local"
        assert payload["env_vars"]["TZ"] == "Europe/Amsterdam"
        assert payload["raw_content"] == env_text

    # 2. GET /api/settings read error -> 500
    with (
        patch.object(Path, "exists", return_value=True),
        patch("builtins.open", side_effect=OSError("Read failure")),
    ):
        res_get_err = client.get("/api/settings")
        assert res_get_err.status_code == 500
        assert "error" in res_get_err.get_json()

    # 3. POST /api/settings form mode returns updated raw_content & env_vars
    with (
        patch.object(Path, "exists", return_value=True),
        patch("builtins.open", mock_open(read_data=env_text)),
    ):
        res_form = client.post(
            "/api/settings",
            json={"mode": "form", "settings": {"DOMAIN": "updated.local"}},
        )
        assert res_form.status_code == 200
        form_data = res_form.get_json()
        assert form_data["status"] == "success"
        assert form_data["env_vars"]["DOMAIN"] == "updated.local"
        assert 'DOMAIN="updated.local"' in form_data["raw_content"]

    # 4. POST /api/settings raw mode returns parsed env_vars & raw_content
    with patch("builtins.open", mock_open()):
        raw_body = 'DOMAIN="raw.local"\nPUID="1001"\n'
        res_raw = client.post(
            "/api/settings",
            json={"mode": "raw", "raw_content": raw_body},
        )
        assert res_raw.status_code == 200
        raw_data = res_raw.get_json()
        assert raw_data["status"] == "success"
        assert raw_data["env_vars"]["DOMAIN"] == "raw.local"
        assert raw_data["env_vars"]["PUID"] == "1001"
        assert raw_data["raw_content"] == raw_body


def test_settings_and_help_apis_enforce_authentication(tmp_path):
    """Protected /api/settings and /api/help/* must reject unauthenticated calls."""
    app = _build_test_app(tmp_path, auth_enabled=True)
    auth_client = app.test_client()

    with (
        patch("configurator_app.app.is_auth_enabled", return_value=True),
        patch("configurator_app.app.is_admin_configured", return_value=True),
    ):
        assert auth_client.get("/api/settings").status_code == 401
        post_res = auth_client.post("/api/settings", json={"mode": "raw"})
        assert post_res.status_code == 401
        assert auth_client.get("/api/help/introduction").status_code == 401

        with auth_client.session_transaction() as sess:
            sess["logged_in"] = True
            sess["user"] = "admin"

        with patch("configurator_app.app.DatabaseManager.get_instance") as mock_db:
            mock_db.return_value.get_user_by_username.return_value = None
            res_help = auth_client.get("/api/help/introduction")
            assert res_help.status_code == 200
            with patch.object(Path, "exists", return_value=False):
                res_settings = auth_client.get("/api/settings")
                assert res_settings.status_code == 200


def test_pyinstaller_spec_includes_settings_help_routes():
    """Ensure PyInstaller spec bundles configurator_app.settings_help_routes."""
    spec_path = (
        Path(__file__).resolve().parent.parent.parent / "NjordDeployConfigurator.spec"
    )
    spec_text = spec_path.read_text(encoding="utf-8")
    assert "'configurator_app.settings_help_routes'" in spec_text
    assert "'src.configurator_app.settings_help_routes'" in spec_text
