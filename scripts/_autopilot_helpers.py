#!/usr/bin/env python3
"""Helper utilities for scripts/component_lifecycle_autopilot.py.

Isolates clock synchronization, Proxmox result diagnostics parsing, and active
Git branch detection so the main autopilot module stays concise and focused.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import socket
import struct
import subprocess  # nosec B404
import time
from pathlib import Path
from typing import Any, Dict

logger = logging.getLogger("component_autopilot")


def parse_autopilot_args() -> argparse.Namespace:
    """Parses CLI arguments for the component lifecycle autopilot."""
    parser = argparse.ArgumentParser(
        description="NjordDeploy Component Lifecycle Autopilot"
    )
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--components", type=str)
    parser.add_argument("--skip-scan", action="store_true")
    parser.add_argument("--skip-sync", action="store_true")
    parser.add_argument("--no-signal", action="store_true")
    parser.add_argument("--template-id", type=int, default=912)
    parser.add_argument("--node", type=str, default="pve")
    parser.add_argument("--mode", type=str, default="lxc")
    parser.add_argument("--engine", type=str, default="docker")
    return parser.parse_args()


def build_python_env(project_root: Path) -> Dict[str, str]:
    """Prepares environment with PYTHONPATH pointing to virtualenv and src."""
    env = os.environ.copy()
    site_dirs = list((project_root / ".venv" / "lib").glob("python*/site-packages"))
    first_site = next(iter(site_dirs), None)
    venv_site = str(first_site) if first_site else ""
    src_dir = str(project_root / "src")
    paths = [p for p in (venv_site, src_dir) if p]
    py_path = ":".join(paths)
    existing = env.get("PYTHONPATH")
    if existing:
        py_path = f"{py_path}:{existing}"
    env["PYTHONPATH"] = py_path
    return env


def ensure_clock_synchronized() -> None:
    """Checks whether the system clock has drifted and resyncs via NTP."""
    ntp_servers = [
        "192.168.178.1",
        "192.168.178.118",
        "time.cloudflare.com",
        "pool.ntp.org",
    ]
    drift = None
    for srv in ntp_servers:
        # noinspection PyBroadException
        try:
            client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            client.settimeout(1.5)
            data = b"\x1b" + 47 * b"\0"
            t_send = time.time()
            client.sendto(data, (srv, 123))
            resp, _ = client.recvfrom(1024)
            t_recv = time.time()
            client.close()
            val = struct.unpack("!12I", resp)[10] - 2208988800
            rtt = t_recv - t_send
            est_server_time = val + (rtt / 2.0)
            drift = abs(t_recv - est_server_time)
            break
        except Exception:  # nosec B112
            continue

    if drift is not None and drift >= 3.0:
        logger.warning(
            "Klokafwijking van %.1fs gedetecteerd (mogelijk na slaapstand). "
            "Klok wordt gesynchroniseerd...",
            drift,
        )
        # noinspection PyBroadException
        try:
            subprocess.run(  # nosec B603 B607
                ["sudo", "-n", "systemctl", "restart", "systemd-timesyncd"],
                check=False,
                timeout=5,
            )
            time.sleep(1.5)
            logger.info("systemd-timesyncd automatisch herstart.")
        except Exception as exc:
            logger.debug("Kon timesyncd niet automatisch herstarten: %s", exc)


def parse_proeftuin_error(
    results_json_path: Path,
    comp_id: str,
    proc: subprocess.CompletedProcess[str],
    success: bool,
) -> str:
    """Extracts concise error diagnostics from proxmox_results.json or process logs."""
    error_details = ""
    if results_json_path.exists():
        # noinspection PyBroadException
        try:
            with open(results_json_path, "r", encoding="utf-8") as rf:
                res_data = json.load(rf)
            comp_records = [r for r in res_data if r.get("component_id") == comp_id]
            if comp_records:
                latest_rec: Dict[str, Any] = next(iter(reversed(comp_records)), {})
                is_http_ok = latest_rec.get("http_ok")
                is_success = latest_rec.get("status") == "success"
                if not is_http_ok or not is_success:
                    err_msg = latest_rec.get("error_message") or ""
                    h_url = latest_rec.get("http_url")
                    error_details = err_msg or f"HTTP check failed: {h_url}"
        except Exception as e_res:
            logger.debug("Could not parse results json: %s", e_res)

    if success or error_details:
        return error_details

    tail_lines = (proc.stderr or "").strip().splitlines()[-4:]
    if not tail_lines:
        stdout_lines = (proc.stdout or "").strip().splitlines()
        err_lines = [
            line.strip()
            for line in stdout_lines
            if any(k in line for k in ("ERROR", "CRITICAL", "Exception", "Traceback"))
        ]
        tail_lines = err_lines[-4:] if err_lines else stdout_lines[-4:]

    if tail_lines:
        return " | ".join(tail_lines)
    return f"Exited with code {proc.returncode}"


def get_active_git_branch(repo_root: Path, fallback: str = "main") -> str:
    """Returns the currently checked-out Git branch name."""
    # noinspection PyBroadException
    try:
        res = subprocess.run(  # nosec B603 B607
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
        branch = (res.stdout or "").strip()
        if res.returncode == 0 and branch and branch != "HEAD":
            return branch
    except Exception as exc:
        logger.debug("Could not detect active git branch: %s", exc)
    return fallback
