# src/drivers/nixos_driver.py
"""Zero-footprint NixOS remote target driver communicating via SSH/SFTP."""

import logging
import re
import shlex
from pathlib import PurePosixPath
from typing import Any, Callable, Dict, List, Optional

from drivers.nixos_renderer import (
    NJORDNIX_CREDENTIAL_DIR,
    NJORDNIX_SERVICE_CREDENTIAL_DIR,
    NixConfigRenderer,
    NixRenderResult,
    NixSecretFile,
)
from drivers.nixos_schema import NixSchemaValidator
from drivers.target_driver import TargetDriver
from managers.ssh_manager import SSHManager

logger = logging.getLogger(__name__)

MANAGED_NIX_FILE = "/etc/nixos/njordnix-apps.nix"
FORBIDDEN_NIX_FILE = "/etc/nixos/configuration.nix"


class NixOSTargetDriver(TargetDriver):
    """Deploys NjordDeploy components to a remote NixOS host over SSH/SFTP.

    Design invariants:
    - Never installs or requires a remote agent on the target machine.
    - Never touches ``/etc/nixos/configuration.nix``; manages only
      ``/etc/nixos/njordnix-apps.nix``.
    - Never places secrets in Nix files; pushes them via SFTP to
      ``/etc/njordnix/secrets/<component>_<key>`` with mode ``0600`` (``root:root``).
    - Runs ``nixos-rebuild dry-build`` pre-check first, then ``nixos-rebuild test``,
      and proceeds to ``nixos-rebuild switch`` only on exit code 0 (unless
      ``test_only=True``).
    """

    def __init__(
        self,
        component_reader: Any,
        renderer: Optional[NixConfigRenderer] = None,
        schema_validator: Optional[NixSchemaValidator] = None,
        ssh_factory: Optional[Callable[..., SSHManager]] = None,
        managed_nix_path: str = MANAGED_NIX_FILE,
    ):
        self.reader = getattr(component_reader, "reader", component_reader)
        self.validator = schema_validator or NixSchemaValidator()
        self.renderer = renderer or NixConfigRenderer(
            component_reader=self.reader,
            schema_validator=self.validator,
        )
        self.ssh_factory: Callable[..., SSHManager] = ssh_factory or SSHManager
        self.managed_nix_path = self._validate_managed_nix_path(managed_nix_path)

    @property
    def driver_name(self) -> str:
        """Returns the target driver name."""
        return "nixos"

    @staticmethod
    def _validate_managed_nix_path(target_path: str) -> str:
        """Enforces strict isolation from /etc/nixos/configuration.nix."""
        resolved = str(PurePosixPath(target_path))
        if resolved == FORBIDDEN_NIX_FILE or not resolved.endswith(".nix"):
            raise ValueError(
                f"Refusing unsafe Nix target path '{target_path}': "
                f"{FORBIDDEN_NIX_FILE} must never be modified."
            )
        return resolved

    @staticmethod
    def _validate_secret_path(secret_path: str) -> None:
        """Ensures secrets reside strictly under NjordNix secret directories."""
        allowed_prefixes = (
            f"{NJORDNIX_CREDENTIAL_DIR}/",
            f"{NJORDNIX_SERVICE_CREDENTIAL_DIR}/",
        )
        if not secret_path.startswith(allowed_prefixes) or ".." in secret_path:
            raise ValueError(f"Unsafe secret file path: '{secret_path}'")

    def _deploy_secret(
        self,
        ssh: SSHManager,
        secret: NixSecretFile,
        log_callback: Callable[[str], None],
    ) -> bool:
        """Uploads a single secret via SFTP and enforces 0600 root:root."""
        self._validate_secret_path(secret.remote_path)
        parent_dir = shlex.quote(str(PurePosixPath(secret.remote_path).parent))
        if secret.group != "root":
            ssh.execute_command(f"mkdir -p {parent_dir}", log_callback)
        ok, msg = ssh.upload_content(secret.content.encode("utf-8"), secret.remote_path)
        if not ok:
            log_callback(
                f"ERROR: Failed to upload secret '{secret.remote_path}': {msg}"
            )
            return False

        quoted_path = shlex.quote(secret.remote_path)
        if secret.group == "root":
            perm_cmd = f"chown root:root {quoted_path} && chmod 0600 {quoted_path}"
        else:
            quoted_grp = shlex.quote(secret.group)
            quoted_mode = shlex.quote(secret.mode)
            perm_cmd = (
                f"if getent group {quoted_grp} >/dev/null 2>&1; then "
                f"chown root:{quoted_grp} {quoted_path} && "
                f"chmod {quoted_mode} {quoted_path}; "
                f"else chown root:root {quoted_path} && chmod 0600 {quoted_path}; fi"
            )
        exit_code, _ = ssh.execute_command(perm_cmd, log_callback)
        if exit_code != 0:
            log_callback(
                f"ERROR: Failed to set {secret.mode} on '{secret.remote_path}'."
            )
            return False
        log_callback(
            f"INFO: Secret '{secret.remote_path}' deployed with mode "
            f"{secret.mode} ({secret.owner}:{secret.group})."
        )
        return True

    @staticmethod
    def _extract_major_minor(raw: str) -> Optional[str]:
        """Extracts NN.NN NixOS release series (e.g. '25.05') from channel/version."""
        match = re.search(r"(\d{2}\.\d{2})", raw or "")
        return match.group(1) if match else None

    def _check_target_channel_alignment(
        self,
        ssh: SSHManager,
        log_callback: Callable[[str], None],
    ) -> None:
        """Warns if remote NixOS series differs from synced local catalog channel."""
        sync_status = self.renderer.catalog.get_sync_status()
        catalog_channel = str(sync_status.get("channel") or "")
        catalog_series = self._extract_major_minor(catalog_channel)
        if not catalog_series:
            return
        code, version_out = ssh.execute_command(
            "cat /run/current-system/nixos-version 2>/dev/null || "
            "nixos-version 2>/dev/null || true",
            lambda _msg: None,
        )
        if code != 0 or not isinstance(version_out, str):
            return
        target_series = self._extract_major_minor(version_out)
        if target_series and target_series != catalog_series:
            log_callback(
                f"WARNING: Target host runs NixOS {target_series} while local "
                f"catalog is synced to {catalog_channel}. Some options may differ."
            )

    def _ensure_remote_directories(
        self,
        ssh: SSHManager,
        log_callback: Callable[[str], None],
    ) -> bool:
        """Creates required target directories without touching configuration.nix."""
        nix_parent = shlex.quote(str(PurePosixPath(self.managed_nix_path).parent))
        secrets_dir = shlex.quote(NJORDNIX_CREDENTIAL_DIR)
        svc_secrets_dir = shlex.quote(NJORDNIX_SERVICE_CREDENTIAL_DIR)
        cmd = (
            f"mkdir -p {nix_parent} {secrets_dir} {svc_secrets_dir} && "
            f"chown root:root {secrets_dir} && chmod 0700 {secrets_dir} && "
            f"chown root:root {svc_secrets_dir} && chmod 0711 {svc_secrets_dir}"
        )
        exit_code, _ = ssh.execute_command(cmd, log_callback)
        if exit_code != 0:
            log_callback("ERROR: Failed to prepare NixOS target directories.")
            return False
        return True

    @staticmethod
    def _run_dry_build_precheck(
        ssh: SSHManager,
        global_vars: Dict[str, Any],
        log_callback: Callable[[str], None],
    ) -> bool:
        """Runs nixos-rebuild dry-build to catch eval errors and local builds."""
        raw_skip = global_vars.get("NIXOS_SKIP_DRY_BUILD", False)
        skip_dry_build = (
            raw_skip.strip().lower() in ("1", "true", "yes", "on")
            if isinstance(raw_skip, str)
            else bool(raw_skip)
        )
        if skip_dry_build:
            log_callback("INFO: Skipping 'nixos-rebuild dry-build' pre-check.")
            return True

        log_callback("INFO: Running 'nixos-rebuild dry-build' pre-check on target...")
        dry_code, dry_output = ssh.execute_command(
            "nixos-rebuild dry-build", log_callback
        )
        if dry_code != 0:
            log_callback(
                f"ERROR: 'nixos-rebuild dry-build' failed with exit code "
                f"{dry_code}. Aborting before 'nixos-rebuild test'."
            )
            return False

        if isinstance(dry_output, str) and "will be built" in dry_output:
            log_callback(
                "WARNING: 'nixos-rebuild dry-build' succeeded, but one or more "
                "derivations require local compilation."
            )
        else:
            log_callback(
                "INFO: 'nixos-rebuild dry-build' succeeded "
                "(evaluation & cache check OK)."
            )
        return True

    @staticmethod
    def _collect_expected_units(render_result: NixRenderResult) -> List[str]:
        """Collects systemd service units that must be active after activation."""
        units: List[str] = []
        for container_names in render_result.oci_containers.values():
            for cname in container_names:
                unit = f"podman-{cname}.service"
                if unit not in units:
                    units.append(unit)
        if "services.onlyoffice.enable = true;" in render_result.nix_content or any(
            sec.group in ("nginx", "onlyoffice") for sec in render_result.secret_files
        ):
            units.append("nginx.service")
        if "services.onlyoffice.enable = true;" in render_result.nix_content:
            units.append("onlyoffice-docservice.service")
        return units

    def _verify_activated_services(
        self,
        ssh: SSHManager,
        render_result: NixRenderResult,
        log_callback: Callable[[str], None],
    ) -> bool:
        """Verifies activated systemd units are healthy, healing tmpfiles once."""
        units = self._collect_expected_units(render_result)
        if not units:
            return True

        quoted_units = " ".join(shlex.quote(u) for u in units)
        check_cmd = f"sleep 2 && systemctl is-active --quiet {quoted_units}"
        active_code, _ = ssh.execute_command(check_cmd, log_callback)
        if active_code == 0:
            return True

        log_callback(
            "WARNING: One or more NixOS units did not activate cleanly; "
            "refreshing tmpfiles/sockets and retrying..."
        )
        heal_steps = ["systemd-tmpfiles --create"]
        if (
            "virtualisation.podman.dockerSocket.enable = true;"
            in render_result.nix_content
        ):
            heal_steps.append("systemctl restart podman.socket")
        heal_steps.append(
            f"systemctl reset-failed {quoted_units} && systemctl restart {quoted_units}"
        )
        ssh.execute_command(" && ".join(heal_steps), log_callback)

        recheck_code, _ = ssh.execute_command(check_cmd, log_callback)
        if recheck_code == 0:
            log_callback("INFO: Recovered NixOS service units are now active.")
            return True

        ssh.execute_command(
            f"systemctl status {quoted_units} --no-pager -n 15",
            log_callback,
        )
        log_callback(
            "ERROR: One or more NixOS service units failed to reach active state."
        )
        return False

    @staticmethod
    def _log_failed_systemd_units(
        ssh: SSHManager,
        log_callback: Callable[[str], None],
    ) -> None:
        """Captures failed systemd units and journal tails on rebuild error."""
        _, failed_out = ssh.execute_command(
            "systemctl --failed --no-legend --plain --no-pager",
            lambda _msg: None,
        )
        failed_lines = [
            line.strip()
            for line in (failed_out or "").splitlines()
            if line.strip() and line.strip() != "ok"
        ]
        if not failed_lines:
            return
        log_callback(
            "DIAGNOSTIC: Failed systemd units on target:\n"
            + "\n".join(failed_lines[:5])
        )
        first_unit = failed_lines[0].split()[0]
        ssh.execute_command(
            f"journalctl -u {shlex.quote(first_unit)} -n 12 --no-pager",
            log_callback,
        )

    def _run_nixos_rebuild_phases(
        self,
        ssh: SSHManager,
        render_result: NixRenderResult,
        global_vars: Dict[str, Any],
        log_callback: Callable[[str], None],
        test_only: bool,
    ) -> bool:
        """Executes dry-build, nixos-rebuild test, health check, and switch."""
        if not self._run_dry_build_precheck(ssh, global_vars, log_callback):
            return False

        log_callback("INFO: Running 'nixos-rebuild test' on target...")
        test_code, _ = ssh.execute_command("nixos-rebuild test", log_callback)
        if test_code != 0:
            self._log_failed_systemd_units(ssh, log_callback)
            log_callback(
                f"ERROR: 'nixos-rebuild test' failed with exit code {test_code}. "
                "Aborting before 'nixos-rebuild switch'."
            )
            return False

        log_callback("INFO: 'nixos-rebuild test' succeeded (exit code 0).")
        if not self._verify_activated_services(ssh, render_result, log_callback):
            log_callback(
                "ERROR: Activated NixOS services failed health check. "
                "Aborting before 'nixos-rebuild switch'."
            )
            return False

        if test_only or bool(global_vars.get("NIXOS_TEST_ONLY")):
            log_callback("INFO: test_only enabled; skipping 'nixos-rebuild switch'.")
            return True

        log_callback("INFO: Running 'nixos-rebuild switch' on target...")
        switch_code, _ = ssh.execute_command("nixos-rebuild switch", log_callback)
        if switch_code != 0:
            self._log_failed_systemd_units(ssh, log_callback)
            log_callback(f"ERROR: 'nixos-rebuild switch' failed (exit {switch_code}).")
            return False

        return self._verify_activated_services(ssh, render_result, log_callback)

    def deploy(
        self,
        device: Dict[str, Any],
        selected_components_data: List[Dict[str, Any]],
        global_vars: Dict[str, Any],
        log_callback: Callable[[str], None],
        test_only: bool = False,
    ) -> bool:
        """Renders Nix config, pushes secrets + njordnix-apps.nix, and activates."""
        component_ids = [
            str(comp["id"])
            for comp in selected_components_data
            if isinstance(comp, dict) and comp.get("id")
        ]
        if not component_ids:
            log_callback("ERROR: No valid components selected for NixOS deployment.")
            return False

        log_callback(
            f"INFO: Rendering NixOS configuration for {len(component_ids)} "
            f"component(s): {', '.join(component_ids)}"
        )
        render_result = self.renderer.render_components(component_ids, global_vars)
        for warning in render_result.warnings:
            log_callback(f"WARNING: {warning}")

        ip = str(device.get("ip") or "")
        ssh = self.ssh_factory(
            hostname=ip,
            username=str(device.get("username") or "root"),
            password=str(device.get("password") or ""),
            port=int(device.get("port") or 22),
            allow_auto_add=bool(device.get("allow_auto_add", False)),
            load_system_keys=bool(device.get("load_system_keys", True)),
        )

        connected, conn_msg = ssh.connect()
        if not connected:
            log_callback(
                f"ERROR: SSH connection to NixOS target {ip} failed: {conn_msg}"
            )
            return False

        try:
            if not self._ensure_remote_directories(ssh, log_callback):
                return False

            for secret in render_result.secret_files:
                if not self._deploy_secret(ssh, secret, log_callback):
                    return False

            ok, upload_msg = ssh.upload_content(
                render_result.nix_content.encode("utf-8"),
                self.managed_nix_path,
            )
            if not ok:
                log_callback(
                    f"ERROR: Failed to upload {self.managed_nix_path}: {upload_msg}"
                )
                return False

            quoted_nix = shlex.quote(self.managed_nix_path)
            nix_perm_cmd = f"chown root:root {quoted_nix} && chmod 0644 {quoted_nix}"
            perm_code, _ = ssh.execute_command(nix_perm_cmd, log_callback)
            if perm_code != 0:
                log_callback(
                    f"ERROR: Failed to set permissions on {self.managed_nix_path}."
                )
                return False

            self._check_target_channel_alignment(ssh, log_callback)
            if not self._run_nixos_rebuild_phases(
                ssh, render_result, global_vars, log_callback, test_only
            ):
                return False

            if not (test_only or bool(global_vars.get("NIXOS_TEST_ONLY"))):
                log_callback(
                    f"SUCCESS: NixOS node {ip} activated via {self.managed_nix_path}."
                )
            return True
        finally:
            ssh.close()
