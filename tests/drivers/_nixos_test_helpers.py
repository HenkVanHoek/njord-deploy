# tests/drivers/_nixos_test_helpers.py
"""Shared fixture factories for NixOS driver unit test suites."""

import json
from pathlib import Path
from unittest.mock import MagicMock

from drivers.nixos_schema import NixSchemaValidator
from drivers.nixos_upstream_sync import build_catalog_db
from managers.component_reader import ComponentReader


def make_reader(tmp_path: Path) -> ComponentReader:
    """Create a minimal ComponentReader with caddy and vaultwarden fixtures."""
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


def make_mock_ssh(
    connect_ok: bool = True,
    upload_ok: bool = True,
    cmd_results: dict | None = None,
) -> MagicMock:
    """Create a mock SSH client supporting configurable command/upload outcomes."""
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


def make_verify_env(tmp_path: Path) -> tuple[ComponentReader, NixSchemaValidator]:
    """Build a ComponentReader with docker.sock mount and a NixOS catalog DB."""
    reader = make_reader(tmp_path)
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

    db_path = tmp_path / "verify_catalog.db"
    build_catalog_db(
        options_data={
            "services.onlyoffice.enable": {"type": "boolean"},
            "services.onlyoffice.securityNonceFile": {"type": "string"},
        },
        packages_data=None,
        db_path=db_path,
    )
    return reader, NixSchemaValidator(db_path=db_path)
