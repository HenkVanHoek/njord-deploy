# src/drivers/nixos_upstream_sync.py
"""Upstream NixOS channel catalog sync (options.json + nixpkgs packages.json)."""

import json
import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import brotli
import requests

from utils.resource_utils import get_app_data_dir

DEFAULT_NIXOS_CHANNEL = "nixos-25.11"
CHANNELS_BASE_URL = "https://channels.nixos.org"
CHANNEL_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")
SECRET_OPTION_RE = re.compile(
    r"(?:passwordFile|tokenFile|secretFile|secretsFile|secretKeybaseFile|"
    r"nonceFile|passphraseFile|passFile|credentialsFile|environmentFile|"
    r"environmentFiles|keyFile|_KEY_FILE|_SECRET_FILE|dbFile|jwsFile|"
    r"otpFile|saltFile)$",
    re.IGNORECASE,
)

SYSTEM_SERVICE_IDS = {
    "avahi",
    "dbus",
    "desktopManager",
    "displayManager",
    "journald",
    "libinput",
    "logind",
    "openssh",
    "pipewire",
    "printing",
    "pulseaudio",
    "thermald",
    "timesyncd",
    "udev",
    "xserver",
}

CATEGORY_RULES: List[Tuple[str, Tuple[str, ...]]] = [
    ("Web & Proxy", ("web-servers", "caddy", "nginx", "traefik", "haproxy")),
    ("Monitoring", ("monitoring", "grafana", "prometheus", "uptime-kuma", "netdata")),
    ("Security & DNS", ("security", "vaultwarden", "adguard", "dns", "wireguard")),
    ("Databases", ("databases", "postgresql", "mysql", "mariadb", "redis", "sqlite")),
    ("Media", ("multimedia", "jellyfin", "navidrome", "immich", "plex", "ffmpeg")),
    ("Dev & Git", ("forgejo", "gitea", "gitlab", "woodpecker", "ci", "git")),
    ("Home & IoT", ("home-automation", "home-assistant", "mosquitto", "zigbee")),
    ("Productivity", ("web-apps", "nextcloud", "paperless", "syncthing")),
]

PACKAGE_PREFIX_CATEGORIES: List[Tuple[str, str]] = [
    ("python", "Python"),
    ("nodepackages", "Node.js"),
    ("haskellpackages", "Haskell"),
    ("perl", "Perl"),
    ("ruby", "Ruby"),
    ("kdepackages", "Desktop & KDE"),
    ("gnome", "GNOME"),
    ("vimplugins", "Editors & Plugins"),
    ("emacs", "Editors & Plugins"),
]


def resolve_catalog_db_path(db_path: Optional[Path] = None) -> Path:
    """Resolves SQLite path for synced upstream NixOS catalog storage."""
    if db_path is not None:
        return Path(db_path)
    env_db = os.environ.get("NJORD_NIXOS_CATALOG_DB", "").strip()
    if env_db:
        return Path(env_db)
    env_dir = os.environ.get("NJORD_NIXOS_CACHE_DIR", "").strip()
    if env_dir:
        return Path(env_dir) / "catalog.db"
    return get_app_data_dir() / "nixos" / "catalog.db"


def validate_channel(channel: Optional[str] = None) -> str:
    """Validates and normalizes a NixOS release channel identifier."""
    candidate = (
        channel
        or os.environ.get("NJORD_NIXOS_CHANNEL", "").strip()
        or DEFAULT_NIXOS_CHANNEL
    ).strip()
    if not CHANNEL_PATTERN.fullmatch(candidate) or ".." in candidate:
        raise ValueError(f"Invalid NixOS channel identifier: '{candidate}'")
    return candidate


def decode_json_payload(raw_bytes: bytes) -> Any:
    """Decodes UTF-8 JSON payloads, decompressing raw Brotli bytes if needed."""
    try:
        return json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        try:
            decompressed = brotli.decompress(raw_bytes)
            return json.loads(decompressed.decode("utf-8"))
        except Exception as exc:
            raise ValueError(f"Failed to decode NixOS JSON payload: {exc}") from exc


def extract_option_description(raw_desc: Any) -> str:
    """Normalizes string or markdown-wrapper NixOS option descriptions."""
    if isinstance(raw_desc, dict):
        return str(raw_desc.get("text") or "").strip()
    return str(raw_desc or "").strip()


def extract_option_default(raw_default: Any) -> Any:
    """Normalizes primitive or literalExpression NixOS option defaults."""
    if isinstance(raw_default, dict) and "_type" in raw_default:
        return str(raw_default.get("text") or "").strip()
    return raw_default


def infer_service_category(
    service_id: str, declarations: List[str], description: str, is_system: bool
) -> str:
    """Infers recognizable category from NixOS module declarations and name."""
    if is_system:
        return "System"
    haystack = " ".join([service_id, *declarations, description]).lower()
    for cat_name, keywords in CATEGORY_RULES:
        if any(kw in haystack for kw in keywords):
            return cat_name
    return "Other"


def infer_package_category(attr_path: str, description: str) -> str:
    """Infers a human-friendly category for a Nixpkgs attribute path."""
    lower_attr = attr_path.lower()
    for prefix, cat_name in PACKAGE_PREFIX_CATEGORIES:
        if lower_attr.startswith(prefix):
            return cat_name
    haystack = f"{lower_attr} {description.lower()}"
    for cat_name, keywords in CATEGORY_RULES:
        if any(kw in haystack for kw in keywords):
            return cat_name
    return "CLI & Utilities"


def format_license(raw_license: Any) -> str:
    """Normalizes Nixpkgs meta.license string, dict, or list."""
    if isinstance(raw_license, str):
        return raw_license.strip()
    if isinstance(raw_license, dict):
        return str(
            raw_license.get("shortName")
            or raw_license.get("spdxId")
            or raw_license.get("fullName")
            or ""
        ).strip()
    if isinstance(raw_license, list):
        parts = [format_license(item) for item in raw_license]
        return ", ".join(part for part in parts if part)
    return ""


def _parse_options_rows(
    options_data: Dict[str, Any],
) -> Tuple[
    List[Tuple[str, str, str, str, str, str, str, int]],
    List[Tuple[str, str, str, str, int, str, int, str]],
]:
    """Transforms options.json dict into SQLite rows for options and service_modules."""
    grouped: Dict[str, List[Tuple[str, Dict[str, Any]]]] = {}
    option_rows: List[Tuple[str, str, str, str, str, str, str, int]] = []

    for opt_key, opt_meta in options_data.items():
        if not isinstance(opt_key, str) or not isinstance(opt_meta, dict):
            continue
        desc = extract_option_description(opt_meta.get("description"))
        default_val = extract_option_default(opt_meta.get("default"))
        decl_raw = opt_meta.get("declarations", [])
        decls = [str(d) for d in decl_raw] if isinstance(decl_raw, list) else []
        opt_type = str(opt_meta.get("type") or "unspecified")

        svc_id = ""
        short_name = ""
        is_secret = 0
        parts = opt_key.split(".")
        if opt_key.startswith("services.") and len(parts) >= 3:
            _, svc_id, *rest = parts
            short_name = ".".join(rest)
            is_secret = int(bool(SECRET_OPTION_RE.search(short_name)))
            grouped.setdefault(svc_id, []).append(
                (opt_key, {**opt_meta, "_short": short_name})
            )

        option_rows.append(
            (
                opt_key,
                svc_id,
                short_name,
                opt_type,
                json.dumps(default_val),
                desc,
                json.dumps(decls),
                is_secret,
            )
        )

    module_rows: List[Tuple[str, str, str, str, int, str, int, str]] = []
    for svc_id, entries in sorted(grouped.items()):
        enable_entry = next(
            (meta for _, meta in entries if meta["_short"] == "enable"), None
        )
        if enable_entry is None:
            continue
        decl_raw = enable_entry.get("declarations", [])
        decls = [str(d) for d in decl_raw] if isinstance(decl_raw, list) else []
        description = extract_option_description(enable_entry.get("description"))
        is_system = svc_id in SYSTEM_SERVICE_IDS or any(
            marker in decl
            for decl in decls
            for marker in ("/x11/", "/printing/", "/hardware/")
        )
        category = infer_service_category(svc_id, decls, description, is_system)
        secret_opts = sorted(
            {
                str(meta["_short"])
                for _, meta in entries
                if SECRET_OPTION_RE.search(str(meta["_short"]))
            }
        )
        module_rows.append(
            (
                svc_id,
                f"services.{svc_id}",
                description,
                category,
                int(is_system),
                json.dumps(decls),
                len(entries),
                json.dumps(secret_opts),
            )
        )
    return option_rows, module_rows


def _parse_package_rows(
    packages_data: Dict[str, Any],
) -> List[Tuple[str, str, str, str, str, str, int, int, str]]:
    """Transforms packages.json dict into SQLite rows for packages."""
    raw_packages = packages_data.get("packages", packages_data)
    if not isinstance(raw_packages, dict):
        raise ValueError("Nixpkgs packages.json 'packages' must be a JSON object.")

    pkg_rows: List[Tuple[str, str, str, str, str, str, int, int, str]] = []
    for attr_path, pkg_meta in raw_packages.items():
        if not isinstance(attr_path, str) or not isinstance(pkg_meta, dict):
            continue
        meta = pkg_meta.get("meta")
        meta_dict = meta if isinstance(meta, dict) else {}
        pname = str(pkg_meta.get("pname") or attr_path.rsplit(".", 1)[-1])
        version = str(pkg_meta.get("version") or "")
        description = str(meta_dict.get("description") or "").strip()
        homepage = str(meta_dict.get("homepage") or "").strip()
        license_str = format_license(meta_dict.get("license"))
        broken = int(bool(meta_dict.get("broken", False)))
        unfree = int(bool(meta_dict.get("unfree", False)))
        category = infer_package_category(attr_path, description)
        pkg_rows.append(
            (
                attr_path,
                pname,
                version,
                description,
                homepage,
                license_str,
                broken,
                unfree,
                category,
            )
        )
    return pkg_rows


def _create_schema(conn: sqlite3.Connection) -> None:
    """Initializes SQLite tables and FTS5 indexes in target database."""
    conn.executescript(
        """
        CREATE TABLE catalog_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE options (
            name TEXT PRIMARY KEY,
            service_id TEXT NOT NULL,
            short_name TEXT NOT NULL,
            option_type TEXT NOT NULL,
            default_json TEXT NOT NULL,
            description TEXT NOT NULL,
            declarations_json TEXT NOT NULL,
            is_secret_file INTEGER NOT NULL
        );
        CREATE INDEX idx_options_service ON options(service_id);
        CREATE TABLE service_modules (
            service_id TEXT PRIMARY KEY,
            option_prefix TEXT NOT NULL,
            description TEXT NOT NULL,
            category TEXT NOT NULL,
            is_system INTEGER NOT NULL,
            declarations_json TEXT NOT NULL,
            option_count INTEGER NOT NULL,
            secret_options_json TEXT NOT NULL
        );
        CREATE INDEX idx_service_modules_sys_cat
            ON service_modules(is_system, category);
        CREATE TABLE packages (
            attr_path TEXT PRIMARY KEY,
            pname TEXT NOT NULL,
            version TEXT NOT NULL,
            description TEXT NOT NULL,
            homepage TEXT NOT NULL,
            license TEXT NOT NULL,
            broken INTEGER NOT NULL,
            unfree INTEGER NOT NULL,
            category TEXT NOT NULL
        );
        CREATE INDEX idx_packages_category ON packages(category);
        CREATE VIRTUAL TABLE packages_fts USING fts5(
            attr_path,
            pname,
            description,
            content='packages',
            content_rowid='rowid'
        );
        """
    )


def build_catalog_db(
    options_data: Dict[str, Any],
    packages_data: Optional[Dict[str, Any]],
    db_path: Path,
    channel: str = DEFAULT_NIXOS_CHANNEL,
) -> Dict[str, Any]:
    """Builds atomic SQLite index for NixOS options, services, and Nixpkgs."""
    if not isinstance(options_data, dict):
        raise ValueError("NixOS options.json must be a JSON object.")
    if packages_data is not None and not isinstance(packages_data, dict):
        raise ValueError("Nixpkgs packages.json must be a JSON object.")

    option_rows, module_rows = _parse_options_rows(options_data)
    pkg_rows = _parse_package_rows(packages_data) if packages_data is not None else []

    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = db_path.with_suffix(".db.tmp")
    tmp_path.unlink(missing_ok=True)
    synced_at = datetime.now(timezone.utc).isoformat()

    conn = sqlite3.connect(str(tmp_path))
    try:
        conn.execute("PRAGMA journal_mode=OFF")
        conn.execute("PRAGMA synchronous=OFF")
        _create_schema(conn)
        conn.executemany(
            "INSERT INTO options VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            option_rows,
        )
        conn.executemany(
            "INSERT INTO service_modules VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            module_rows,
        )
        if pkg_rows:
            conn.executemany(
                "INSERT INTO packages VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                pkg_rows,
            )
            conn.execute("INSERT INTO packages_fts(packages_fts) VALUES ('rebuild')")

        meta_entries = [
            ("channel", channel),
            ("synced_at", synced_at),
            ("options_count", str(len(option_rows))),
            ("service_modules_count", str(len(module_rows))),
            ("packages_count", str(len(pkg_rows))),
            ("source", f"{channel}/options.json"),
        ]
        conn.executemany("INSERT INTO catalog_meta VALUES (?, ?)", meta_entries)
        conn.commit()
    except Exception:
        conn.close()
        tmp_path.unlink(missing_ok=True)
        raise
    conn.close()
    os.replace(tmp_path, db_path)

    return {
        "channel": channel,
        "synced_at": synced_at,
        "options_count": len(option_rows),
        "service_modules_count": len(module_rows),
        "packages_count": len(pkg_rows),
        "db_path": str(db_path),
    }


def sync_upstream_catalog(
    channel: Optional[str] = None,
    db_path: Optional[Path] = None,
    include_packages: bool = True,
    timeout: int = 60,
    http_get: Optional[Any] = None,
) -> Dict[str, Any]:
    """Downloads upstream options.json.br / packages.json.br and builds SQLite index."""
    valid_channel = validate_channel(channel)
    target_db = resolve_catalog_db_path(db_path)
    getter = http_get or requests.get

    opts_url = f"{CHANNELS_BASE_URL}/{valid_channel}/options.json.br"
    opts_resp = getter(opts_url, timeout=timeout)
    opts_resp.raise_for_status()
    options_data = decode_json_payload(opts_resp.content)

    packages_data: Optional[Dict[str, Any]] = None
    if include_packages:
        pkgs_url = f"{CHANNELS_BASE_URL}/{valid_channel}/packages.json.br"
        pkgs_resp = getter(pkgs_url, timeout=timeout)
        pkgs_resp.raise_for_status()
        packages_data = decode_json_payload(pkgs_resp.content)

    return build_catalog_db(
        options_data=options_data,
        packages_data=packages_data,
        db_path=target_db,
        channel=valid_channel,
    )
