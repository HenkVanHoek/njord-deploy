# src/drivers/nixos_renderer_models.py
"""Data models, catalog profile tables, and formatting helpers for NixOS rendering."""

from __future__ import annotations

import base64
import re
import secrets as _secrets
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from drivers.nixos_catalog import NixOSOption

SECRET_KEY_PATTERN = re.compile(
    r"(password|passwd|(?:^|_)pass$|secret|token|api_key|apikey|private_key)",
    re.IGNORECASE,
)
COMPOSE_ENV_VAR_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?:(:?-)([^}]*))?\}")
NIXPKG_ATTR_PATTERN = re.compile(r"^[A-Za-z0-9_+'-]+(?:\.[A-Za-z0-9_+'-]+)*$")
NIX_IDENT_SEG_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_'-]*$")
GC_RETENTION_PATTERN = re.compile(r"^[0-9]+[dhms]$")
GC_DATES_PATTERN = re.compile(r"^[A-Za-z0-9_.*:/,\-\s]+$")

NJORDNIX_CREDENTIAL_DIR = "/etc/njordnix/secrets"
NJORDNIX_SERVICE_CREDENTIAL_DIR = "/etc/njordnix/service-secrets"
DEFAULT_DATA_ROOT = "/var/lib/njordnix"

_CATALOG_DEFAULT_TCP_PORTS: Dict[str, List[int]] = {
    "memos": [5230],
    "onlyoffice": [80],
}
_CATALOG_INTERNAL_PORTS: Dict[str, List[int]] = {"onlyoffice": [8000]}
_CATALOG_SAFE_DEFAULTS: Dict[str, Dict[str, Any]] = {
    "memos": {"openFirewall": False},
    "onlyoffice": {"enableExampleServer": True, "examplePort": 3002},
    "rustdesk-server": {"signal.relayHosts": ["127.0.0.1"]},
    "smartd": {"extraOptions": ["--quit=never"]},
}
_CATALOG_EXTRA_LINES: Dict[str, Tuple[Tuple[str, str], ...]] = {
    "transmission": (
        ("package", "  services.transmission.package = pkgs.transmission_4;"),
    ),
}
_CATALOG_SERVICE_SECRET_GROUPS: Dict[str, str] = {
    "firefly-iii": "firefly-iii",
    "onlyoffice": "onlyoffice",
}
_CATALOG_AUTO_SECRETS: Dict[str, Tuple[str, ...]] = {
    "gitlab": (
        "initialRootPasswordFile",
        "secrets.secretFile",
        "secrets.dbFile",
        "secrets.jwsFile",
        "secrets.otpFile",
        "secrets.activeRecordPrimaryKeyFile",
        "secrets.activeRecordDeterministicKeyFile",
        "secrets.activeRecordSaltFile",
    ),
    "miniflux": ("adminCredentialsFile",),
    "umami": ("settings.APP_SECRET_FILE",),
}


@dataclass(frozen=True)
class NixSecretFile:
    """Represents a secret file deployed via SFTP under /etc/njordnix/secrets."""

    component_id: str
    key: str
    remote_path: str
    content: str
    owner: str = "root"
    group: str = "root"
    mode: str = "0600"


@dataclass
class NixRenderResult:
    """Result of rendering components into a managed NixOS configuration."""

    nix_content: str
    secret_files: List[NixSecretFile] = field(default_factory=list)
    rendered_components: Dict[str, str] = field(default_factory=dict)
    firewall_tcp_ports: List[int] = field(default_factory=list)
    firewall_udp_ports: List[int] = field(default_factory=list)
    volume_dirs: List[str] = field(default_factory=list)
    oci_containers: Dict[str, List[str]] = field(default_factory=dict)
    system_packages: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


def _sanitize_identifier(raw: str) -> str:
    """Sanitizes an identifier for safe Nix attribute names and secret paths."""
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw.strip())
    return cleaned.strip("._") or "app"


def _nix_escape_str(value: str) -> str:
    """Escapes a Python string for safe embedding in a Nix double-quoted string."""
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("${", "\\${")
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


def _format_nix_str_list(items: List[str], indent: int = 8) -> str:
    """Formats a list of strings as a Nix list literal."""
    if not items:
        return "[ ]"
    pad = " " * indent
    inner_pad = " " * (indent + 2)
    lines = ["["]
    for item in items:
        lines.append(f"{inner_pad}{_nix_escape_str(item)}")
    lines.append(f"{pad}]")
    return "\n".join(lines)


def _format_nixpkg_ref(attr_path: str) -> str:
    """Formats a validated Nixpkgs attribute path as a safe pkgs.<attr> expression."""
    formatted_segments = [
        seg if NIX_IDENT_SEG_RE.fullmatch(seg) else _nix_escape_str(seg)
        for seg in attr_path.split(".")
    ]
    return "pkgs." + ".".join(formatted_segments)


def _format_nix_int_list(items: List[int]) -> str:
    """Formats a sorted unique list of integers as an inline Nix list."""
    unique_sorted = sorted(set(items))
    return "[ " + " ".join(str(num) for num in unique_sorted) + " ]"


def secret_remote_path(component_id: str, key: str, group: str = "root") -> str:
    """Builds remote SFTP path under NjordNix secret directories."""
    safe_comp = _sanitize_identifier(component_id)
    safe_key = _sanitize_identifier(key)
    if group != "root":
        safe_group = _sanitize_identifier(group)
        return f"{NJORDNIX_SERVICE_CREDENTIAL_DIR}/{safe_group}/{safe_comp}_{safe_key}"
    return f"{NJORDNIX_CREDENTIAL_DIR}/{safe_comp}_{safe_key}"


def parse_port_mapping(port_entry: str) -> Tuple[Optional[int], str]:
    """Extracts host port integer and protocol ('tcp'|'udp') from mapping."""
    raw = str(port_entry).strip()
    proto = "tcp"
    if raw.lower().endswith("/udp"):
        proto = "udp"
        raw = raw[:-4]
    elif raw.lower().endswith("/tcp"):
        raw = raw[:-4]
    parts = raw.split(":")
    host_part = parts[-2] if len(parts) >= 2 else parts[0]
    try:
        port_num = int(host_part)
        if 1 <= port_num <= 65535:
            return port_num, proto
    except ValueError:
        return None, proto
    return None, proto


def generate_rsa_private_pem() -> str:
    """Generates a 2048-bit RSA private key in PEM PKCS#1 format."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem_bytes = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    )
    return pem_bytes.decode("ascii").rstrip("\n")


def generate_secret_value(opt_key: str, opt_meta: Optional[NixOSOption] = None) -> str:
    """Generates a module-compatible secret value from NixOS option metadata."""
    lower_key = opt_key.lower()
    desc = (opt_meta.description if opt_meta else "").lower()
    if lower_key.endswith("jwsfile") or ("rsa private key" in desc and "pem" in desc):
        return generate_rsa_private_pem()
    if lower_key.endswith("admincredentialsfile"):
        return f"ADMIN_USERNAME=admin\nADMIN_PASSWORD={_secrets.token_urlsafe(24)}\n"
    if "base64:" in desc or lower_key.endswith(("app_key_file", "appkeyfile")):
        return "base64:" + base64.b64encode(_secrets.token_bytes(32)).decode("ascii")
    if lower_key.endswith(
        (
            "secretkeybasefile",
            "secretfile",
            "dbfile",
            "otpfile",
            "saltfile",
            "primarykeyfile",
            "deterministickeyfile",
        )
    ):
        return _secrets.token_hex(32)
    return _secrets.token_urlsafe(24)


def format_nix_value(value: Any) -> str:
    """Serializes a Python scalar or list value into valid Nix syntax."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, list):
        return "[ " + " ".join(_nix_escape_str(str(v)) for v in value) + " ]"
    return _nix_escape_str(str(value))


def build_gc_footer_lines(vars_dict: Dict[str, Any]) -> List[str]:
    """Builds conflict-safe lib.mkDefault Nix GC, store, and unfree lines."""
    lines: List[str] = []
    raw_unfree = vars_dict.get("NIXOS_ALLOW_UNFREE", True)
    allow_unfree = (
        raw_unfree.strip().lower() not in ("0", "false", "no", "off")
        if isinstance(raw_unfree, str)
        else bool(raw_unfree)
    )
    if allow_unfree:
        lines.append("  nixpkgs.config.allowUnfree = lib.mkDefault true;")

    raw_enabled = vars_dict.get("NIXOS_AUTO_GC", True)
    enabled = (
        raw_enabled.strip().lower() not in ("0", "false", "no", "off")
        if isinstance(raw_enabled, str)
        else bool(raw_enabled)
    )
    if not enabled:
        return lines

    raw_retention = str(vars_dict.get("NIXOS_GC_RETENTION") or "14d").strip()
    retention = (
        raw_retention if GC_RETENTION_PATTERN.fullmatch(raw_retention) else "14d"
    )
    raw_dates = str(vars_dict.get("NIXOS_GC_DATES") or "weekly").strip()
    dates = (
        raw_dates if raw_dates and GC_DATES_PATTERN.fullmatch(raw_dates) else "weekly"
    )
    lines.extend(
        [
            "  nix.gc.automatic = lib.mkDefault true;",
            f"  nix.gc.dates = lib.mkDefault {_nix_escape_str(dates)};",
            (
                "  nix.gc.options = lib.mkDefault "
                f"{_nix_escape_str(f'--delete-older-than {retention}')};"
            ),
            "  nix.settings.auto-optimise-store = lib.mkDefault true;",
        ]
    )
    return lines
