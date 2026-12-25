# src/drivers/nixos_renderer_oci.py
"""Stage B OCI container fallback rendering helpers for NixOS."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

import yaml
from jinja2 import Environment, select_autoescape

from drivers.nixos_renderer_models import (
    COMPOSE_ENV_VAR_PATTERN,
    DEFAULT_DATA_ROOT,
    SECRET_KEY_PATTERN,
    NixSecretFile,
    _format_nix_str_list,
    _nix_escape_str,
    _sanitize_identifier,
    parse_port_mapping,
    secret_remote_path,
)

SENTINEL_PREFIX = "__NJORD_SECRET_REF__"


def parse_environment_entries(raw_env: Any) -> Dict[str, str]:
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


def collect_host_volume_dirs(volumes: List[str]) -> List[str]:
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


def filter_nixos_volumes(volumes: List[str]) -> Tuple[List[str], bool]:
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


def expand_compose_env_vars(rendered_yaml: str, render_ctx: Dict[str, Any]) -> str:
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


def _extract_oci_service_spec(
    component_id: str,
    svc_name: str,
    svc_def: Dict[str, Any],
    secret_values_by_var: Dict[str, str],
    sentinel_re: re.Pattern[str],
    secrets: List[NixSecretFile],
    tcp_ports: List[int],
    udp_ports: List[int],
    volume_dirs: List[str],
    component_secret_vals: Set[str],
) -> Tuple[str, str, List[str], List[str], Dict[str, str], List[str]]:
    """Extracts container metadata, ports, volumes, and secret env files."""
    container_attr = _sanitize_identifier(str(svc_name))
    image = str(svc_def.get("image") or f"{component_id}:latest")
    ports = [str(p) for p in (svc_def.get("ports") or [])]
    raw_volumes = [str(v) for v in (svc_def.get("volumes") or [])]
    volumes, dropped_localtime = filter_nixos_volumes(raw_volumes)
    volume_dirs.extend(collect_host_volume_dirs(volumes))
    env_map = parse_environment_entries(svc_def.get("environment"))
    if dropped_localtime and not env_map.get("TZ"):
        env_map["TZ"] = "Etc/UTC"

    for p_entry in ports:
        p_num, proto = parse_port_mapping(p_entry)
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
        if SENTINEL_PREFIX in env_val:
            is_secret = True
            resolved_val = sentinel_re.sub(
                lambda m: secret_values_by_var.get(m.group(1), ""),
                env_val,
            )

        if is_secret:
            if resolved_val:
                secret_path = secret_remote_path(component_id, env_key)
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

    return container_attr, image, ports, volumes, public_env, env_files


def _emit_oci_container_lines(
    component_id: str,
    spec: Tuple[str, str, List[str], List[str], Dict[str, str], List[str]],
    long_secrets: List[str],
    secrets: List[NixSecretFile],
) -> List[str]:
    """Formats one virtualisation.oci-containers.containers.<name> Nix block."""
    container_attr, image, ports, volumes, public_env, env_files = spec
    if long_secrets:
        for pub_key in list(public_env.keys()):
            pub_val = public_env[pub_key]
            if any(sec in pub_val for sec in long_secrets):
                secret_path = secret_remote_path(component_id, pub_key)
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

    lines = [
        f"  # OCI fallback container: {component_id} ({container_attr})",
        f"  virtualisation.oci-containers.containers.{container_attr} = {{",
        f"    image = {_nix_escape_str(image)};",
        "    autoStart = true;",
    ]
    if ports:
        lines.append(f"    ports = {_format_nix_str_list(ports, indent=4)};")
    if volumes:
        lines.append(f"    volumes = {_format_nix_str_list(volumes, indent=4)};")
    if public_env:
        lines.append("    environment = {")
        for e_key, e_val in sorted(public_env.items()):
            lines.append(f"      {e_key} = {_nix_escape_str(e_val)};")
        lines.append("    };")
    if env_files:
        lines.append(
            f"    environmentFiles = {_format_nix_str_list(env_files, indent=4)};"
        )
    lines.append("  };")
    return lines


def render_oci_fallback(
    tpl_path: Path,
    component_id: str,
    context: Dict[str, Any],
    secret_var_ids: Set[str],
) -> Tuple[List[str], List[NixSecretFile], List[int], List[int], List[str], List[str]]:
    """Translates a Docker Compose Jinja template into NixOS oci-containers."""
    if not tpl_path.exists():
        raise FileNotFoundError(
            f"No native mapping or compose template found for '{component_id}'."
        )

    raw_tpl = tpl_path.read_text(encoding="utf-8")
    render_ctx = context.copy()
    secret_values_by_var: Dict[str, str] = {}
    for var_id in secret_var_ids:
        secret_values_by_var[var_id] = str(context.get(var_id, ""))
        render_ctx[var_id] = f"{SENTINEL_PREFIX}{var_id}__"

    jinja_env = Environment(autoescape=select_autoescape(["html", "xml"]))
    rendered_yaml = jinja_env.from_string(raw_tpl).render(**render_ctx)
    rendered_yaml = expand_compose_env_vars(rendered_yaml, render_ctx)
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
    parsed_services = []
    component_secret_vals: Set[str] = set()
    sentinel_re = re.compile(re.escape(SENTINEL_PREFIX) + r"([A-Za-z0-9_]+)__")

    for svc_name, svc_def in compose_data["services"].items():
        if not isinstance(svc_def, dict):
            continue
        spec = _extract_oci_service_spec(
            component_id,
            svc_name,
            svc_def,
            secret_values_by_var,
            sentinel_re,
            secrets,
            tcp_ports,
            udp_ports,
            volume_dirs,
            component_secret_vals,
        )
        container_names.append(spec[0])
        parsed_services.append(spec)

    long_secrets = [s for s in component_secret_vals if len(s) >= 4]
    for spec in parsed_services:
        lines.extend(
            _emit_oci_container_lines(component_id, spec, long_secrets, secrets)
        )

    return lines, secrets, tcp_ports, udp_ports, volume_dirs, container_names
