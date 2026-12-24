# tests/drivers/test_nixos_catalog.py
"""Unit tests for NixOSCatalog (options.json parser, facets, pagination)."""

import json
from pathlib import Path

import pytest

from drivers import NixOSCatalog
from drivers.nixos_catalog import NixOSServiceModule


def test_nixos_catalog_loads_default_subset_and_filters_system_services():
    catalog = NixOSCatalog()
    res = catalog.search()
    ids = {item["service_id"] for item in res["items"]}
    assert "caddy" in ids
    assert "vaultwarden" in ids
    assert "forgejo" in ids
    assert "xserver" not in ids
    assert "printing" not in ids
    assert res["total"] >= 14
    assert "Web & Proxy" in res["categories"]

    res_with_sys = catalog.search(include_system=True)
    sys_ids = {item["service_id"] for item in res_with_sys["items"]}
    assert "xserver" in sys_ids
    assert "printing" in sys_ids
    assert "System" in res_with_sys["categories"]


def test_nixos_catalog_search_category_and_pagination():
    catalog = NixOSCatalog()
    q_res = catalog.search(query="vaultwarden")
    assert q_res["total"] == 1
    item = q_res["items"][0]
    assert item["option_prefix"] == "services.vaultwarden"
    assert "environmentFile" in item["secret_options"]
    assert any(o["short_name"] == "enable" for o in item["options"])

    cat_res = catalog.search(category="Web & Proxy")
    cat_ids = {m["service_id"] for m in cat_res["items"]}
    assert {"caddy", "nginx", "traefik"}.issubset(cat_ids)

    page1 = catalog.search(page=1, page_size=4)
    page2 = catalog.search(page=2, page_size=4)
    assert len(page1["items"]) == 4
    assert page1["total_pages"] >= 4
    assert page1["items"][0]["service_id"] != page2["items"][0]["service_id"]


def test_nixos_catalog_env_override_and_edge_cases(tmp_path: Path, monkeypatch):
    missing = tmp_path / "missing.json"
    with pytest.raises(FileNotFoundError):
        NixOSCatalog(options_path=missing)

    bad_json = tmp_path / "bad.json"
    bad_json.write_text(json.dumps(["not", "a", "dict"]), encoding="utf-8")
    with pytest.raises(ValueError, match="JSON object"):
        NixOSCatalog(options_path=bad_json)

    custom_json = tmp_path / "custom_options.json"
    custom_json.write_text(
        json.dumps(
            {
                "notServices.foo.enable": {"type": "boolean"},
                "services.badentry": "not-a-dict",
                "services.short": {"type": "boolean"},
                "services.noenable.port": {"type": "int"},
                "services.customapp.enable": {
                    "type": "boolean",
                    "description": "Custom standalone server app",
                    "declarations": "not-a-list",
                },
                "services.customapp.port": {"type": "int", "default": 9000},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("NJORD_NIXOS_OPTIONS_PATH", str(custom_json))
    catalog = NixOSCatalog()
    assert catalog.get_service("noenable") is None
    mod = catalog.get_service("customapp")
    assert mod is not None
    assert mod.category == "Other"
    assert mod.declarations == []
    assert catalog.get_sync_status()["synced"] is False
    assert catalog.get_package("ripgrep") is None
    assert catalog.search_packages()["synced"] is False


def test_nixos_catalog_sqlite_services_and_packages(tmp_path: Path):
    from drivers.nixos_upstream_sync import build_catalog_db

    db_path = tmp_path / "catalog.db"
    build_catalog_db(
        options_data={
            "services.caddy.enable": {
                "type": "boolean",
                "description": "Caddy web server",
                "declarations": ["nixos/modules/services/web-servers/caddy.nix"],
            },
            "services.caddy.email": {"type": "string", "default": ""},
            "services.forgejo.enable": {
                "type": "boolean",
                "description": "Forgejo git forge",
            },
            "services.xserver.enable": {
                "type": "boolean",
                "description": "X window server",
            },
        },
        packages_data={
            "packages": {
                "ripgrep": {
                    "pname": "ripgrep",
                    "version": "15.1.0",
                    "meta": {"description": "Fast search CLI"},
                },
                "vscode": {
                    "pname": "vscode",
                    "version": "1.95.0",
                    "meta": {
                        "description": "Unfree editor",
                        "unfree": True,
                        "license": "unfree",
                    },
                },
                "broken-pkg": {
                    "pname": "broken-pkg",
                    "version": "0.1",
                    "meta": {"description": "Broken pkg", "broken": True},
                },
            }
        },
        db_path=db_path,
        channel="nixos-25.11",
    )

    catalog = NixOSCatalog(db_path=db_path)
    status = catalog.get_sync_status()
    assert status["synced"] is True
    assert status["packages_count"] == 3

    svc_res = catalog.search(query="caddy", category="Web & Proxy")
    assert svc_res["total"] == 1
    assert svc_res["items"][0]["service_id"] == "caddy"
    assert "xserver" not in {
        m["service_id"] for m in catalog.search(include_system=False)["items"]
    }
    assert "xserver" in {
        m["service_id"] for m in catalog.search(include_system=True)["items"]
    }

    mod = catalog.get_service("caddy")
    assert mod is not None
    assert len(mod.options) == 2
    assert mod.to_dict()["is_verified"] is True
    assert mod.to_dict()["is_hardware_dependent"] is False
    hw_mod = NixOSServiceModule(
        service_id="fprintd",
        option_prefix="services.fprintd",
        description="Fingerprint daemon",
        category="Hardware",
        is_system=False,
        declarations=["nixos/modules/services/hardware/fprintd.nix"],
    )
    assert hw_mod.to_dict()["is_hardware_dependent"] is True
    assert hw_mod.to_dict()["is_verified"] is False
    assert catalog.get_service("missing") is None

    pkg = catalog.get_package("ripgrep")
    assert pkg is not None and pkg.version == "15.1.0"
    assert catalog.get_package("missing") is None

    fts_res = catalog.search_packages(query="ripgrep")
    assert fts_res["total"] == 1
    assert fts_res["items"][0]["component_id"] == "nixpkg:ripgrep"

    # Non-alphanumeric query falls back to LIKE safely; empty query lists all non-broken
    all_pkgs = catalog.search_packages(query="", category="CLI & Utilities")
    assert all_pkgs["total"] == 2
    no_unfree = catalog.search_packages(query="...", include_unfree=False)
    assert no_unfree["total"] == 0
    with_broken = catalog.search_packages(include_broken=True)
    assert with_broken["total"] == 3

    # Verified registry loading (list, corrupt fallback) & SQLite verified_only
    from drivers.nixos_catalog import load_verified_nixsvc_ids

    reg_list = tmp_path / "verified_list.json"
    reg_list.write_text('["forgejo", ""]', encoding="utf-8")
    assert "forgejo" in load_verified_nixsvc_ids(reg_list)

    reg_bad = tmp_path / "verified_bad.json"
    reg_bad.write_text("{corrupt-json", encoding="utf-8")
    assert "caddy" in load_verified_nixsvc_ids(reg_bad)

    cat_reg = NixOSCatalog(db_path=db_path, verified_path=reg_list)
    ver_res = cat_reg.search(verified_only=True)
    assert "caddy" in {m["service_id"] for m in ver_res["items"]}
    assert "forgejo" in {m["service_id"] for m in ver_res["items"]}

    subset_ver = NixOSCatalog(verified_path=reg_list).search(verified_only=True)
    assert "caddy" in {m["service_id"] for m in subset_ver["items"]}


def test_required_options_includes_ungated_suboptions_and_skips_gated(tmp_path: Path):
    from drivers.nixos_upstream_sync import SECRET_OPTION_RE, build_catalog_db

    db_path = tmp_path / "subopts.db"
    build_catalog_db(
        options_data={
            "services.bookstack.enable": {"type": "boolean"},
            "services.bookstack.settings.APP_KEY_FILE": {
                "type": "absolute path",
                "description": 'echo "base64:$(head -c 32 /dev/urandom | base64)"',
            },
            "services.bookstack.nginx.sslCertificateKey": {"type": "absolute path"},
            "services.demo.enable": {"type": "boolean"},
            "services.demo.tailscaleAuth.enable": {
                "type": "boolean",
                "default": "false",
            },
            "services.demo.tailscaleAuth.group": {"type": "string"},
        },
        packages_data=None,
        db_path=db_path,
    )
    cat = NixOSCatalog(db_path=db_path)
    bookstack = cat.get_service("bookstack")
    assert bookstack is not None
    req_names = [o.short_name for o in bookstack.get_required_options()]
    assert req_names == ["settings.APP_KEY_FILE"]
    assert SECRET_OPTION_RE.search("settings.APP_KEY_FILE") is not None

    demo = cat.get_service("demo")
    assert demo is not None
    assert demo.get_required_options() == []
