# tests/drivers/test_nixos_upstream_sync.py
"""Unit tests for upstream NixOS channel catalog sync & SQLite builder."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import brotli
import pytest

from drivers.nixos_upstream_sync import (
    build_catalog_db,
    decode_json_payload,
    extract_option_default,
    extract_option_description,
    format_license,
    infer_package_category,
    resolve_catalog_db_path,
    sync_upstream_catalog,
    validate_channel,
)


def test_resolve_paths_channel_and_helpers(tmp_path: Path, monkeypatch):
    explicit = tmp_path / "custom.db"
    assert resolve_catalog_db_path(explicit) == explicit

    env_db = tmp_path / "env.db"
    monkeypatch.setenv("NJORD_NIXOS_CATALOG_DB", str(env_db))
    assert resolve_catalog_db_path() == env_db

    monkeypatch.delenv("NJORD_NIXOS_CATALOG_DB", raising=False)
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("NJORD_NIXOS_CACHE_DIR", str(cache_dir))
    assert resolve_catalog_db_path() == cache_dir / "catalog.db"

    monkeypatch.delenv("NJORD_NIXOS_CACHE_DIR", raising=False)
    monkeypatch.setenv("NJORD_DATA_DIR", str(tmp_path / "appdata"))
    assert resolve_catalog_db_path() == (tmp_path / "appdata" / "nixos" / "catalog.db")

    assert validate_channel("nixos-25.11") == "nixos-25.11"
    with pytest.raises(ValueError, match="Invalid NixOS channel"):
        validate_channel("bad/../channel")
    with pytest.raises(ValueError, match="Invalid NixOS channel"):
        validate_channel("bad channel!")


def test_decode_and_normalization_helpers():
    plain = json.dumps({"ok": True}).encode("utf-8")
    assert decode_json_payload(plain) == {"ok": True}

    compressed = brotli.compress(plain)
    assert decode_json_payload(compressed) == {"ok": True}

    with pytest.raises(ValueError, match="Failed to decode"):
        decode_json_payload(b"\xff\x00not-json-or-brotli")

    assert extract_option_description("hello") == "hello"
    assert extract_option_description({"_type": "mdDoc", "text": "md"}) == "md"
    assert extract_option_default({"_type": "literalExpression", "text": "80"}) == "80"
    assert extract_option_default(443) == 443

    assert format_license(None) == ""
    assert format_license("MIT") == "MIT"
    assert format_license({"spdxId": "Apache-2.0"}) == "Apache-2.0"
    assert (
        format_license([{"shortName": "MIT"}, {"fullName": "BSD 3-Clause"}])
        == "MIT, BSD 3-Clause"
    )

    assert infer_package_category("python312Packages.flask", "Web") == "Python"
    assert infer_package_category("caddy", "Web proxy") == "Web & Proxy"
    assert infer_package_category("htop", "Process viewer") == "CLI & Utilities"


def test_build_catalog_db_validation_and_rollback(tmp_path: Path):
    db_path = tmp_path / "catalog.db"
    with pytest.raises(ValueError, match="options.json"):
        build_catalog_db([], None, db_path)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="packages.json"):
        build_catalog_db({}, [], db_path)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="'packages'"):
        build_catalog_db({}, {"packages": []}, db_path)

    with patch(
        "drivers.nixos_upstream_sync._create_schema",
        side_effect=RuntimeError("db write fail"),
    ):
        with pytest.raises(RuntimeError, match="db write fail"):
            build_catalog_db(
                {"services.demo.enable": {"type": "boolean"}},
                {"packages": {}},
                db_path,
            )
    assert not db_path.exists()
    assert not db_path.with_suffix(".db.tmp").exists()

    summary = build_catalog_db(
        options_data={
            "ignored": "not-a-dict",
            "environment.systemPackages": {"type": "list of package"},
            "services.bad": "not-a-dict",
            "services.noenable.port": {"type": "int"},
            "services.demo.enable": {
                "type": "boolean",
                "default": {"_type": "literalExpression", "text": "false"},
                "description": {"_type": "mdDoc", "text": "Demo service"},
                "declarations": ["nixos/modules/services/web-servers/demo.nix"],
            },
            "services.demo.tokenFile": {"type": "null or path"},
        },
        packages_data={
            "packages": {
                "bad": "not-a-dict",
                "ripgrep": {
                    "pname": "ripgrep",
                    "version": "15.1.0",
                    "meta": {
                        "description": "Fast grep tool",
                        "homepage": "https://example.org",
                        "license": {"spdxId": "MIT"},
                        "broken": False,
                        "unfree": False,
                    },
                },
            }
        },
        db_path=db_path,
        channel="nixos-25.11",
    )
    assert summary["options_count"] == 4
    assert summary["service_modules_count"] == 1
    assert summary["packages_count"] == 1
    assert db_path.exists()


def test_sync_upstream_catalog_downloads_and_builds_db(tmp_path: Path):
    options_bytes = brotli.compress(
        json.dumps(
            {
                "services.caddy.enable": {
                    "type": "boolean",
                    "description": "Caddy web server",
                    "declarations": ["nixos/modules/services/web-servers/caddy.nix"],
                }
            }
        ).encode("utf-8")
    )
    packages_bytes = brotli.compress(
        json.dumps(
            {
                "version": 2,
                "packages": {
                    "ripgrep": {
                        "pname": "ripgrep",
                        "version": "15.1.0",
                        "meta": {"description": "Fast search"},
                    }
                },
            }
        ).encode("utf-8")
    )

    calls = []

    def fake_get(url: str, timeout: int = 60):
        calls.append((url, timeout))
        payload = options_bytes if "options.json.br" in url else packages_bytes
        return SimpleNamespace(content=payload, raise_for_status=lambda: None)

    db_path = tmp_path / "synced.db"
    summary = sync_upstream_catalog(
        channel="nixos-25.11",
        db_path=db_path,
        include_packages=True,
        http_get=fake_get,
    )
    assert len(calls) == 2
    assert summary["service_modules_count"] == 1
    assert summary["packages_count"] == 1

    calls.clear()
    opts_only_db = tmp_path / "opts_only.db"
    summary2 = sync_upstream_catalog(
        channel="nixos-25.11",
        db_path=opts_only_db,
        include_packages=False,
        http_get=fake_get,
    )
    assert len(calls) == 1
    assert summary2["packages_count"] == 0
