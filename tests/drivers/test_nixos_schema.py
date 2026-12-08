# tests/drivers/test_nixos_schema.py
"""Unit tests for NixSchemaValidator."""

import json
from pathlib import Path

import pytest

from drivers.nixos_schema import NixSchemaValidationError, NixSchemaValidator


def test_schema_loads_default_subset():
    validator = NixSchemaValidator()
    assert validator.validate_option_path("services.caddy.enable") is True
    assert validator.validate_option_path("virtualisation.oci-containers.backend")
    assert (
        validator.validate_option_path(
            "virtualisation.oci-containers.containers.vaultwarden.image"
        )
        is True
    )
    assert validator.validate_option_path("services.caddy.nonExistentOption") is False
    assert validator.validate_option_path("") is False


def test_schema_missing_or_invalid_file(tmp_path: Path):
    missing = tmp_path / "does_not_exist.json"
    with pytest.raises(FileNotFoundError):
        NixSchemaValidator(options_path=missing)

    bad_json = tmp_path / "bad.json"
    bad_json.write_text(json.dumps(["not", "a", "dict"]), encoding="utf-8")
    with pytest.raises(ValueError, match="dictionary"):
        NixSchemaValidator(options_path=bad_json)


def test_schema_extract_and_validate_nix_config():
    validator = NixSchemaValidator()
    nix_text = """
    # Line comment with { ignored = true; }
    /* Block comment */
    { config, pkgs, ... }:
    {
      virtualisation.oci-containers.backend = "podman";
      services.caddy = {
        enable = true;
        virtualHosts."apps.example.com".extraConfig = ''
          respond "ok { not.an.option = 1; } '''escaped'''"
        '';
      };
      virtualisation.oci-containers.containers.demo = {
        image = "demo:1.0";
        environmentFiles = [ "/etc/njordnix/secrets/demo_token" ];
        environment = {
          TZ = "UTC";
          ESCAPED = "val\\"quote";
        };
      };
      networking.firewall.allowedTCPPorts = [ 80 443 ];
    }
    """
    is_valid, invalid = validator.validate_nix_config(nix_text)
    assert is_valid is True
    assert invalid == []


def test_schema_detects_invalid_options_and_empty_config():
    validator = NixSchemaValidator()
    bad_nix = """
    { pkgs, ... }:
    {
      services.caddy.enable = true;
      services.caddy.bogusOption = "nope";
      virtualisation.oci-containers.containers.app.unknownField = [ { nested = 1; } ];
    }
    """
    is_valid, invalid = validator.validate_nix_config(bad_nix)
    assert is_valid is False
    assert "services.caddy.bogusOption" in invalid
    assert "virtualisation.oci-containers.containers.app.unknownField" in invalid

    empty_valid, empty_invalid = validator.validate_nix_config("{ pkgs, ... }: { }")
    assert empty_valid is False
    assert empty_invalid == ["<empty_or_unparseable_nix_config>"]


def test_schema_unterminated_comments_and_strings_and_error_class():
    # Covers defensive parser branches for unterminated block comments/strings
    # and unmatched closing brackets.
    paths = NixSchemaValidator.extract_option_paths(
        "services.caddy.enable = true; ] } /* unterminated"
    )
    assert paths == ["services.caddy.enable"]

    unterminated_indented = NixSchemaValidator.extract_option_paths(
        "services.caddy.extraConfig = ''unterminated"
    )
    assert unterminated_indented == ["services.caddy.extraConfig"]

    unterminated_quoted = NixSchemaValidator.extract_option_paths(
        'services.caddy.email = "unterminated'
    )
    assert unterminated_quoted == ["services.caddy.email"]

    nested_braces_in_rhs = NixSchemaValidator.extract_option_paths(
        "services.caddy.extraConfig = (a { b = 1; });"
    )
    assert nested_braces_in_rhs == ["services.caddy.extraConfig"]

    err = NixSchemaValidationError(["services.foo.bar"])
    assert err.invalid_options == ["services.foo.bar"]
    assert "services.foo.bar" in str(err)


def test_schema_validates_gc_and_store_optimise_with_mkdefault():
    validator = NixSchemaValidator()
    gc_nix = """
    { config, pkgs, lib, ... }:
    {
      nix.gc.automatic = lib.mkDefault true;
      nix.gc.dates = lib.mkDefault "weekly";
      nix.gc.options = lib.mkDefault "--delete-older-than 14d";
      nix.settings.auto-optimise-store = lib.mkDefault true;
      environment.systemPackages = [ pkgs.ripgrep ];
    }
    """
    is_valid, invalid = validator.validate_nix_config(gc_nix)
    assert is_valid is True
    assert invalid == []


def test_schema_merges_sqlite_synced_options(tmp_path: Path):
    from drivers.nixos_upstream_sync import build_catalog_db

    db_path = tmp_path / "schema_catalog.db"
    build_catalog_db(
        options_data={
            "services.mastodon.enable": {"type": "boolean"},
            "services.caddy.enable": {"type": "boolean"},
        },
        packages_data=None,
        db_path=db_path,
        channel="nixos-25.11",
    )
    validator = NixSchemaValidator(db_path=db_path)
    assert validator.validate_option_path("services.mastodon.enable") is True
    assert validator.validate_option_path("services.mastodon.bogus") is False


def test_schema_env_override_skips_sqlite_merge(tmp_path: Path, monkeypatch):
    custom = tmp_path / "env_opts.json"
    custom.write_text(json.dumps({"services.envapp.enable": {"type": "boolean"}}))
    monkeypatch.setenv("NJORD_NIXOS_OPTIONS_PATH", str(custom))
    validator = NixSchemaValidator()
    assert validator.validate_option_path("services.envapp.enable") is True
    assert validator.validate_option_path("services.caddy.enable") is False
