# tests/drivers/test_nixos_renderer.py
"""Unit tests for NixConfigRenderer (native + OCI fallback + secrets)."""

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from drivers.nixos_renderer import (
    NixConfigRenderer,
    NixSecretFile,
    _sanitize_identifier,
)
from drivers.nixos_schema import NixSchemaValidationError, NixSchemaValidator
from examples.nixos_poc_examples import build_poc_examples
from managers.component_reader import ComponentReader


def _make_reader(tmp_path: Path, metadata: dict, templates: dict) -> ComponentReader:
    meta_file = tmp_path / "components_metadata.json"
    meta_file.write_text(json.dumps(metadata), encoding="utf-8")
    tpl_root = tmp_path / "component_templates"
    tpl_root.mkdir(parents=True, exist_ok=True)
    for comp_id, files in templates.items():
        comp_dir = tpl_root / comp_id
        cfg_dir = comp_dir / "template-config"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        for rel_name, content in files.items():
            target = comp_dir / rel_name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
    return ComponentReader(metadata_path=meta_file, templates_path=tpl_root)


def test_render_native_caddy_and_uptime_kuma(tmp_path: Path):
    reader = _make_reader(
        tmp_path,
        metadata={
            "components": {
                "caddy": {"component_version": "2.11.9"},
                "uptime-kuma": {"component_version": "1.23.16"},
            }
        },
        templates={
            "caddy": {
                "template-config/variables.json": json.dumps(
                    {
                        "variables": [
                            {"id": "CADDY_HTTP_PORT", "default": "8080"},
                            {"id": "CADDY_HTTPS_PORT", "default": "8443"},
                            {
                                "id": "CADDY_API_TOKEN",
                                "type": "password",
                                "default": "{{ DOTENV.CADDY_API_TOKEN }}",
                            },
                            "ignore-non-dict",
                        ]
                    }
                )
            },
            "uptime-kuma": {
                "template-config/variables.json": json.dumps(
                    {
                        "variables": [
                            {"id": "UPTIME_KUMA_WEB_PORT", "default": "3001"},
                        ]
                    }
                )
            },
        },
    )
    renderer = NixConfigRenderer(component_reader=reader)
    assert renderer.has_native_mapping("caddy") is True
    assert renderer.has_native_mapping("unknown") is False

    res = renderer.render_components(
        ["caddy", "uptime-kuma"],
        global_vars={
            "CADDY_EMAIL": "admin@example.org",
            "DOTENV": {"CADDY_API_TOKEN": "super-secret-caddy-tok"},
        },
    )
    assert res.rendered_components == {"caddy": "native", "uptime-kuma": "native"}
    assert "services.caddy = {" in res.nix_content
    assert "services.uptime-kuma = {" in res.nix_content
    assert (
        'environmentFile = "/etc/njordnix/secrets/caddy_api_token";' in res.nix_content
    )
    assert "super-secret-caddy-tok" not in res.nix_content
    assert len(res.secret_files) == 1
    assert res.secret_files[0].remote_path == "/etc/njordnix/secrets/caddy_api_token"
    assert res.secret_files[0].content == "CADDY_API_TOKEN=super-secret-caddy-tok\n"
    assert res.firewall_tcp_ports == [3001, 8080, 8443]
    assert res.firewall_udp_ports == [8443]


def test_render_oci_fallback_with_secrets_and_ports(tmp_path: Path):
    compose_tpl = """
services:
  my_app:
    image: ghcr.io/example/app:{{ component_version }}
    ports:
      - "{{ APP_PORT }}:8080"
      - "5353:5353/udp"
      - "9000:9000/tcp"
      - "invalidport:80"
      - "99999:80"
    volumes:
      - "{{ DATA_ROOT }}/app:/data"
      - "{{ DATA_ROOT }}/app/config.yml:/app/config.yml:ro"
      - "/var/run/docker.sock:/var/run/docker.sock:ro"
    environment:
      - PUBLIC_MODE=production
      - JUST_A_PASSTHROUGH_VAR
      - ADMIN_PASSWORD={{ APP_PASSWORD }}
      - API_SECRET_KEY={{ INLINE_SECRET }}
      - EMPTY_TOKEN={{ EMPTY_TOKEN }}
  ignored_non_dict: "invalid"
"""
    reader = _make_reader(
        tmp_path,
        metadata={
            "components": {
                "myapp": {
                    "component_version": "1.2.3",
                    "image_name": "ghcr.io/example/app",
                }
            }
        },
        templates={
            "myapp": {
                "docker-compose.template.yml": compose_tpl.replace(
                    "ghcr.io/example/app:{{ component_version }}",
                    "{{ image_name }}:{{ component_version }}",
                ),
                "template-config/variables.json": json.dumps(
                    {
                        "variables": [
                            {"id": "APP_PORT", "default": "8080"},
                            {
                                "id": "APP_PASSWORD",
                                "type": "password",
                                "default": "{{ DOTENV.APP_PASSWORD }}",
                            },
                            {
                                "id": "EMPTY_TOKEN",
                                "type": "password",
                                "default": "{{ DOTENV.UNSET_TOKEN }}",
                            },
                        ]
                    }
                ),
            }
        },
    )
    renderer = NixConfigRenderer(component_reader=reader)
    res = renderer.render_components(
        ["myapp"],
        global_vars={
            "APP_PASSWORD": "my-very-secret-pw",
            "INLINE_SECRET": "inline-secret-value",
            "DOTENV": "ignore-non-dict",
        },
    )

    assert res.rendered_components == {"myapp": "oci-containers"}
    assert 'virtualisation.oci-containers.backend = "podman";' in res.nix_content
    assert "virtualisation.podman.dockerSocket.enable = true;" in res.nix_content
    assert "L+ /run/docker.sock - - - - /run/podman/podman.sock" in res.nix_content
    assert "virtualisation.oci-containers.containers.my_app = {" in res.nix_content
    assert 'image = "ghcr.io/example/app:1.2.3";' in res.nix_content
    assert 'PUBLIC_MODE = "production";' in res.nix_content
    assert "ADMIN_PASSWORD =" not in res.nix_content
    assert "API_SECRET_KEY =" not in res.nix_content
    assert "my-very-secret-pw" not in res.nix_content
    assert "inline-secret-value" not in res.nix_content
    assert '"/etc/njordnix/secrets/myapp_ADMIN_PASSWORD"' in res.nix_content
    assert '"/etc/njordnix/secrets/myapp_API_SECRET_KEY"' in res.nix_content
    assert res.firewall_tcp_ports == [8080, 9000]
    assert res.firewall_udp_ports == [5353]
    assert res.volume_dirs == ["/var/lib/njordnix/app"]
    assert '"d /var/lib/njordnix/app 0755 root root -"' in res.nix_content
    assert "config.yml 0755" not in res.nix_content
    assert len(res.secret_files) == 2


def test_render_oci_dict_environment_and_empty_lists(tmp_path: Path):
    compose_tpl = """
services:
  worker:
    image: alpine:3.20
    environment:
      LOG_LEVEL: info
      EMPTY_VAL: null
  no_env_svc:
    image: busybox:latest
"""
    reader = _make_reader(
        tmp_path,
        metadata={"components": {"worker": {}}},
        templates={"worker": {"docker-compose.template.yml": compose_tpl}},
    )
    renderer = NixConfigRenderer(component_reader=reader, oci_backend="invalid")
    assert renderer.oci_backend == "podman"
    res = renderer.render_components(["worker"])
    assert 'LOG_LEVEL = "info";' in res.nix_content
    assert 'EMPTY_VAL = "";' in res.nix_content

    from drivers.nixos_renderer import _format_nix_str_list

    assert _format_nix_str_list([]) == "[ ]"
    assert _sanitize_identifier("...") == "app"


def test_render_errors_missing_template_invalid_yaml_leak_and_schema(tmp_path: Path):
    reader = _make_reader(
        tmp_path,
        metadata={"components": {"missing": {}, "badyaml": {}}},
        templates={"badyaml": {"docker-compose.template.yml": "not_services: 1"}},
    )
    renderer = NixConfigRenderer(component_reader=reader)

    with pytest.raises(FileNotFoundError, match="missing"):
        renderer.render_components(["missing"])

    with pytest.raises(ValueError, match="missing 'services'"):
        renderer.render_components(["badyaml"])

    # Schema validation failure path
    bad_validator = MagicMock(spec=NixSchemaValidator)
    bad_validator.validate_nix_config.return_value = (False, ["services.bad.opt"])
    renderer_bad = NixConfigRenderer(
        component_reader=reader, schema_validator=bad_validator
    )
    with pytest.raises(NixSchemaValidationError, match="services.bad.opt"):
        renderer_bad.render_components(["uptime-kuma"])

    # Secret leak guard path (e.g. if a secret accidentally matches Nix text)
    leaky_reader = _make_reader(
        tmp_path,
        metadata={"components": {"caddy": {}}},
        templates={"caddy": {}},
    )
    leaky_renderer = NixConfigRenderer(component_reader=leaky_reader)
    with pytest.raises(ValueError, match="leaked into generated Nix"):
        leaky_renderer.render_components(
            ["caddy"],
            global_vars={"CADDY_API_TOKEN": "services.caddy"},
        )


def test_render_compose_shell_env_expansion(tmp_path: Path):
    compose_tpl = """
services:
  adminer:
    image: adminer:{{ component_version }}
    ports:
      - "${ADMINER_WEB_PORT:-8084}:8080"
    environment:
      ADMINER_DEFAULT_SERVER: "${ADMINER_DEFAULT_SERVER:-mariadb}"
      FALLBACK_DASH: "${UNSET_VAR-fallback_dash}"
      DIRECT_VAR: "${DIRECT_VAR}"
      ADMIN_TOKEN: "${SECRET_TOKEN:-}"
"""
    reader = _make_reader(
        tmp_path,
        metadata={"components": {"adminer": {"component_version": "latest"}}},
        templates={
            "adminer": {
                "docker-compose.template.yml": compose_tpl,
                "template-config/variables.json": json.dumps(
                    {
                        "variables": [
                            {"id": "ADMINER_WEB_PORT", "default": "8084"},
                            {"id": "SECRET_TOKEN", "type": "password", "default": ""},
                        ]
                    }
                ),
            }
        },
    )
    renderer = NixConfigRenderer(component_reader=reader)
    res = renderer.render_components(
        ["adminer"],
        global_vars={
            "DIRECT_VAR": "hello",
            "SECRET_TOKEN": "placeholder-shell-token",
        },
    )
    assert '"8084:8080"' in res.nix_content
    assert 'ADMINER_DEFAULT_SERVER = "mariadb";' in res.nix_content
    assert 'FALLBACK_DASH = "fallback_dash";' in res.nix_content
    assert 'DIRECT_VAR = "hello";' in res.nix_content
    assert "placeholder-shell-token" not in res.nix_content
    assert res.firewall_tcp_ports == [8084]
    assert res.oci_containers == {"adminer": ["adminer"]}
    assert (
        res.secret_files[0].remote_path == "/etc/njordnix/secrets/adminer_ADMIN_TOKEN"
    )


def test_render_dynamic_nixos_catalog_module_with_secrets(tmp_path: Path):
    reader = _make_reader(
        tmp_path,
        metadata={"components": {"forgejo": {}, "paperless": {}}},
        templates={},
    )
    renderer = NixConfigRenderer(component_reader=reader)
    res = renderer.render_components(
        ["forgejo", "paperless"],
        global_vars={
            "NIXOS_OPTIONS": {
                "forgejo": {
                    "enable": True,
                    "database.type": "postgres",
                    "database.passwordFile": "placeholder-db-pass",
                },
                "paperless": {
                    "port": 28981,
                    "passwordFile": "",
                },
            }
        },
    )
    assert res.rendered_components == {"forgejo": "native", "paperless": "native"}
    assert "services.forgejo.enable = true;" in res.nix_content
    assert 'services.forgejo.database.type = "postgres";' in res.nix_content
    assert (
        "services.forgejo.database.passwordFile = "
        '"/etc/njordnix/secrets/forgejo_database.passwordFile";' in res.nix_content
    )
    assert "placeholder-db-pass" not in res.nix_content
    assert "services.paperless.port = 28981;" in res.nix_content
    assert res.firewall_tcp_ports == [28981]
    assert len(res.secret_files) == 1

    # Covers _format_nix_value bool/list branches + environmentFiles list secret
    traefik_res = renderer.render_components(
        ["traefik"],
        global_vars={
            "NIXOS_OPTIONS": {
                "traefik": {
                    "environmentFiles": "CF_API_TOKEN=placeholder-cf-token\n",
                }
            }
        },
    )
    assert '"/etc/njordnix/secrets/traefik_environmentFiles"' in traefik_res.nix_content
    assert "placeholder-cf-token" not in traefik_res.nix_content
    assert NixConfigRenderer._format_nix_value(True) == "true"
    assert NixConfigRenderer._format_nix_value(False) == "false"
    assert NixConfigRenderer._format_nix_value(["a", "b"]) == '[ "a" "b" ]'


def test_poc_examples_against_real_catalog():
    native_res, fallback_res = build_poc_examples()
    assert native_res.rendered_components == {"caddy": "native"}
    assert "services.caddy = {" in native_res.nix_content
    assert fallback_res.rendered_components == {"vaultwarden": "oci-containers"}
    assert (
        'virtualisation.oci-containers.backend = "podman";' in fallback_res.nix_content
    )
    assert (
        "virtualisation.oci-containers.containers.vaultwarden = {"
        in fallback_res.nix_content
    )
    assert "poc-placeholder-argon2-value" not in fallback_res.nix_content
    assert len(fallback_res.secret_files) == 1
    assert (
        fallback_res.secret_files[0].remote_path
        == "/etc/njordnix/secrets/vaultwarden_ADMIN_TOKEN_HASH"
    )
    assert isinstance(fallback_res.secret_files[0], NixSecretFile)


def test_render_nested_jinja_connection_secrets_and_localtime(tmp_path: Path):
    """Covers nested Jinja defaults, cross-container URL secrets, and localtime."""
    compose_tpl = """
services:
  myapp:
    image: example/app:latest
    volumes:
      - "{{ APP_DATA_DIR }}:/data"
      - "/etc/localtime:/etc/localtime:ro"
    environment:
      - DATABASE_URL=postgresql://app:app_db_pass_val@myapp_db:5432/app
      - AUTH_URL=postgresql://app:{{ APP_URL_TOKEN }}@myapp_db:5432/app
      - RABBITMQ_USERNAME=guest
      - RABBITMQ_PASSWORD=guest
  myapp_db:
    image: postgres:16-alpine
    environment:
      - POSTGRES_PASSWORD=app_db_pass_val
      - DATABASE_PASS=secondary_pass_val
"""
    reader = _make_reader(
        tmp_path,
        metadata={"components": {"myapp": {}}},
        templates={
            "myapp": {
                "docker-compose.template.yml": compose_tpl,
                "template-config/variables.json": json.dumps(
                    {
                        "variables": [
                            {
                                "id": "APP_DATA_DIR",
                                "default": "{{ CONFIG_BASE_PATH }}/myapp/data",
                            },
                            {
                                "id": "APP_URL_TOKEN",
                                "type": "password",
                            },
                        ]
                    }
                ),
            }
        },
    )
    renderer = NixConfigRenderer(component_reader=reader)
    res = renderer.render_components(
        ["myapp"],
        global_vars={
            "APP_URL_TOKEN": "placeholder-url-secret",
            "BAD_EXPR": "{{ unclosed",
            "CHAIN_A": "{{ CHAIN_B }}",
            "CHAIN_B": "{{ CHAIN_C }}",
            "CHAIN_C": "{{ CHAIN_D }}",
            "CHAIN_D": "leaf",
        },
    )
    assert "{{" not in res.nix_content
    assert "/var/lib/njordnix/myapp/data:/data" in res.nix_content
    assert '"/etc/localtime:/etc/localtime:ro"' not in res.nix_content
    assert 'TZ = "Etc/UTC";' in res.nix_content
    assert "app_db_pass_val" not in res.nix_content
    assert "placeholder-url-secret" not in res.nix_content
    assert "secondary_pass_val" not in res.nix_content
    secret_keys = {s.key for s in res.secret_files}
    assert {
        "DATABASE_URL",
        "AUTH_URL",
        "POSTGRES_PASSWORD",
        "DATABASE_PASS",
    }.issubset(secret_keys)


def test_render_auto_gc_defaults_overrides_and_opt_out(tmp_path: Path):
    """Covers lib.mkDefault GC settings, sanitized overrides, and opt-out."""
    reader = _make_reader(
        tmp_path,
        metadata={"components": {"caddy": {}}},
        templates={"caddy": {}},
    )
    renderer = NixConfigRenderer(component_reader=reader)

    default_res = renderer.render_components(["caddy"])
    assert "nix.gc.automatic = lib.mkDefault true;" in default_res.nix_content
    assert 'nix.gc.dates = lib.mkDefault "weekly";' in default_res.nix_content
    assert (
        'nix.gc.options = lib.mkDefault "--delete-older-than 14d";'
        in default_res.nix_content
    )
    assert (
        "nix.settings.auto-optimise-store = lib.mkDefault true;"
        in default_res.nix_content
    )

    custom_res = renderer.render_components(
        ["caddy"],
        global_vars={"NIXOS_GC_RETENTION": "30d", "NIXOS_GC_DATES": "daily"},
    )
    assert 'nix.gc.dates = lib.mkDefault "daily";' in custom_res.nix_content
    assert (
        'nix.gc.options = lib.mkDefault "--delete-older-than 30d";'
        in custom_res.nix_content
    )

    sanitized_res = renderer.render_components(
        ["caddy"],
        global_vars={"NIXOS_GC_RETENTION": "14d;rm", "NIXOS_GC_DATES": "bad;cmd"},
    )
    assert 'nix.gc.dates = lib.mkDefault "weekly";' in sanitized_res.nix_content
    assert (
        'nix.gc.options = lib.mkDefault "--delete-older-than 14d";'
        in sanitized_res.nix_content
    )

    disabled_res = renderer.render_components(
        ["caddy"], global_vars={"NIXOS_AUTO_GC": "false"}
    )
    assert "nix.gc.automatic" not in disabled_res.nix_content
    assert "auto-optimise-store" not in disabled_res.nix_content


def test_render_explicit_nixsvc_and_nixpkg_entries(tmp_path: Path):
    reader = _make_reader(
        tmp_path,
        metadata={"components": {}},
        templates={},
    )
    renderer = NixConfigRenderer(component_reader=reader)
    res = renderer.render_components(
        ["nixsvc:adguardhome", "nixpkg:ripgrep", "nixpkg:emacsPackages.clang-format+"]
    )
    assert res.rendered_components == {
        "nixsvc:adguardhome": "native",
        "nixpkg:ripgrep": "system-package",
        "nixpkg:emacsPackages.clang-format+": "system-package",
    }
    assert res.system_packages == ["emacsPackages.clang-format+", "ripgrep"]
    assert "services.adguardhome.enable = true;" in res.nix_content
    assert "environment.systemPackages = [" in res.nix_content
    assert "pkgs.ripgrep" in res.nix_content
    assert 'pkgs.emacsPackages."clang-format+"' in res.nix_content

    with pytest.raises(FileNotFoundError, match="not found"):
        renderer.render_components(["nixsvc:nonexistent-service"])

    with pytest.raises(ValueError, match="Invalid Nixpkgs attribute path"):
        renderer.render_components(["nixpkg:bad;rm -rf /"])


def test_renderer_uses_sqlite_catalog_from_schema_validator(tmp_path: Path):
    from drivers.nixos_catalog import NixOSCatalog
    from drivers.nixos_schema import NixSchemaValidator
    from drivers.nixos_upstream_sync import build_catalog_db

    db_path = tmp_path / "render_catalog.db"
    build_catalog_db(
        options_data={
            "services.onlyoffice.enable": {
                "type": "boolean",
                "description": "OnlyOffice document server",
            },
            "services.onlyoffice.securityNonceFile": {
                "type": "string",
                "description": "Nonce config file",
            },
            "services.onlyoffice.hostname": {
                "type": "string",
                "default": "localhost",
            },
            "services.onlyoffice.enableExampleServer": {
                "type": "boolean",
                "default": "false",
            },
            "services.onlyoffice.examplePort": {
                "type": "port",
                "default": "null",
            },
            "services.smartd.enable": {"type": "boolean"},
            "services.smartd.extraOptions": {"type": "list of string"},
            "services.customx.enable": {"type": "boolean"},
            "services.customx.graylogServer": {"type": "string"},
        },
        packages_data=None,
        db_path=db_path,
    )
    reader = _make_reader(tmp_path, metadata={"components": {}}, templates={})
    validator = NixSchemaValidator(db_path=db_path)
    renderer = NixConfigRenderer(component_reader=reader, schema_validator=validator)
    res = renderer.render_components(
        ["nixsvc:onlyoffice", "nixsvc:smartd", "nixsvc:customx"],
        global_vars={
            "NIXSVC__customx__graylogServer": "logs.example.com",
            "NIXOS_ALLOW_UNFREE": "false",
        },
    )
    assert res.rendered_components == {
        "nixsvc:onlyoffice": "native",
        "nixsvc:smartd": "native",
        "nixsvc:customx": "native",
    }
    assert 'services.smartd.extraOptions = [ "--quit=never" ];' in res.nix_content
    assert "services.onlyoffice.enable = true;" in res.nix_content
    assert (
        "services.onlyoffice.securityNonceFile = "
        '"/etc/njordnix/service-secrets/onlyoffice/' in res.nix_content
    )
    assert "services.onlyoffice.enableExampleServer = true;" in res.nix_content
    assert "services.onlyoffice.examplePort = 3002;" in res.nix_content
    assert 'services.customx.graylogServer = "logs.example.com";' in res.nix_content
    assert "nixpkgs.config.allowUnfree" not in res.nix_content
    assert 80 in res.firewall_tcp_ports
    assert len(res.secret_files) == 1
    assert res.secret_files[0].group == "onlyoffice"
    assert res.secret_files[0].mode == "0640"
    assert (
        "z /etc/njordnix/service-secrets/onlyoffice/onlyoffice_securityNonceFile "
        "0640 root onlyoffice -" in res.nix_content
    )
    assert res.secret_files[0].content.startswith('set $secure_link_secret "')

    # Covers explicit catalog= and explicit options_path validator paths
    custom_opts = tmp_path / "explicit_opts.json"
    custom_opts.write_text(
        '{"services.customapp.enable": {"type": "boolean"}}', encoding="utf-8"
    )
    explicit_val = NixSchemaValidator(options_path=custom_opts)
    r_explicit_opts = NixConfigRenderer(
        component_reader=reader, schema_validator=explicit_val
    )
    assert r_explicit_opts.catalog.get_service("customapp") is not None

    explicit_cat = NixOSCatalog(options_path=custom_opts)
    r_explicit_cat = NixConfigRenderer(
        component_reader=reader, schema_validator=explicit_val, catalog=explicit_cat
    )
    assert r_explicit_cat.catalog is explicit_cat


def test_openfirewall_auto_default_hardware_and_port_conflict_warnings(tmp_path: Path):
    from drivers.nixos_schema import NixSchemaValidator
    from drivers.nixos_upstream_sync import build_catalog_db

    db_path = tmp_path / "prevent_catalog.db"
    build_catalog_db(
        options_data={
            "services.onlyoffice.enable": {"type": "boolean"},
            "services.onlyoffice.securityNonceFile": {"type": "string"},
            "services.jellyfin.enable": {"type": "boolean"},
            "services.jellyfin.openFirewall": {"type": "boolean", "default": "false"},
            "services.hwtool.enable": {
                "type": "boolean",
                "declarations": ["nixos/modules/services/hardware/hwtool.nix"],
            },
        },
        packages_data=None,
        db_path=db_path,
    )
    reader = _make_reader(
        tmp_path,
        metadata={"components": {"portainer": {"component_version": "lts"}}},
        templates={
            "portainer": {
                "docker-compose.template.yml": """
services:
  portainer:
    image: portainer/portainer-ce:lts
    ports:
      - "9443:9443"
      - "8000:8000"
"""
            }
        },
    )
    renderer = NixConfigRenderer(
        component_reader=reader, schema_validator=NixSchemaValidator(db_path=db_path)
    )
    res = renderer.render_components(
        ["nixsvc:onlyoffice", "nixsvc:jellyfin", "nixsvc:hwtool", "portainer"]
    )
    assert "services.jellyfin.openFirewall = true;" in res.nix_content
    assert any("physical hardware/devices" in w for w in res.warnings)
    assert any("TCP port 8000" in w for w in res.warnings)


def test_renderer_generates_laravel_base64_and_gitlab_auto_secrets(tmp_path: Path):
    from drivers.nixos_schema import NixSchemaValidator
    from drivers.nixos_upstream_sync import build_catalog_db

    db_path = tmp_path / "secrets_catalog.db"
    build_catalog_db(
        options_data={
            "services.bookstack.enable": {"type": "boolean"},
            "services.bookstack.settings.APP_KEY_FILE": {
                "type": "absolute path",
                "description": (
                    'Set using `echo "base64:$(head -c 32 /dev/urandom | base64)"`'
                ),
            },
            "services.gitlab.enable": {"type": "boolean"},
            "services.gitlab.initialRootPasswordFile": {
                "type": "null or absolute path",
                "default": "null",
            },
            "services.gitlab.secrets.secretFile": {
                "type": "null or absolute path",
                "default": "null",
            },
            "services.gitlab.secrets.dbFile": {
                "type": "null or absolute path",
                "default": "null",
            },
            "services.gitlab.secrets.jwsFile": {
                "type": "null or absolute path",
                "default": "null",
                "description": "RSA private key in PEM format",
            },
            "services.gitlab.secrets.otpFile": {
                "type": "null or absolute path",
                "default": "null",
            },
        },
        packages_data=None,
        db_path=db_path,
    )
    reader = _make_reader(tmp_path, metadata={"components": {}}, templates={})
    renderer = NixConfigRenderer(
        component_reader=reader, schema_validator=NixSchemaValidator(db_path=db_path)
    )
    res = renderer.render_components(["nixsvc:bookstack", "nixsvc:gitlab"])
    assert (
        'services.bookstack.settings.APP_KEY_FILE = "'
        '/etc/njordnix/secrets/bookstack_settings.APP_KEY_FILE";' in res.nix_content
    )
    assert (
        'services.gitlab.initialRootPasswordFile = "'
        '/etc/njordnix/secrets/gitlab_initialRootPasswordFile";' in res.nix_content
    )
    assert (
        'services.gitlab.secrets.jwsFile = "'
        '/etc/njordnix/secrets/gitlab_secrets.jwsFile";' in res.nix_content
    )

    sec_map = {sec.key: sec.content for sec in res.secret_files}
    assert sec_map["settings.APP_KEY_FILE"].startswith("base64:")
    assert sec_map["secrets.jwsFile"].startswith("-----BEGIN RSA PRIVATE KEY-----")
    assert len(sec_map["secrets.secretFile"].strip()) == 64

    # Verify firefly-iii group perms, memos openFirewall workaround, and miniflux creds
    db_path2 = tmp_path / "extra_catalog.db"
    build_catalog_db(
        options_data={
            "services.firefly-iii.enable": {"type": "boolean"},
            "services.firefly-iii.settings.APP_KEY_FILE": {"type": "absolute path"},
            "services.memos.enable": {"type": "boolean"},
            "services.memos.openFirewall": {"type": "boolean", "default": "false"},
            "services.miniflux.enable": {"type": "boolean"},
            "services.miniflux.adminCredentialsFile": {
                "type": "null or absolute path",
                "default": "null",
            },
        },
        packages_data=None,
        db_path=db_path2,
    )
    r2 = NixConfigRenderer(
        component_reader=reader, schema_validator=NixSchemaValidator(db_path=db_path2)
    )
    res2 = r2.render_components(
        ["nixsvc:firefly-iii", "nixsvc:memos", "nixsvc:miniflux"]
    )
    assert "services.memos.openFirewall = false;" in res2.nix_content
    assert 5230 in res2.firewall_tcp_ports
    firefly_sec = next(s for s in res2.secret_files if s.component_id == "firefly-iii")
    assert firefly_sec.group == "firefly-iii"
    assert firefly_sec.mode == "0640"
    miniflux_sec = next(s for s in res2.secret_files if s.component_id == "miniflux")
    assert miniflux_sec.content.startswith("ADMIN_USERNAME=admin\nADMIN_PASSWORD=")


def test_renderer_safe_profiles_for_rustdesk_transmission_umami(
    tmp_path: Path,
):
    from drivers.nixos_schema import NixSchemaValidator
    from drivers.nixos_upstream_sync import build_catalog_db

    db_path = tmp_path / "batch3_catalog.db"
    build_catalog_db(
        options_data={
            "services.rustdesk-server.enable": {"type": "boolean"},
            "services.rustdesk-server.signal.relayHosts": {"type": "list of string"},
            "services.transmission.enable": {"type": "boolean"},
            "services.transmission.package": {"type": "package"},
            "services.umami.enable": {"type": "boolean"},
            "services.umami.settings.APP_SECRET_FILE": {
                "type": "null or string",
                "default": "null",
            },
            "services.unfreeapp.enable": {"type": "boolean"},
        },
        packages_data={
            "packages": {
                "unfreeapp": {
                    "pname": "unfreeapp",
                    "version": "1.0",
                    "meta": {"description": "Slow build", "unfree": True},
                }
            }
        },
        db_path=db_path,
    )
    reader = _make_reader(tmp_path, metadata={"components": {}}, templates={})
    renderer = NixConfigRenderer(
        component_reader=reader, schema_validator=NixSchemaValidator(db_path=db_path)
    )
    res = renderer.render_components(
        [
            "nixsvc:rustdesk-server",
            "nixsvc:transmission",
            "nixsvc:umami",
            "nixsvc:unfreeapp",
        ]
    )
    assert 'services.rustdesk-server.signal.relayHosts = [ "127.0.0.1" ];' in (
        res.nix_content
    )
    assert "services.transmission.package = pkgs.transmission_4;" in res.nix_content
    assert (
        'services.umami.settings.APP_SECRET_FILE = "'
        '/etc/njordnix/secrets/umami_settings.APP_SECRET_FILE";' in res.nix_content
    )
    assert any("without a Hydra binary cache" in w for w in res.warnings)
