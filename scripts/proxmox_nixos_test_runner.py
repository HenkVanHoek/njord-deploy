#!/usr/bin/env python3
# scripts/proxmox_nixos_test_runner.py
"""Automated Proxmox integration test runner for NixOS target deployments.

Clones the NixOS Golden Test Template (default VMID 915), verifies SSH/SFTP,
runs NixOSTargetDriver across native and oci-containers combinations, checks
secret permissions (0600 root:root) and /etc/nixos/configuration.nix
immutability, and destroys the temporary VM afterwards.
"""

import argparse
import json
import logging
import os
import shlex
import sys
import time
import urllib.parse
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from dotenv import load_dotenv

project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(project_root / "src"))

from drivers import NixOSTargetDriver  # noqa: E402
from drivers.nixos_catalog import (  # noqa: E402
    DEFAULT_VERIFIED_NIXSVC_PATH,
    SECRET_OPTION_RE,
    NixOSCatalog,
    load_verified_nixsvc_ids,
)
from managers.component_reader import ComponentReader  # noqa: E402
from managers.ssh_manager import SSHManager  # noqa: E402
from utils.proxmox_client import ProxmoxClient  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("proxmox_nixos_test_runner")

PROTECTED_PRODUCTION_IPS = {
    "192.168.178.50",
    "192.168.178.51",
    "192.168.178.55",
    "192.168.178.70",
    "192.168.178.71",
    "192.168.178.72",
    "192.168.178.76",
}

DEFAULT_MATRIX: List[Tuple[str, List[str], Dict[str, Any]]] = [
    (
        "native-caddy",
        ["caddy"],
        {"CADDY_HOST": ":80", "CADDY_HTTP_PORT": "80", "CADDY_HTTPS_PORT": "443"},
    ),
    (
        "oci-vaultwarden",
        ["vaultwarden"],
        {
            "VAULTWARDEN_WEB_PORT": "8088",
            "DOTENV": {"VAULTWARDEN_ADMIN_TOKEN": "poc-placeholder-argon2-value"},
        },
    ),
    (
        "combined-caddy-plus-vaultwarden",
        ["caddy", "vaultwarden"],
        {
            "CADDY_HOST": ":80",
            "VAULTWARDEN_WEB_PORT": "8088",
            "DOTENV": {"VAULTWARDEN_ADMIN_TOKEN": "poc-placeholder-argon2-value"},
        },
    ),
]

CORE_INFRA_NIXSVC_IDS: Tuple[str, ...] = (
    "adguardhome",
    "caddy",
    "cockpit",
    "fail2ban",
    "mariadb",
    "nfs-server",
    "nginx",
    "onlyoffice",
    "openssh",
    "postgresql",
    "redis",
    "samba",
    "samba-wsdd",
    "smartd",
    "unbound",
    "uptime-kuma",
)


def build_curated_nixos_queue(
    catalog: NixOSCatalog,
    reader: ComponentReader,
    verified_ids: Optional[Set[str]] = None,
    limit: int = 20,
    include_hardware: bool = False,
) -> Tuple[List[str], List[Tuple[str, str]]]:
    """Builds prioritized nixsvc:<id> batch test queue from core + curated apps."""
    known_verified = (
        verified_ids if verified_ids is not None else load_verified_nixsvc_ids()
    )
    candidates: List[str] = list(CORE_INFRA_NIXSVC_IDS)
    curated_ids = sorted(reader.get_all_components().keys())
    for cid in curated_ids:
        if cid not in candidates:
            candidates.append(cid)

    queue: List[str] = []
    skipped: List[Tuple[str, str]] = []
    for sid in candidates:
        mod = catalog.get_service(sid)
        if mod is None:
            continue
        if sid in known_verified:
            skipped.append((sid, "already_verified"))
            continue
        if mod.is_hardware_dependent and not include_hardware and sid != "smartd":
            skipped.append((sid, "hardware_dependent"))
            continue
        non_sec_reqs = [
            opt.short_name
            for opt in mod.get_required_options()
            if not (
                opt.is_secret_file
                or SECRET_OPTION_RE.search(opt.short_name)
                or opt.short_name == "openFirewall"
            )
        ]
        if non_sec_reqs:
            skipped.append((sid, f"requires_options:{','.join(non_sec_reqs)}"))
            continue
        queue.append(f"nixsvc:{sid}")
        if limit > 0 and len(queue) >= limit:
            break

    return queue, skipped


@dataclass
class NixScenarioResult:
    """Outcome for a single NixOS test scenario."""

    name: str
    components: List[str]
    passed: bool
    details: str
    vmid: Optional[int] = None
    ip: Optional[str] = None


def build_proxmox_client() -> Tuple[ProxmoxClient, str, int]:
    """Initializes ProxmoxClient, target node, and NixOS template VMID."""
    load_dotenv()
    host = os.getenv("PROXMOX_HOST", "").strip()
    user = os.getenv("PROXMOX_USER", "root@pam").strip()
    token_id = os.getenv("PROXMOX_TOKEN_ID", "").strip()
    token_secret = os.getenv("PROXMOX_TOKEN_SECRET", "").strip()
    node = os.getenv("PROXMOX_NODE", "pve").strip()
    verify_ssl = os.getenv("PROXMOX_VERIFY_SSL", "false").lower() == "true"
    template_id = int(os.getenv("PROXMOX_NIXOS_TEMPLATE_ID", "915").strip() or "915")

    if not (host and token_id and token_secret):
        raise RuntimeError(
            "Proxmox API credentials missing in environment/.env "
            "(PROXMOX_HOST, PROXMOX_TOKEN_ID, PROXMOX_TOKEN_SECRET)."
        )

    client = ProxmoxClient(
        host=host,
        user=user,
        token_id=token_id,
        token_secret=token_secret,
        verify_ssl=verify_ssl,
    )
    return client, node, template_id


def wait_for_task(
    client: ProxmoxClient,
    node: str,
    upid: str,
    timeout: int = 180,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> None:
    """Polls a Proxmox UPID task until completion or raises on failure/timeout."""
    encoded_upid = urllib.parse.quote(upid, safe="")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        res = client.get(f"nodes/{node}/tasks/{encoded_upid}/status")
        data = res.get("data", {})
        if data.get("status") == "stopped":
            exit_status = data.get("exitstatus", "")
            if exit_status != "OK":
                raise RuntimeError(
                    f"Proxmox task {upid} failed with exitstatus: {exit_status}"
                )
            return
        sleep_fn(2.0)
    raise TimeoutError(f"Proxmox task {upid} did not finish within {timeout}s.")


def wait_for_vm_ip(
    client: ProxmoxClient,
    node: str,
    vmid: int,
    timeout: int = 180,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> str:
    """Waits for QEMU guest agent to report a non-loopback IPv4 address."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        ip = client.get_vm_ip(node, vmid)
        if ip and ip not in PROTECTED_PRODUCTION_IPS:
            return ip
        if ip in PROTECTED_PRODUCTION_IPS:
            raise RuntimeError(
                f"Safety interlock: VM {vmid} resolved to protected IP {ip}."
            )
        sleep_fn(3.0)
    raise TimeoutError(
        f"Timed out waiting for QEMU guest agent IP on VM {vmid} after {timeout}s."
    )


def wait_for_ssh(
    ip: str,
    username: str = "root",
    timeout: int = 120,
    ssh_factory: Callable[..., SSHManager] = SSHManager,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> SSHManager:
    """Waits until SSH connectivity to the cloned NixOS VM succeeds."""
    deadline = time.monotonic() + timeout
    last_err = "unknown"
    while time.monotonic() < deadline:
        ssh = ssh_factory(
            hostname=ip,
            username=username,
            password="",
            allow_auto_add=True,
            load_system_keys=False,
        )
        ok, msg = ssh.connect()
        if ok:
            return ssh
        last_err = msg
        ssh.close()
        sleep_fn(3.0)
    raise TimeoutError(
        f"Timed out waiting for SSH on {ip} after {timeout}s ({last_err})."
    )


def verify_nixos_invariants(
    ssh: SSHManager,
    config_hash_before: str,
    expected_components: List[str],
    expected_secret_paths: List[str],
    secret_values: List[str],
    test_only: bool,
    service_timeout: int = 120,
    sleep_fn: Callable[[float], None] = time.sleep,
    oci_containers: Optional[Dict[str, List[str]]] = None,
) -> Tuple[bool, str]:
    """Verifies configuration.nix immutability, secret perms, and service state."""
    code, hash_after_raw = ssh.execute_command(
        "sha256sum /etc/nixos/configuration.nix", logger.info
    )
    if code != 0:
        return False, "Failed to read /etc/nixos/configuration.nix checksum."
    hash_after = next(iter(hash_after_raw.split()), "")
    if hash_after != config_hash_before:
        return (
            False,
            f"/etc/nixos/configuration.nix changed "
            f"({config_hash_before} -> {hash_after})",
        )

    apps_code, _ = ssh.execute_command(
        "test -f /etc/nixos/njordnix-apps.nix", logger.info
    )
    if apps_code != 0:
        return False, "/etc/nixos/njordnix-apps.nix is missing."

    for sec_path in expected_secret_paths:
        quoted = shlex.quote(sec_path)
        perm_code, perm_out = ssh.execute_command(
            f"stat -c '%a %U:%G' {quoted}", logger.info
        )
        expected_perm = (
            f"640 root:{Path(sec_path).parent.name}"
            if sec_path.startswith("/etc/njordnix/service-secrets/")
            else "600 root:root"
        )
        valid_perms = (expected_perm, "600 root:root")
        if perm_code != 0 or not any(p in perm_out for p in valid_perms):
            return False, f"Invalid permissions on {sec_path}: '{perm_out}'"

    for sec_val in secret_values:
        if not sec_val:
            continue
        quoted_val = shlex.quote(sec_val)
        leak_code, _ = ssh.execute_command(
            f"grep -Fq {quoted_val} /etc/nixos/njordnix-apps.nix",
            logger.info,
            check_exit_code=False,
        )
        if leak_code == 0:
            return False, "Secret value leaked into /etc/nixos/njordnix-apps.nix!"

    if not test_only:
        service_map = {
            "caddy": "caddy",
            "uptime-kuma": "uptime-kuma",
        }
        oci_map = oci_containers or {}
        units_to_check: List[str] = []
        for comp_id in expected_components:
            if comp_id in service_map:
                units_to_check.append(service_map[comp_id])
            elif comp_id in oci_map and oci_map[comp_id]:
                units_to_check.extend(f"podman-{c}" for c in oci_map[comp_id])
            else:
                units_to_check.append(f"podman-{comp_id}")

        for unit in units_to_check:
            deadline = time.monotonic() + service_timeout
            last_state = ""
            while True:
                svc_code, svc_out = ssh.execute_command(
                    f"systemctl is-active {shlex.quote(unit)}",
                    logger.info,
                    check_exit_code=False,
                )
                last_state = svc_out.strip()
                if svc_code == 0 and last_state == "active":
                    break
                if last_state != "activating" or time.monotonic() >= deadline:
                    _, j_out = ssh.execute_command(
                        f"journalctl -u {shlex.quote(unit)} -n 25 --no-pager",
                        logger.info,
                        check_exit_code=False,
                    )
                    return (
                        False,
                        f"Systemd unit '{unit}' is not active: '{last_state}' "
                        f"| journal: {j_out[-400:]}",
                    )
                sleep_fn(3.0)

    return True, "All NixOS invariants and service checks passed."


def _collect_failure_diagnostics(
    ip: str,
    ssh_factory: Callable[..., SSHManager] = SSHManager,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> str:
    """Collects systemd/journalctl diagnostics after a failed nixos-rebuild test."""
    # noinspection PyBroadException
    try:
        diag_ssh = wait_for_ssh(
            ip=ip,
            username="root",
            timeout=20,
            ssh_factory=ssh_factory,
            sleep_fn=sleep_fn,
        )
    except Exception as exc:
        return f"NixOSTargetDriver failed (diagnostics unavailable: {exc})."

    try:
        _, failed_out = diag_ssh.execute_command(
            "systemctl --failed --plain --no-legend --no-pager",
            logger.info,
            check_exit_code=False,
        )
        failed_units: List[str] = []
        for raw_line in failed_out.splitlines():
            unit_name = next(iter(raw_line.split()), "")
            if unit_name:
                failed_units.append(unit_name)

        snippets: List[str] = []
        for unit_name in failed_units[:3]:
            logger.info(f"--- journalctl diagnostics for {unit_name} ---")
            _, j_out = diag_ssh.execute_command(
                f"journalctl -u {shlex.quote(unit_name)} -n 40 --no-pager",
                logger.info,
                check_exit_code=False,
            )
            tail = " ".join(j_out.strip().splitlines()[-5:])
            snippets.append(f"{unit_name}: {tail}" if tail else unit_name)

        # Reset failed state so subsequent isolated component scenarios start clean
        diag_ssh.execute_command(
            "systemctl reset-failed",
            logger.info,
            check_exit_code=False,
        )
        if snippets:
            joined = " | ".join(snippets)
            return f"NixOSTargetDriver failed ({joined[:450]})"
        return "NixOSTargetDriver failed (nixos-rebuild test exited non-zero)."
    finally:
        diag_ssh.close()


def run_nixos_test_suite(
    client: ProxmoxClient,
    node: str,
    template_id: int,
    scenarios: List[Tuple[str, List[str], Dict[str, Any]]],
    test_only: bool = False,
    keep_vm: bool = False,
    timeout: int = 180,
    reader: Optional[ComponentReader] = None,
    ssh_factory: Callable[..., SSHManager] = SSHManager,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> List[NixScenarioResult]:
    """Clones template_id, runs all scenarios sequentially, and cleans up."""
    comp_reader = reader or ComponentReader(
        metadata_path=project_root / "config" / "components_metadata.json",
        templates_path=project_root / "component_templates",
    )
    new_vmid = client.get_next_vmid()
    vm_name = f"njordnix-test-{new_vmid}"
    results: List[NixScenarioResult] = []
    vm_created = False
    vm_ip: Optional[str] = None

    try:
        logger.info(
            f"Cloning NixOS template {template_id} -> VM {new_vmid} ({vm_name})..."
        )
        clone_res = client.clone_vm(
            node=node, vmid=template_id, newid=new_vmid, name=vm_name, full=False
        )
        vm_created = True
        upid = clone_res.get("data")
        if isinstance(upid, str) and upid.startswith("UPID:"):
            wait_for_task(client, node, upid, timeout=timeout, sleep_fn=sleep_fn)

        logger.info(f"Starting VM {new_vmid}...")
        start_res = client.start_vm(node=node, vmid=new_vmid)
        start_upid = start_res.get("data")
        if isinstance(start_upid, str) and start_upid.startswith("UPID:"):
            wait_for_task(client, node, start_upid, timeout=timeout, sleep_fn=sleep_fn)

        ip = wait_for_vm_ip(client, node, new_vmid, timeout=timeout, sleep_fn=sleep_fn)
        vm_ip = ip
        logger.info(f"VM {new_vmid} obtained IP {ip}; waiting for SSH...")
        probe_ssh = wait_for_ssh(
            ip=ip,
            username="root",
            timeout=timeout,
            ssh_factory=ssh_factory,
            sleep_fn=sleep_fn,
        )
        try:
            code, hash_before_raw = probe_ssh.execute_command(
                "sha256sum /etc/nixos/configuration.nix", logger.info
            )
            if code != 0 or not hash_before_raw.split():
                raise RuntimeError("Failed to baseline /etc/nixos/configuration.nix")
            hash_before = next(iter(hash_before_raw.split()), "")
        finally:
            probe_ssh.close()

        driver = NixOSTargetDriver(
            component_reader=comp_reader,
            ssh_factory=ssh_factory,
        )

        for name, comp_ids, global_vars in scenarios:
            logger.info(f"=== Running scenario '{name}': {comp_ids} ===")
            single_comp = next(iter(comp_ids), "") if len(comp_ids) == 1 else ""
            if single_comp:
                logger.info(
                    f"Testing component: {single_comp} (Engine: NIXOS, Mode: VM)"
                )
            rendered = driver.renderer.render_components(comp_ids, global_vars)
            secret_paths = [s.remote_path for s in rendered.secret_files]
            secret_vals: List[str] = []
            for sec in rendered.secret_files:
                for line in sec.content.splitlines():
                    val = (
                        line.split("=", 1)[-1].strip()
                        if "=" in line and not line.startswith("set ")
                        else line.strip()
                    )
                    if (
                        len(val) >= 12
                        and not val.startswith("-----BEGIN ")
                        and not val.startswith("-----END ")
                    ):
                        secret_vals.append(val)

            ok = driver.deploy(
                device={
                    "ip": ip,
                    "username": "root",
                    "allow_auto_add": True,
                    "load_system_keys": False,
                },
                selected_components_data=[{"id": cid} for cid in comp_ids],
                global_vars=global_vars,
                log_callback=logger.info,
                test_only=test_only,
            )
            if not ok:
                fail_detail = _collect_failure_diagnostics(
                    ip=ip,
                    ssh_factory=ssh_factory,
                    sleep_fn=sleep_fn,
                )
                if single_comp:
                    logger.info(
                        f"❌ Component verification failed for {single_comp} "
                        f"[VM / NIXOS]: {fail_detail}"
                    )
                results.append(
                    NixScenarioResult(
                        name,
                        comp_ids,
                        False,
                        fail_detail,
                        vmid=new_vmid,
                        ip=ip,
                    )
                )
                continue

            verify_ssh = wait_for_ssh(
                ip=ip,
                username="root",
                timeout=30,
                ssh_factory=ssh_factory,
                sleep_fn=sleep_fn,
            )
            try:
                inv_ok, inv_msg = verify_nixos_invariants(
                    ssh=verify_ssh,
                    config_hash_before=hash_before,
                    expected_components=comp_ids,
                    expected_secret_paths=secret_paths,
                    secret_values=secret_vals,
                    test_only=test_only,
                    service_timeout=timeout,
                    sleep_fn=sleep_fn,
                    oci_containers=rendered.oci_containers,
                )
                if single_comp:
                    if inv_ok:
                        logger.info(
                            f"✅ Component {single_comp} verified successfully!"
                        )
                    else:
                        logger.info(
                            f"❌ Component verification failed for {single_comp} "
                            f"[VM / NIXOS]: {inv_msg}"
                        )
                results.append(
                    NixScenarioResult(
                        name,
                        comp_ids,
                        inv_ok,
                        inv_msg,
                        vmid=new_vmid,
                        ip=ip,
                    )
                )
            finally:
                verify_ssh.close()
    finally:
        if vm_created and not keep_vm:
            logger.info(f"Cleaning up temporary test VM {new_vmid}...")
            if vm_ip:
                # Release DHCP lease so limited DHCP pools reuse the IP cleanly
                # noinspection PyBroadException
                try:
                    rel_ssh = wait_for_ssh(
                        ip=vm_ip,
                        username="root",
                        timeout=10,
                        ssh_factory=ssh_factory,
                        sleep_fn=sleep_fn,
                    )
                    try:
                        rel_ssh.execute_command(
                            "dhcpcd -k || true", logger.info, check_exit_code=False
                        )
                    finally:
                        rel_ssh.close()
                except Exception as exc:
                    logger.debug(f"DHCP release skipped during cleanup: {exc}")
            # noinspection PyBroadException
            try:
                stop_res = client.stop_vm(node=node, vmid=new_vmid)
                stop_upid = stop_res.get("data")
                if isinstance(stop_upid, str) and stop_upid.startswith("UPID:"):
                    wait_for_task(
                        client, node, stop_upid, timeout=60, sleep_fn=sleep_fn
                    )
            except Exception as exc:
                logger.warning(f"Stop VM {new_vmid} warning: {exc}")
            # noinspection PyBroadException
            try:
                client.destroy_vm(node=node, vmid=new_vmid)
                logger.info(f"Destroyed temporary VM {new_vmid}.")
            except Exception as exc:
                logger.error(f"Failed to destroy VM {new_vmid}: {exc}")

    return results


def save_nixos_results(
    results: List[NixScenarioResult],
    results_file: Optional[Path] = None,
    docs_dir: Optional[Path] = None,
) -> Path:
    """Persists NixOS test outcomes and Markdown reports."""
    target = results_file or (project_root / "tests" / "proxmox_nixos_results.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    report_dir = docs_dir or (
        target.parent / "docs" if results_file else project_root / "docs"
    )
    report_dir.mkdir(parents=True, exist_ok=True)
    existing: Dict[str, Any] = {}
    if target.exists():
        # noinspection PyBroadException
        try:
            loaded = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
        except Exception:  # nosec B110
            existing = {}

    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    ts_slug = now_dt.strftime("%Y%m%d_%H%M%S")
    for res in results:
        status_val = "tested" if res.passed else "failed"
        badge = "PASS" if res.passed else "FAIL"
        for cid in res.components:
            safe_cid = "".join(c if c.isalnum() or c in "-_" else "_" for c in cid)
            rep_name = f"PROXMOX_NIXOS_{safe_cid}_{ts_slug}.md"
            rep_lines = [
                f"# NixOS Proxmox Test Report: `{cid}`",
                "",
                "| Field | Value |",
                "| --- | --- |",
                f"| Component | `{cid}` |",
                "| Target Mode | `VM` |",
                "| Engine | `NIXOS` |",
                f"| Status | **{badge}** |",
                f"| Scenario | `{res.name}` |",
                f"| VMID | `{res.vmid if res.vmid is not None else '—'}` |",
                f"| IP Address | `{res.ip or '—'}` |",
                f"| Tested At (UTC) | `{now_iso}` |",
                "",
                "## Verification Details",
                "",
                f"```\n{res.details}\n```",
                "",
            ]
            (report_dir / rep_name).write_text("\n".join(rep_lines), encoding="utf-8")
            entry: Dict[str, Any] = {
                "status": status_val,
                "last_tested": now_iso,
                "scenario": res.name,
                "details": res.details,
                "report_file": rep_name,
            }
            if res.vmid is not None:
                entry["vmid"] = res.vmid
            if res.ip:
                entry["ip"] = res.ip
            existing[cid] = entry

    target.write_text(
        json.dumps(existing, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return target


def save_verified_nixos_registry(
    results: List[NixScenarioResult],
    registry_path: Optional[Path] = None,
) -> Path:
    """Persists newly passed nixsvc:* services into verified_nixos_services.json."""
    target = registry_path or DEFAULT_VERIFIED_NIXSVC_PATH
    existing_ids = load_verified_nixsvc_ids(target)
    for res in results:
        if not res.passed:
            continue
        for cid in res.components:
            if cid.startswith("nixsvc:"):
                svc_id = cid[len("nixsvc:") :].strip()
                if svc_id:
                    existing_ids.add(svc_id)

    payload = {
        "verified": sorted(existing_ids),
        "source": "proxmox_nixos_test_runner",
        "last_updated": datetime.now(timezone.utc).isoformat(),
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return target


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    """Parses CLI arguments for the NixOS Proxmox test runner."""
    parser = argparse.ArgumentParser(
        description="Run NixOS target-driver integration tests on Proxmox VE."
    )
    parser.add_argument(
        "--components",
        default="",
        help="Comma-separated component IDs (overrides default 3-way matrix).",
    )
    parser.add_argument(
        "--template-id",
        type=int,
        default=0,
        help="Override PROXMOX_NIXOS_TEMPLATE_ID (default from .env or 915).",
    )
    parser.add_argument(
        "--test-only",
        action="store_true",
        help="Run 'nixos-rebuild test' only without 'nixos-rebuild switch'.",
    )
    parser.add_argument(
        "--keep-vm",
        action="store_true",
        help="Keep cloned test VM after completion for manual inspection.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=180,
        help="Timeout in seconds for Proxmox tasks and guest-agent IP discovery.",
    )
    parser.add_argument(
        "--combined",
        action="store_true",
        help="Bundle all --components into one combined nixos-rebuild scenario.",
    )
    parser.add_argument(
        "--curated-batch",
        action="store_true",
        help="Auto-build test queue from core infra + curated app NixOS matches.",
    )
    parser.add_argument(
        "--batch-limit",
        type=int,
        default=20,
        help="Maximum services to run in --curated-batch mode (default 20).",
    )
    parser.add_argument(
        "--include-hardware",
        action="store_true",
        help="Include hardware-dependent modules when building --curated-batch.",
    )
    parser.add_argument(
        "--update-verified",
        action="store_true",
        help="Merge passing nixsvc:* modules into config/verified_nixos_services.json.",
    )
    parser.add_argument(
        "--dry-run-queue",
        action="store_true",
        help="Print --curated-batch queue and skipped items without starting a VM.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:  # pragma: no cover
    """CLI entrypoint."""
    args = parse_args(argv)
    comp_reader = ComponentReader(
        metadata_path=project_root / "config" / "components_metadata.json",
        templates_path=project_root / "component_templates",
    )

    if args.curated_batch:
        catalog = NixOSCatalog()
        queue, skipped = build_curated_nixos_queue(
            catalog=catalog,
            reader=comp_reader,
            limit=args.batch_limit,
            include_hardware=args.include_hardware,
        )
        if args.dry_run_queue:
            print(f"Queue ({len(queue)}): {', '.join(queue)}")
            print(f"Skipped ({len(skipped)}): {skipped}")
            return 0
        scenarios: List[Tuple[str, List[str], Dict[str, Any]]] = [
            (cid.replace(":", "-"), [cid], {}) for cid in queue
        ]
    elif args.components.strip():
        comp_ids = [c.strip() for c in args.components.split(",") if c.strip()]
        if args.combined:
            scenarios = [("custom", comp_ids, {})]
        else:
            scenarios = [(cid, [cid], {}) for cid in comp_ids]
    else:
        scenarios = DEFAULT_MATRIX

    if not scenarios:
        print("No scenarios to run (queue empty).")
        return 0

    client, node, env_tpl_id = build_proxmox_client()
    template_id = args.template_id or env_tpl_id

    results = run_nixos_test_suite(
        client=client,
        node=node,
        template_id=template_id,
        scenarios=scenarios,
        test_only=args.test_only or args.curated_batch,
        keep_vm=args.keep_vm,
        timeout=args.timeout,
        reader=comp_reader,
    )
    save_nixos_results(results)
    if args.update_verified:
        save_verified_nixos_registry(results)

    print("\n=== NixOS Proxmox Test Matrix Summary ===")
    all_passed = True
    for res in results:
        status = "PASS" if res.passed else "FAIL"
        if not res.passed:
            all_passed = False
        print(f"[{status}] {res.name} ({', '.join(res.components)}): {res.details}")
    return 0 if all_passed else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
