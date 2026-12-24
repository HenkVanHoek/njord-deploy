# src/drivers/nixos_renderer.py
"""Two-stage NixOS configuration renderer (Native modules + OCI fallback)."""

import base64
import logging
import re
import secrets as _secrets
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import yaml
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jinja2 import Environment, select_autoescape

from drivers.nixos_catalog import (
    HARDWARE_DECLARATION_RE,
    SECRET_OPTION_RE,
    NixOSCatalog,
    NixOSOption,
    NixOSServiceModule,
)
from drivers.nixos_schema import NixSchemaValidationError, NixSchemaValidator

logger = logging.getLogger(__name__)

SECRET_KEY_PATTERN = re.compile(
    r"(password|passwd|(?:^|_)pass$|secret|token|api_key|apikey|private_key)",
    re.IGNORECASE,
)
COMPOSE_ENV_VAR_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?:(:?-)([^}]*))?\}")
NIXPKG_ATTR_PATTERN = re.compile(r"^[A-Za-z0-9_+'-]+(?:\.[A-Za-z0-9_+'-]+)*$")
NIX_IDENT_SEG_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_'-]*$")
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


class NixConfigRenderer:
    """Renders NjordDeploy components into /etc/nixos/njordnix-apps.nix.

    Stage A (Native): Renders components with a registered NixOS module mapping
    directly to ``services.<app>.*`` options.
    Stage B (Fallback): Translates ``docker-compose.template.yml`` services into
    ``virtualisation.oci-containers.containers.<name>`` with Podman as default.
    """

    _GC_RETENTION_PATTERN = re.compile(r"^[0-9]+[dhms]$")
    _GC_DATES_PATTERN = re.compile(r"^[A-Za-z0-9_.*:/,\-\s]+$")

    def __init__(
        self,
        component_reader: Any,
        schema_validator: Optional[NixSchemaValidator] = None,
        oci_backend: str = "podman",
        catalog: Optional[NixOSCatalog] = None,
    ):
        self.reader = getattr(component_reader, "reader", component_reader)
        self.validator = schema_validator or NixSchemaValidator()
        if catalog is not None:
            self.catalog = catalog
        elif getattr(self.validator, "used_explicit_options_path", False):
            self.catalog = NixOSCatalog(options_path=self.validator.options_path)
        else:
            self.catalog = NixOSCatalog(
                db_path=getattr(self.validator, "db_path", None)
            )
        self.oci_backend = (
            oci_backend if oci_backend in ("podman", "docker") else "podman"
        )
        self._native_handlers: Dict[
            str,
            Callable[
                [str, Dict[str, Any], List[Dict[str, Any]]],
                Tuple[List[str], List[NixSecretFile], List[int], List[int]],
            ],
        ] = {
            "caddy": self._render_native_caddy,
            "uptime-kuma": self._render_native_uptime_kuma,
        }

    def has_native_mapping(self, component_id: str) -> bool:
        """Returns True if component has a native NixOS module mapping."""
        return component_id in self._native_handlers

    def _build_component_context(
        self,
        component_id: str,
        global_vars: Dict[str, Any],
    ) -> Tuple[Dict[str, Any], List[Dict[str, Any]], Set[str]]:
        """Builds Jinja/render context, variables metadata, and secret var IDs."""
        variables = self.reader.get_component_variables(component_id)
        context: Dict[str, Any] = {
            "DATA_ROOT": DEFAULT_DATA_ROOT,
            "CONFIG_BASE_PATH": DEFAULT_DATA_ROOT,
            "STORAGE_BASE_PATH": DEFAULT_DATA_ROOT,
            "CONTAINER_ENGINE": self.oci_backend,
            "TARGET_MODE": "vm",
            "component_id": component_id,
            "component_version": "latest",
            "image_name": "",
            "traefik_labels_yaml": "",
        }
        details = self.reader.get_component_details(component_id)
        if isinstance(details, dict):
            context["component_version"] = (
                details.get("component_version")
                or details.get("default_version")
                or context["component_version"]
            )
            if details.get("image_name"):
                context["image_name"] = details["image_name"]

        secret_var_ids: Set[str] = set()
        dotenv_map = global_vars.get("DOTENV", {})
        if not isinstance(dotenv_map, dict):
            dotenv_map = {}

        for var in variables:
            if not isinstance(var, dict) or "id" not in var:
                continue
            var_id = str(var["id"])
            is_secret = (
                var.get("type") == "password"
                or var.get("source") == "dotenv"
                or bool(SECRET_KEY_PATTERN.search(var_id))
            )
            if is_secret:
                secret_var_ids.add(var_id)
            default_val = var.get("default", "")
            if var_id in global_vars:
                context[var_id] = global_vars[var_id]
            elif var_id in dotenv_map:
                context[var_id] = dotenv_map[var_id]
            elif isinstance(default_val, str) and "{{ DOTENV." in default_val:
                context[var_id] = ""
            else:
                context[var_id] = default_val

        for key, val in global_vars.items():
            if key != "DOTENV":
                context[key] = val

        # Resolve nested Jinja2 defaults (e.g. {{ CONFIG_BASE_PATH }})
        for _ in range(3):
            changed = False
            for k, v in list(context.items()):
                if (
                    isinstance(v, str)
                    and "{{" in v
                    and "{{ DOTENV." not in v
                    and k not in secret_var_ids
                ):
                    # noinspection PyBroadException
                    try:
                        jinja_env = Environment(
                            autoescape=select_autoescape(["html", "xml"])
                        )
                        rendered_v = jinja_env.from_string(v).render(**context)
                        if rendered_v != v:
                            context[k] = rendered_v
                            changed = True
                    except Exception:  # nosec B110
                        pass
            if not changed:
                break

        return context, variables, secret_var_ids

    @staticmethod
    def _secret_remote_path(component_id: str, key: str, group: str = "root") -> str:
        """Builds remote SFTP path under NjordNix secret directories."""
        safe_comp = _sanitize_identifier(component_id)
        safe_key = _sanitize_identifier(key)
        if group != "root":
            safe_group = _sanitize_identifier(group)
            return (
                f"{NJORDNIX_SERVICE_CREDENTIAL_DIR}/{safe_group}/{safe_comp}_{safe_key}"
            )
        return f"{NJORDNIX_CREDENTIAL_DIR}/{safe_comp}_{safe_key}"

    @staticmethod
    def _parse_port_mapping(port_entry: str) -> Tuple[Optional[int], str]:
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

    def _render_native_caddy(
        self,
        component_id: str,
        context: Dict[str, Any],
        variables: List[Dict[str, Any]],
    ) -> Tuple[List[str], List[NixSecretFile], List[int], List[int]]:
        """Stage A native NixOS mapping for Caddy (services.caddy.*)."""
        http_port = int(str(context.get("CADDY_HTTP_PORT") or 80))
        https_port = int(str(context.get("CADDY_HTTPS_PORT") or 443))
        caddy_email = str(context.get("CADDY_EMAIL") or "").strip()
        vhost_host = str(context.get("CADDY_HOST") or f":{http_port}").strip()

        secrets: List[NixSecretFile] = []
        env_file_path: Optional[str] = None
        api_token = str(context.get("CADDY_API_TOKEN") or "").strip()
        if api_token:
            env_file_path = self._secret_remote_path(component_id, "api_token")
            secrets.append(
                NixSecretFile(
                    component_id=component_id,
                    key="api_token",
                    remote_path=env_file_path,
                    content=f"CADDY_API_TOKEN={api_token}\n",
                )
            )

        lines = [
            f"  # Native NixOS service: {component_id}",
            "  services.caddy = {",
            "    enable = true;",
        ]
        if caddy_email:
            lines.append(f"    email = {_nix_escape_str(caddy_email)};")
        if env_file_path:
            lines.append(f"    environmentFile = {_nix_escape_str(env_file_path)};")
        lines.extend(
            [
                f"    virtualHosts.{_nix_escape_str(vhost_host)}.extraConfig = ''",
                '      respond "NjordDeploy Caddy on NixOS is active"',
                "    '';",
                "  };",
            ]
        )
        return lines, secrets, [http_port, https_port], [https_port]

    def _render_native_uptime_kuma(
        self,
        component_id: str,
        context: Dict[str, Any],
        variables: List[Dict[str, Any]],
    ) -> Tuple[List[str], List[NixSecretFile], List[int], List[int]]:
        """Stage A native NixOS mapping for Uptime Kuma (services.uptime-kuma.*)."""
        port_val = str(context.get("UPTIME_KUMA_WEB_PORT") or "3001").strip()
        port_int = int(port_val)
        host = str(context.get("UPTIME_KUMA_HOST") or "127.0.0.1").strip()
        lines = [
            f"  # Native NixOS service: {component_id}",
            "  services.uptime-kuma = {",
            "    enable = true;",
            "    settings = {",
            f"      UPTIME_KUMA_HOST = {_nix_escape_str(host)};",
            f"      UPTIME_KUMA_PORT = {_nix_escape_str(port_val)};",
            "    };",
            "  };",
        ]
        return lines, [], [port_int], []

    @staticmethod
    def _generate_rsa_private_pem() -> str:
        """Generates a 2048-bit RSA private key in PEM PKCS#1 format."""
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem_bytes = private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
        return pem_bytes.decode("ascii").rstrip("\n")

    @classmethod
    def _generate_secret_value(
        cls, opt_key: str, opt_meta: Optional[NixOSOption] = None
    ) -> str:
        """Generates a module-compatible secret value from NixOS option metadata."""
        lower_key = opt_key.lower()
        desc = (opt_meta.description if opt_meta else "").lower()
        if lower_key.endswith("jwsfile") or (
            "rsa private key" in desc and "pem" in desc
        ):
            return cls._generate_rsa_private_pem()
        if lower_key.endswith("admincredentialsfile"):
            return (
                "ADMIN_USERNAME=admin\n"
                f"ADMIN_PASSWORD={_secrets.token_urlsafe(24)}\n"
            )
        if "base64:" in desc or lower_key.endswith(("app_key_file", "appkeyfile")):
            return "base64:" + base64.b64encode(_secrets.token_bytes(32)).decode(
                "ascii"
            )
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

    @staticmethod
    def _format_nix_value(value: Any) -> str:
        """Serializes a Python scalar or list value into valid Nix syntax."""
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, int):
            return str(value)
        if isinstance(value, list):
            return "[ " + " ".join(_nix_escape_str(str(v)) for v in value) + " ]"
        return _nix_escape_str(str(value))

    def _render_catalog_module(
        self,
        module: NixOSServiceModule,
        global_vars: Dict[str, Any],
    ) -> Tuple[List[str], List[NixSecretFile], List[int], List[int]]:
        """Stage A2: renders a dynamic NixOS options.json service module."""
        svc_id = module.service_id
        overrides_map = global_vars.get("NIXOS_OPTIONS", {})
        svc_overrides: Dict[str, Any] = (
            dict(overrides_map.get(svc_id, {}))
            if isinstance(overrides_map, dict)
            and isinstance(overrides_map.get(svc_id), dict)
            else {}
        )
        var_prefix = f"NIXSVC__{svc_id}__"
        for g_key, g_val in global_vars.items():
            if isinstance(g_key, str) and g_key.startswith(var_prefix):
                opt_key = g_key[len(var_prefix) :].strip()
                if opt_key and opt_key not in svc_overrides and g_val not in ("", None):
                    svc_overrides[opt_key] = g_val

        all_opt_names = {o.short_name for o in module.options}
        for def_key, def_val in _CATALOG_SAFE_DEFAULTS.get(svc_id, {}).items():
            if def_key in all_opt_names:
                svc_overrides.setdefault(def_key, def_val)
        if "openFirewall" in all_opt_names:
            svc_overrides.setdefault("openFirewall", True)

        options_by_name = {o.short_name: o for o in module.options}
        for req_opt in module.get_required_options():
            if req_opt.short_name in svc_overrides:
                continue
            is_sec = req_opt.is_secret_file or bool(
                SECRET_OPTION_RE.search(req_opt.short_name)
            )
            if is_sec:
                svc_overrides[req_opt.short_name] = self._generate_secret_value(
                    req_opt.short_name, req_opt
                )

        for auto_sec_key in _CATALOG_AUTO_SECRETS.get(svc_id, ()):
            if auto_sec_key in options_by_name and auto_sec_key not in svc_overrides:
                svc_overrides[auto_sec_key] = self._generate_secret_value(
                    auto_sec_key, options_by_name[auto_sec_key]
                )

        secret_opt_names = {
            o.short_name
            for o in module.options
            if o.is_secret_file or SECRET_OPTION_RE.search(o.short_name)
        }
        lines = [
            f"  # NixOS catalog module: {module.option_prefix}",
            f"  {module.option_prefix}.enable = true;",
        ]
        secrets: List[NixSecretFile] = []
        tcp_ports: List[int] = list(_CATALOG_DEFAULT_TCP_PORTS.get(svc_id, []))

        for opt_key, opt_val in sorted(svc_overrides.items()):
            clean_key = str(opt_key).strip()
            if not clean_key or clean_key == "enable":
                continue
            if (
                clean_key in secret_opt_names
                or SECRET_KEY_PATTERN.search(clean_key)
                or SECRET_OPTION_RE.search(clean_key)
            ):
                raw_val = str(opt_val or "")
                if not raw_val:
                    continue
                is_nonce = clean_key.lower() == "securitynoncefile"
                sec_group = (
                    "onlyoffice"
                    if is_nonce
                    else _CATALOG_SERVICE_SECRET_GROUPS.get(svc_id, "root")
                )
                sec_mode = "0640" if sec_group != "root" else "0600"
                sec_path = self._secret_remote_path(svc_id, clean_key, group=sec_group)
                if is_nonce and "secure_link_secret" not in raw_val:
                    content = f'set $secure_link_secret "{raw_val}";\n'
                elif (
                    "environmentfile" in clean_key.lower()
                    or "credentialsfile" in clean_key.lower()
                ) and "=" in raw_val:
                    content = raw_val
                else:
                    content = f"{raw_val}\n"
                secrets.append(
                    NixSecretFile(
                        component_id=svc_id,
                        key=clean_key,
                        remote_path=sec_path,
                        content=content,
                        group=sec_group,
                        mode=sec_mode,
                    )
                )
                rendered_val = (
                    _format_nix_str_list([sec_path], indent=2)
                    if clean_key.lower().endswith("files")
                    else _nix_escape_str(sec_path)
                )
                lines.append(f"  {module.option_prefix}.{clean_key} = {rendered_val};")
            else:
                if clean_key.endswith("port") and isinstance(opt_val, int):
                    tcp_ports.append(opt_val)
                lines.append(
                    f"  {module.option_prefix}.{clean_key} = "
                    f"{self._format_nix_value(opt_val)};"
                )

        for guard_key, extra_line in _CATALOG_EXTRA_LINES.get(svc_id, ()):
            if not any(
                k == guard_key or k.startswith(f"{guard_key}.") for k in svc_overrides
            ):
                lines.append(extra_line)

        return lines, secrets, tcp_ports, []

    @staticmethod
    def _parse_environment_entries(raw_env: Any) -> Dict[str, str]:
        """Normalizes compose environment list or dict into key->value mapping."""
        env_map: Dict[str, str] = {}
        if isinstance(raw_env, dict):
            for key, val in raw_env.items():
                env_map[str(key)] = "" if val is None else str(val)
        elif isinstance(raw_env, list):
            for entry in raw_env:
                text = str(entry)
                if "=" in text:
                    key, val = text.split("=", 1)
                    env_map[key.strip()] = val
        return env_map

    @staticmethod
    def _collect_host_volume_dirs(volumes: List[str]) -> List[str]:
        """Collects persistent host directory paths needing tmpfiles creation."""
        dirs: List[str] = []
        prefix = f"{DEFAULT_DATA_ROOT}/"
        for vol in volumes:
            host_part, *_ = str(vol).split(":", 1)
            host_path = host_part.strip()
            leaf_name = host_path.rsplit("/", 1)[-1]
            if host_path.startswith(prefix) and "." not in leaf_name:
                dirs.append(host_path)
        return dirs

    @staticmethod
    def _filter_nixos_volumes(volumes: List[str]) -> Tuple[List[str], bool]:
        """Drops host /etc/localtime mounts unsupported when timeZone is unset."""
        filtered: List[str] = []
        removed_localtime = False
        for vol in volumes:
            host_part, *_ = str(vol).split(":", 1)
            if host_part.strip() == "/etc/localtime":
                removed_localtime = True
                continue
            filtered.append(str(vol))
        return filtered, removed_localtime

    @staticmethod
    def _expand_compose_env_vars(rendered_yaml: str, render_ctx: Dict[str, Any]) -> str:
        """Expands Docker Compose ${VAR:-default} / ${VAR} placeholders."""

        def _replace(match: re.Match[str]) -> str:
            var_name = match.group(1)
            op = match.group(2)
            default_val = match.group(3) if match.group(3) is not None else ""
            raw_val = render_ctx.get(var_name)
            val_str = "" if raw_val is None else str(raw_val)
            if op == ":-":
                return val_str if val_str else default_val
            if op == "-":
                return (
                    val_str
                    if var_name in render_ctx and raw_val is not None
                    else default_val
                )
            return val_str

        return COMPOSE_ENV_VAR_PATTERN.sub(_replace, rendered_yaml)

    def _render_oci_fallback(
        self,
        component_id: str,
        context: Dict[str, Any],
        variables: List[Dict[str, Any]],
        secret_var_ids: Set[str],
    ) -> Tuple[
        List[str], List[NixSecretFile], List[int], List[int], List[str], List[str]
    ]:
        """Stage B fallback: translates compose template to oci-containers."""
        tpl_path = self.reader.get_template_path(component_id)
        if not tpl_path.exists():
            raise FileNotFoundError(
                f"No native mapping or compose template found for '{component_id}'."
            )

        raw_tpl = tpl_path.read_text(encoding="utf-8")
        # Mark secret variables with deterministic sentinels so we detect which
        # compose env keys carry secret values even if key names differ.
        sentinel_prefix = "__NJORD_SECRET_REF__"
        render_ctx = context.copy()
        secret_values_by_var: Dict[str, str] = {}
        for var_id in secret_var_ids:
            secret_values_by_var[var_id] = str(context.get(var_id, ""))
            render_ctx[var_id] = f"{sentinel_prefix}{var_id}__"

        jinja_env = Environment(autoescape=select_autoescape(["html", "xml"]))
        rendered_yaml = jinja_env.from_string(raw_tpl).render(**render_ctx)
        rendered_yaml = self._expand_compose_env_vars(rendered_yaml, render_ctx)
        compose_data = yaml.safe_load(rendered_yaml)
        if not isinstance(compose_data, dict) or not isinstance(
            compose_data.get("services"), dict
        ):
            raise ValueError(
                f"Invalid compose template for '{component_id}': missing 'services'."
            )

        lines: List[str] = []
        secrets: List[NixSecretFile] = []
        tcp_ports: List[int] = []
        udp_ports: List[int] = []
        volume_dirs: List[str] = []
        container_names: List[str] = []

        parsed_services: List[
            Tuple[str, str, List[str], List[str], Dict[str, str], List[str]]
        ] = []
        component_secret_vals: Set[str] = set()
        sentinel_re = re.compile(re.escape(sentinel_prefix) + r"([A-Za-z0-9_]+)__")

        for svc_name, svc_def in compose_data["services"].items():
            if not isinstance(svc_def, dict):
                continue
            container_attr = _sanitize_identifier(str(svc_name))
            container_names.append(container_attr)
            image = str(svc_def.get("image") or f"{component_id}:latest")
            ports = [str(p) for p in (svc_def.get("ports") or [])]
            raw_volumes = [str(v) for v in (svc_def.get("volumes") or [])]
            volumes, dropped_localtime = self._filter_nixos_volumes(raw_volumes)
            volume_dirs.extend(self._collect_host_volume_dirs(volumes))
            env_map = self._parse_environment_entries(svc_def.get("environment"))
            if dropped_localtime and not env_map.get("TZ"):
                env_map["TZ"] = "Etc/UTC"

            for p_entry in ports:
                p_num, proto = self._parse_port_mapping(p_entry)
                if p_num is not None:
                    if proto == "udp":
                        udp_ports.append(p_num)
                    else:
                        tcp_ports.append(p_num)

            public_env: Dict[str, str] = {}
            env_files: List[str] = []
            for env_key, env_val in env_map.items():
                resolved_val = env_val
                is_secret = bool(SECRET_KEY_PATTERN.search(env_key))
                if sentinel_prefix in env_val:
                    is_secret = True
                    resolved_val = sentinel_re.sub(
                        lambda m: secret_values_by_var.get(m.group(1), ""),
                        env_val,
                    )

                if is_secret:
                    if resolved_val:
                        secret_path = self._secret_remote_path(component_id, env_key)
                        secrets.append(
                            NixSecretFile(
                                component_id=component_id,
                                key=env_key,
                                remote_path=secret_path,
                                content=f"{env_key}={resolved_val}\n",
                            )
                        )
                        env_files.append(secret_path)
                        component_secret_vals.add(resolved_val)
                else:
                    public_env[env_key] = resolved_val

            parsed_services.append(
                (container_attr, image, ports, volumes, public_env, env_files)
            )

        # Route any public env var (e.g. DATABASE_URL in another container) that
        # embeds an extracted secret literal into environmentFiles.
        long_secrets = [s for s in component_secret_vals if len(s) >= 4]
        for (
            container_attr,
            image,
            ports,
            volumes,
            public_env,
            env_files,
        ) in parsed_services:
            if long_secrets:
                for pub_key in list(public_env.keys()):
                    pub_val = public_env[pub_key]
                    if any(sec in pub_val for sec in long_secrets):
                        secret_path = self._secret_remote_path(component_id, pub_key)
                        secrets.append(
                            NixSecretFile(
                                component_id=component_id,
                                key=pub_key,
                                remote_path=secret_path,
                                content=f"{pub_key}={pub_val}\n",
                            )
                        )
                        env_files.append(secret_path)
                        del public_env[pub_key]

            lines.append(
                f"  # OCI fallback container: {component_id} ({container_attr})"
            )
            lines.append(
                f"  virtualisation.oci-containers.containers.{container_attr} = {{"
            )
            lines.append(f"    image = {_nix_escape_str(image)};")
            lines.append("    autoStart = true;")
            if ports:
                lines.append(f"    ports = {_format_nix_str_list(ports, indent=4)};")
            if volumes:
                lines.append(
                    f"    volumes = {_format_nix_str_list(volumes, indent=4)};"
                )
            if public_env:
                lines.append("    environment = {")
                for e_key, e_val in sorted(public_env.items()):
                    lines.append(f"      {e_key} = {_nix_escape_str(e_val)};")
                lines.append("    };")
            if env_files:
                lines.append(
                    "    environmentFiles = "
                    f"{_format_nix_str_list(env_files, indent=4)};"
                )
            lines.append("  };")

        return lines, secrets, tcp_ports, udp_ports, volume_dirs, container_names

    @staticmethod
    def _build_gc_footer_lines(vars_dict: Dict[str, Any]) -> List[str]:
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
            raw_retention
            if NixConfigRenderer._GC_RETENTION_PATTERN.fullmatch(raw_retention)
            else "14d"
        )
        raw_dates = str(vars_dict.get("NIXOS_GC_DATES") or "weekly").strip()
        dates = (
            raw_dates
            if raw_dates and NixConfigRenderer._GC_DATES_PATTERN.fullmatch(raw_dates)
            else "weekly"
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

    def render_components(
        self,
        component_ids: List[str],
        global_vars: Optional[Dict[str, Any]] = None,
    ) -> NixRenderResult:
        """Renders all selected components into one managed NixOS module string."""
        vars_dict = global_vars or {}
        sections: List[str] = []
        all_secrets: List[NixSecretFile] = []
        rendered_modes: Dict[str, str] = {}
        all_tcp_ports: List[int] = []
        all_udp_ports: List[int] = []
        all_volume_dirs: List[str] = []
        oci_containers: Dict[str, List[str]] = {}
        system_packages: List[str] = []
        render_warnings: List[str] = []
        reserved_internal_ports: Dict[int, str] = {}
        uses_oci = False

        for comp_id in component_ids:
            if comp_id.startswith("nixpkg:"):
                attr_path = comp_id[len("nixpkg:") :].strip()
                if not NIXPKG_ATTR_PATTERN.fullmatch(attr_path):
                    raise ValueError(f"Invalid Nixpkgs attribute path: '{attr_path}'")
                system_packages.append(attr_path)
                rendered_modes[comp_id] = "system-package"
                continue

            if comp_id.startswith("nixsvc:"):
                svc_id = comp_id[len("nixsvc:") :].strip()
                explicit_mod = self.catalog.get_service(svc_id)
                if explicit_mod is None:
                    raise FileNotFoundError(
                        f"NixOS catalog module '{svc_id}' not found."
                    )
                lines, secrets, tcp, udp = self._render_catalog_module(
                    explicit_mod, vars_dict
                )
                for iport in _CATALOG_INTERNAL_PORTS.get(svc_id, []):
                    reserved_internal_ports[iport] = f"nixsvc:{svc_id}"
                pkg_meta = self.catalog.get_package(svc_id)
                if pkg_meta is not None and pkg_meta.unfree:
                    render_warnings.append(
                        f"NixOS module 'services.{svc_id}' uses unfree package "
                        f"'{svc_id}' without a Hydra binary cache and may "
                        "compile slowly from source; consider the Docker/Podman "
                        "template alternative."
                    )
                if (
                    svc_id not in _CATALOG_SAFE_DEFAULTS
                    and svc_id not in _CATALOG_EXTRA_LINES
                    and any(
                        HARDWARE_DECLARATION_RE.search(decl)
                        for decl in explicit_mod.declarations
                    )
                ):
                    render_warnings.append(
                        f"NixOS module 'services.{svc_id}' targets physical "
                        "hardware/devices and may fail on a virtualized VM."
                    )
                rendered_modes[comp_id] = "native"
                sections.extend(lines)
                all_secrets.extend(secrets)
                all_tcp_ports.extend(tcp)
                all_udp_ports.extend(udp)
                continue

            context, variables, secret_var_ids = self._build_component_context(
                comp_id, vars_dict
            )
            catalog_mod = self.catalog.get_service(comp_id)
            has_compose_tpl = self.reader.get_template_path(comp_id).exists()
            if comp_id in self._native_handlers:
                mode = "native"
                lines, secrets, tcp, udp = self._native_handlers[comp_id](
                    comp_id, context, variables
                )
            elif catalog_mod is not None and (
                not has_compose_tpl or bool(vars_dict.get("PREFER_NIXOS_NATIVE"))
            ):
                mode = "native"
                lines, secrets, tcp, udp = self._render_catalog_module(
                    catalog_mod, vars_dict
                )
            else:
                mode = "oci-containers"
                uses_oci = True
                (
                    lines,
                    secrets,
                    tcp,
                    udp,
                    vol_dirs,
                    container_names,
                ) = self._render_oci_fallback(
                    comp_id, context, variables, secret_var_ids
                )
                all_volume_dirs.extend(vol_dirs)
                oci_containers[comp_id] = container_names
            rendered_modes[comp_id] = mode
            sections.extend(lines)
            all_secrets.extend(secrets)
            all_tcp_ports.extend(tcp)
            all_udp_ports.extend(udp)

        header = [
            "# Managed by NjordDeploy - DO NOT EDIT MANUALLY.",
            "# Imported once by /etc/nixos/configuration.nix; never modifies it.",
            "{ config, pkgs, lib, ... }:",
            "{",
        ]
        podman_docker_socket = (
            uses_oci
            and self.oci_backend == "podman"
            and any(
                "/var/run/docker.sock" in line or "/run/docker.sock" in line
                for line in sections
            )
        )
        if uses_oci:
            header.append(
                f"  virtualisation.oci-containers.backend = "
                f"{_nix_escape_str(self.oci_backend)};"
            )
            if podman_docker_socket:
                header.append("  virtualisation.podman.dockerSocket.enable = true;")

        footer: List[str] = []
        unique_system_packages = sorted(set(system_packages))
        if unique_system_packages:
            pkg_lines = ["  environment.systemPackages = ["]
            for pkg_attr in unique_system_packages:
                pkg_lines.append(f"    {_format_nixpkg_ref(pkg_attr)}")
            pkg_lines.append("  ];")
            footer.extend(pkg_lines)
        unique_vol_dirs = sorted(set(all_volume_dirs))
        tmpfile_rules: List[str] = [f"d {d} 0755 root root -" for d in unique_vol_dirs]
        if podman_docker_socket:
            tmpfile_rules.append("L+ /run/docker.sock - - - - /run/podman/podman.sock")
        delegated_groups: Set[str] = set()
        for secret in all_secrets:
            if secret.group != "root":
                if not delegated_groups:
                    tmpfile_rules.append(
                        f"d {NJORDNIX_SERVICE_CREDENTIAL_DIR} 0711 root root -"
                    )
                if secret.group not in delegated_groups:
                    delegated_groups.add(secret.group)
                    safe_grp = _sanitize_identifier(secret.group)
                    tmpfile_rules.append(
                        f"d {NJORDNIX_SERVICE_CREDENTIAL_DIR}/{safe_grp} "
                        f"0750 {secret.owner} {secret.group} -"
                    )
            if secret.group != "root" or secret.mode != "0600":
                tmpfile_rules.append(
                    f"z {secret.remote_path} {secret.mode} "
                    f"{secret.owner} {secret.group} -"
                )
        if tmpfile_rules:
            footer.append(
                "  systemd.tmpfiles.rules = "
                f"{_format_nix_str_list(tmpfile_rules, indent=2)};"
            )
        if all_tcp_ports:
            footer.append(
                "  networking.firewall.allowedTCPPorts = "
                f"{_format_nix_int_list(all_tcp_ports)};"
            )
        if all_udp_ports:
            footer.append(
                "  networking.firewall.allowedUDPPorts = "
                f"{_format_nix_int_list(all_udp_ports)};"
            )
        footer.extend(self._build_gc_footer_lines(vars_dict))
        footer.append("}")

        nix_content = "\n".join(header + sections + footer) + "\n"

        # Verify zero plaintext secrets leaked into generated Nix config
        masked_nix = nix_content
        for secret in all_secrets:
            masked_nix = masked_nix.replace(secret.remote_path, "")
        public_usernames = {
            m.group(1)
            for m in re.finditer(
                r'(?m)^\s*[A-Z0-9_]*USERNAME\s*=\s*"([^"]+)";\s*$',
                nix_content,
            )
        }
        for secret in all_secrets:
            raw_secret = secret.content.split("=", 1)[-1].strip()
            if (
                raw_secret
                and len(raw_secret) >= 3
                and raw_secret not in component_ids
                and raw_secret not in public_usernames
                and raw_secret in masked_nix
            ):
                raise ValueError(
                    f"Secret value for '{secret.component_id}.{secret.key}' "
                    "leaked into generated Nix configuration."
                )

        is_valid, invalid_opts = self.validator.validate_nix_config(nix_content)
        if not is_valid:
            raise NixSchemaValidationError(invalid_opts)

        unique_tcp = sorted(set(all_tcp_ports))
        for p in unique_tcp:
            owner_svc = reserved_internal_ports.get(p)
            if owner_svc:
                render_warnings.append(
                    f"Port conflict detected: exposed container/service TCP port {p} "
                    f"collides with internal port used by '{owner_svc}'."
                )

        return NixRenderResult(
            nix_content=nix_content,
            secret_files=all_secrets,
            rendered_components=rendered_modes,
            firewall_tcp_ports=unique_tcp,
            firewall_udp_ports=sorted(set(all_udp_ports)),
            volume_dirs=unique_vol_dirs,
            oci_containers=oci_containers,
            system_packages=unique_system_packages,
            warnings=render_warnings,
        )
