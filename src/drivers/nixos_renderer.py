# src/drivers/nixos_renderer.py
"""Two-stage NixOS configuration renderer (Native modules + OCI fallback)."""

from __future__ import annotations

import logging
import re
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from jinja2 import Environment, select_autoescape

from drivers.nixos_catalog import (
    HARDWARE_DECLARATION_RE,
    SECRET_OPTION_RE,
    NixOSCatalog,
    NixOSOption,
    NixOSServiceModule,
)
from drivers.nixos_renderer_models import (
    _CATALOG_AUTO_SECRETS,
    _CATALOG_DEFAULT_TCP_PORTS,
    _CATALOG_EXTRA_LINES,
    _CATALOG_INTERNAL_PORTS,
    _CATALOG_SAFE_DEFAULTS,
    _CATALOG_SERVICE_SECRET_GROUPS,
    COMPOSE_ENV_VAR_PATTERN,
    DEFAULT_DATA_ROOT,
    GC_DATES_PATTERN,
    GC_RETENTION_PATTERN,
    NIX_IDENT_SEG_RE,
    NIXPKG_ATTR_PATTERN,
    NJORDNIX_CREDENTIAL_DIR,
    NJORDNIX_SERVICE_CREDENTIAL_DIR,
    SECRET_KEY_PATTERN,
    NixRenderResult,
    NixSecretFile,
    _format_nix_int_list,
    _format_nix_str_list,
    _format_nixpkg_ref,
    _nix_escape_str,
    _sanitize_identifier,
    build_gc_footer_lines,
    format_nix_value,
    generate_rsa_private_pem,
    generate_secret_value,
    parse_port_mapping,
    secret_remote_path,
)
from drivers.nixos_renderer_oci import (
    collect_host_volume_dirs,
    expand_compose_env_vars,
    filter_nixos_volumes,
    parse_environment_entries,
    render_oci_fallback,
)
from drivers.nixos_schema import NixSchemaValidationError, NixSchemaValidator

logger = logging.getLogger(__name__)

__all__ = [
    "COMPOSE_ENV_VAR_PATTERN",
    "DEFAULT_DATA_ROOT",
    "NIXPKG_ATTR_PATTERN",
    "NIX_IDENT_SEG_RE",
    "NJORDNIX_CREDENTIAL_DIR",
    "NJORDNIX_SERVICE_CREDENTIAL_DIR",
    "SECRET_KEY_PATTERN",
    "NixConfigRenderer",
    "NixRenderResult",
    "NixSecretFile",
    "_format_nix_int_list",
    "_format_nix_str_list",
    "_format_nixpkg_ref",
    "_nix_escape_str",
    "_sanitize_identifier",
]


class NixConfigRenderer:
    """Renders NjordDeploy components into /etc/nixos/njordnix-apps.nix.

    Stage A (Native): Renders components with a registered NixOS module mapping
    directly to ``services.<app>.*`` options.
    Stage B (Fallback): Translates ``docker-compose.template.yml`` services into
    ``virtualisation.oci-containers.containers.<name>`` with Podman as default.
    """

    _GC_RETENTION_PATTERN = GC_RETENTION_PATTERN
    _GC_DATES_PATTERN = GC_DATES_PATTERN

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
            if (
                var.get("type") == "password"
                or var.get("source") == "dotenv"
                or bool(SECRET_KEY_PATTERN.search(var_id))
            ):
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

        jinja_env = Environment(autoescape=select_autoescape(["html", "xml"]))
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
                        rendered_v = jinja_env.from_string(v).render(**context)
                        if rendered_v != v:
                            context[k] = rendered_v
                            changed = True
                    except Exception:  # nosec B110
                        pass
            if not changed:
                break

        return context, variables, secret_var_ids

    _secret_remote_path = staticmethod(secret_remote_path)
    _parse_port_mapping = staticmethod(parse_port_mapping)
    _generate_rsa_private_pem = staticmethod(generate_rsa_private_pem)
    _format_nix_value = staticmethod(format_nix_value)
    _parse_environment_entries = staticmethod(parse_environment_entries)
    _collect_host_volume_dirs = staticmethod(collect_host_volume_dirs)
    _filter_nixos_volumes = staticmethod(filter_nixos_volumes)
    _expand_compose_env_vars = staticmethod(expand_compose_env_vars)
    _build_gc_footer_lines = staticmethod(build_gc_footer_lines)

    @classmethod
    def _generate_secret_value(
        cls, opt_key: str, opt_meta: Optional[NixOSOption] = None
    ) -> str:
        """Generates a module-compatible secret value from NixOS option metadata."""
        return generate_secret_value(opt_key, opt_meta)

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
            env_file_path = secret_remote_path(component_id, "api_token")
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

    def _collect_catalog_overrides(
        self,
        module: NixOSServiceModule,
        global_vars: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Collects user overrides, safe defaults, and auto-generated secrets."""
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
            if req_opt.is_secret_file or bool(
                SECRET_OPTION_RE.search(req_opt.short_name)
            ):
                svc_overrides[req_opt.short_name] = self._generate_secret_value(
                    req_opt.short_name, req_opt
                )
        for auto_sec_key in _CATALOG_AUTO_SECRETS.get(svc_id, ()):
            if auto_sec_key in options_by_name and auto_sec_key not in svc_overrides:
                svc_overrides[auto_sec_key] = self._generate_secret_value(
                    auto_sec_key, options_by_name[auto_sec_key]
                )
        return svc_overrides

    def _render_catalog_module(
        self,
        module: NixOSServiceModule,
        global_vars: Dict[str, Any],
    ) -> Tuple[List[str], List[NixSecretFile], List[int], List[int]]:
        """Stage A2: renders a dynamic NixOS options.json service module."""
        svc_id = module.service_id
        svc_overrides = self._collect_catalog_overrides(module, global_vars)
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
                sec_path = secret_remote_path(svc_id, clean_key, group=sec_group)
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
                    f"{format_nix_value(opt_val)};"
                )

        for guard_key, extra_line in _CATALOG_EXTRA_LINES.get(svc_id, ()):
            if not any(
                k == guard_key or k.startswith(f"{guard_key}.") for k in svc_overrides
            ):
                lines.append(extra_line)
        return lines, secrets, tcp_ports, []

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
        return render_oci_fallback(
            self.reader.get_template_path(component_id),
            component_id,
            context,
            secret_var_ids,
        )

    def _render_explicit_nixsvc(
        self,
        svc_id: str,
        vars_dict: Dict[str, Any],
        reserved_internal_ports: Dict[int, str],
        render_warnings: List[str],
    ) -> Tuple[List[str], List[NixSecretFile], List[int], List[int]]:
        """Renders an explicit nixsvc:<id> catalog module and collects warnings."""
        explicit_mod = self.catalog.get_service(svc_id)
        if explicit_mod is None:
            raise FileNotFoundError(f"NixOS catalog module '{svc_id}' not found.")
        lines, secrets, tcp, udp = self._render_catalog_module(explicit_mod, vars_dict)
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
        return lines, secrets, tcp, udp

    def _assemble_nix_document(
        self,
        sections: List[str],
        uses_oci: bool,
        unique_system_packages: List[str],
        unique_vol_dirs: List[str],
        all_secrets: List[NixSecretFile],
        all_tcp_ports: List[int],
        all_udp_ports: List[int],
        vars_dict: Dict[str, Any],
    ) -> str:
        """Assembles header, sections, tmpfiles, firewall, and GC footer into Nix."""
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
        if unique_system_packages:
            footer.append("  environment.systemPackages = [")
            for pkg_attr in unique_system_packages:
                footer.append(f"    {_format_nixpkg_ref(pkg_attr)}")
            footer.append("  ];")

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
        footer.extend(build_gc_footer_lines(vars_dict))
        footer.append("}")
        return "\n".join(header + sections + footer) + "\n"

    @staticmethod
    def _verify_zero_secret_leaks(
        nix_content: str, all_secrets: List[NixSecretFile], component_ids: List[str]
    ) -> None:
        """Raises ValueError if any secret value leaked into generated Nix config."""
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
                lines, secrets, tcp, udp = self._render_explicit_nixsvc(
                    svc_id, vars_dict, reserved_internal_ports, render_warnings
                )
                rendered_modes[comp_id] = "native"
            else:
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

        unique_system_packages = sorted(set(system_packages))
        unique_vol_dirs = sorted(set(all_volume_dirs))
        nix_content = self._assemble_nix_document(
            sections,
            uses_oci,
            unique_system_packages,
            unique_vol_dirs,
            all_secrets,
            all_tcp_ports,
            all_udp_ports,
            vars_dict,
        )
        self._verify_zero_secret_leaks(nix_content, all_secrets, component_ids)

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
