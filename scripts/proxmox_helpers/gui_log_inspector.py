# scripts/proxmox_helpers/gui_log_inspector.py
"""Log-line inspection helpers for Proxmox GUI TestRunnerManager SSE events."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any, Tuple

from utils.security_utils import redact_credentials

_MILESTONE_EVENTS: Tuple[Tuple[str, str], ...] = (
    ("TASK [Pull latest service images", "📥 [Fase] Container images ophalen..."),
    (
        "TASK [Ensure container volume",
        "📁 [Fase] Volume directory structuur voorbereiden...",
    ),
    (
        "TASK [Deploy services with Compose]",
        "🚀 [Fase] Containers starten via Compose...",
    ),
    (
        "Running service health verification probe...",
        "🌐 [Fase] Service healthcheck & HTTP Web UI testen...",
    ),
)


def _extract_bracket_mode_engine(
    line: str,
    default_mode: str,
    default_engine: str,
    strict: bool = False,
) -> Tuple[str, str]:
    """Parses trailing '[MODE / ENGINE]' tokens from a runner log line."""
    mode_val = default_mode
    engine_val = default_engine
    if "[" not in line or "]" not in line:
        return mode_val, engine_val
    # noinspection PyBroadException
    try:
        bracket_content = line.rsplit("[", 1)[1].split("]", 1)[0]
        if "/" in bracket_content:
            m_tok, e_tok = bracket_content.split("/", 1)
            clean_m = m_tok.strip().upper()
            clean_e = e_tok.strip().upper()
            if not strict or (
                clean_m in ("LXC", "VM") and clean_e in ("DOCKER", "PODMAN", "NIXOS")
            ):
                mode_val = clean_m
                engine_val = clean_e
    except Exception:  # nosec B110
        pass
    return mode_val, engine_val


def _update_runner_metadata(manager: Any, line: str) -> None:
    """Updates IP, VMID, mode, engine, HTTP probe state, and report filename."""
    if "obtained IP " in line:
        # noinspection PyBroadException
        try:
            _, after_ip = line.split("obtained IP ", 1)
            raw_ip = next(iter(after_ip.strip().split()), "")
            manager.current_ip = raw_ip.rstrip(";") or None
        except Exception:  # nosec B110
            pass

    if "online at" in line:
        tokens = line.rstrip(".").split()
        for idx, tok in enumerate(tokens):
            if tok == "VM" and idx + 1 < len(tokens):
                manager.current_vmid = tokens[idx + 1]
            elif tok == "LXC" and idx + 1 < len(tokens) and tokens[idx + 1].isdigit():
                manager.current_vmid = tokens[idx + 1]
            elif tok == "at" and idx + 1 < len(tokens):
                manager.current_ip = tokens[idx + 1]

    vmid_match = re.search(r"(?:container|VM|vmid)\s+(\d{3,6})", line, re.IGNORECASE)
    if vmid_match:
        manager.current_vmid = vmid_match.group(1)

    if "Target Environment:" in line:
        # noinspection PyBroadException
        try:
            _, env_part = line.split("Target Environment:", 1)
            m_part, e_part = env_part.split("|", 1)
            manager.current_mode = m_part.strip().upper()
            if "Engine:" in e_part:
                _, eng_val = e_part.split("Engine:", 1)
                manager.current_engine = eng_val.strip().upper()
        except Exception:  # nosec B110
            pass

    if "Probing HTTP UI endpoint:" in line:
        # noinspection PyBroadException
        try:
            _, url_part = line.split("Probing HTTP UI endpoint:", 1)
            manager.current_http_url = next(iter(url_part.strip().split()), None)
        except Exception:  # nosec B110
            pass
    elif "Probing HTTP UI for" in line and "at " in line:
        # noinspection PyBroadException
        try:
            _, url_part = line.split("at ", 1)
            manager.current_http_url = next(iter(url_part.strip().split()), None)
        except Exception:  # nosec B110
            pass

    if any(
        token in line
        for token in (
            "HTTP Probe SUCCESS",
            "HTTP Probe: 200",
            "HTTP Probe: 301",
            "HTTP Probe: 302",
            "HTTP Probe: 401",
        )
    ):
        manager.current_http_ok = True
    elif "HTTP Probe FAILED" in line or "HTTP Probe failed after" in line:
        manager.current_http_ok = False
    elif "HTTP Probe SKIPPED" in line:
        manager.current_http_ok = None

    if "Report filename:" in line:
        # noinspection PyBroadException
        try:
            _, rep_part = line.split("Report filename:", 1)
            manager.current_report_file = rep_part.strip()
        except Exception:  # nosec B110
            pass
    elif (
        "Saved human-readable markdown report to:" in line
        or "Saved instance markdown report to:" in line
    ):
        # noinspection PyBroadException
        try:
            split_key = (
                "Saved human-readable markdown report to:"
                if "Saved human-readable markdown report to:" in line
                else "Saved instance markdown report to:"
            )
            _, path_part = line.split(split_key, 1)
            manager.current_report_file = Path(path_part.strip()).name
        except Exception:  # nosec B110
            pass


def _handle_nixos_summary_line(manager: Any, line: str, now_ts: str) -> None:
    """Emits per-component records for NixOS '[PASS]' / '[FAIL]' summary lines."""
    is_pass = "[PASS] " in line
    # noinspection PyBroadException
    try:
        comps_segment = line.split("(", 1)[1].split("):", 1)[0]
        err_detail = line.split("):", 1)[1].strip() if "):" in line else ""
        emitted_any = False
        for raw_cid in comps_segment.split(","):
            cid = raw_cid.strip()
            if not cid:
                continue
            summary_key = f"{cid}_VM_NIXOS"
            if summary_key in manager.seen_terminal_keys:
                continue
            emitted_any = True
            manager.emit_event(
                {
                    "type": "record",
                    "record": {
                        "timestamp": now_ts,
                        "component_id": cid,
                        "mode": "VM",
                        "engine": "NIXOS",
                        "vmid": manager.current_vmid,
                        "ip": manager.current_ip,
                        "status": "success" if is_pass else "failed",
                        "deployment": "success" if is_pass else "failed",
                        "running": is_pass,
                        "http_ok": None,
                        "http_url": None,
                        "error_message": (
                            "" if is_pass else redact_credentials(err_detail)
                        ),
                        "report_file": None,
                        "is_package": False,
                    },
                }
            )
        if emitted_any:
            if is_pass:
                manager.current_run_passed += 1
            else:
                manager.current_run_failures += 1
    except Exception:  # nosec B110
        pass


def _handle_start_line(manager: Any, line: str, now_ts: str, is_package: bool) -> None:
    """Handles 'Testing package:' and 'Testing component:' log lines."""
    marker = "Testing package:" if is_package else "Testing component:"
    _, raw_part = line.split(marker, 1)
    item_id = next(iter(raw_part.strip().split()), "unknown").strip("() ")
    manager.current_component = item_id
    manager.current_http_ok = None
    manager.current_http_url = None
    manager.current_first_run_token = None
    manager.last_failed_key = None
    manager.seen_terminal_keys.clear()
    with manager.subscribers_lock:
        manager.event_history.clear()

    if is_package:
        current_mode, current_engine = _extract_bracket_mode_engine(
            line, manager.current_mode, manager.current_engine
        )
    else:
        current_engine = manager.current_engine
        current_mode = manager.current_mode
        if "Engine:" in line:
            # noinspection PyBroadException
            try:
                _, eng_part = line.split("Engine:", 1)
                eng_token, *_ = eng_part.split(",")
                current_engine = eng_token.strip("() ").upper()
            except Exception:  # nosec B110
                pass
        if "Mode:" in line:
            # noinspection PyBroadException
            try:
                _, mode_part = line.split("Mode:", 1)
                mode_token, *_ = mode_part.split(",")
                current_mode = mode_token.strip("() ").upper()
            except Exception:  # nosec B110
                pass

    manager.current_engine = current_engine
    manager.current_mode = current_mode
    manager.emit_event(
        {
            "type": "record",
            "record": {
                "timestamp": now_ts,
                "component_id": item_id,
                "mode": current_mode,
                "engine": current_engine,
                "vmid": manager.current_vmid,
                "ip": manager.current_ip,
                "status": "running",
                "deployment": "In Progress",
                "running": True,
                "http_ok": None,
                "http_url": None,
                "report_file": manager.current_report_file,
                "is_package": is_package,
            },
        }
    )


def _handle_failure_line(manager: Any, line: str, now_ts: str) -> None:
    """Emits a failure record once per unique component/mode/engine key."""
    comp_id = manager.current_component or "unknown"
    is_pkg = "Package" in line or manager.target_type == "packages"
    mode_val, engine_val = _extract_bracket_mode_engine(
        line, manager.current_mode, manager.current_engine, strict=True
    )
    manager.current_mode = mode_val
    manager.current_engine = engine_val

    fail_key = f"{comp_id}_{mode_val}_{engine_val}"
    manager.seen_terminal_keys.add(fail_key)
    if manager.last_failed_key == fail_key:
        return
    manager.last_failed_key = fail_key
    manager.current_run_failures += 1
    err_msg = line.strip()
    if ":" in line:
        _, err_msg = line.split(":", 1)
        err_msg = err_msg.strip()
    manager.emit_event(
        {
            "type": "record",
            "record": {
                "timestamp": now_ts,
                "component_id": comp_id,
                "mode": mode_val,
                "engine": engine_val,
                "vmid": manager.current_vmid,
                "ip": manager.current_ip,
                "status": "failed",
                "deployment": "failed",
                "running": False,
                "http_ok": manager.current_http_ok,
                "http_url": manager.current_http_url,
                "report_file": manager.current_report_file,
                "error_message": err_msg,
                "is_package": is_pkg,
            },
        }
    )


def inspect_log_line(manager: Any, line: str, _engine: str = "") -> None:
    """Analyzes a runner stdout line and emits structured UI events."""
    if manager.is_aborted:
        return

    now_ts = time.strftime("%Y-%m-%d %H:%M:%S")
    _update_runner_metadata(manager, line)

    if "🔑 [FIRST-RUN] Extracted" in line and ":" in line:
        # noinspection PyBroadException
        try:
            _, token_part = line.split(":", 1)
            manager.current_first_run_token = token_part.strip()
        except Exception:  # nosec B110
            pass
    elif ("[PASS] " in line or "[FAIL] " in line) and "(" in line and "): " in line:
        _handle_nixos_summary_line(manager, line, now_ts)

    if "Testing package:" in line:
        _handle_start_line(manager, line, now_ts, is_package=True)
        return
    if "Testing component:" in line:
        _handle_start_line(manager, line, now_ts, is_package=False)
        return

    if "verified successfully!" in line and "Package" in line:
        manager.current_run_passed += 1
        _, pkg_part = line.split("Package", 1)
        pkg_id = next(iter(pkg_part.strip().split()), "unknown")
        mode_val, engine_val = _extract_bracket_mode_engine(
            line, manager.current_mode, manager.current_engine
        )
        manager.current_mode = mode_val
        manager.current_engine = engine_val
        manager.emit_event(
            {
                "type": "record",
                "record": {
                    "timestamp": now_ts,
                    "component_id": pkg_id,
                    "mode": mode_val,
                    "engine": engine_val,
                    "vmid": manager.current_vmid,
                    "ip": manager.current_ip,
                    "status": "success",
                    "deployment": "success",
                    "running": True,
                    "http_ok": True,
                    "http_url": manager.current_http_url,
                    "report_file": manager.current_report_file,
                    "is_package": True,
                },
            }
        )
        return

    if "verified successfully!" in line and "Component" in line:
        manager.current_run_passed += 1
        _, comp_part = line.split("Component", 1)
        comp_id = next(iter(comp_part.strip().split()), "unknown")
        manager.seen_terminal_keys.add(
            f"{comp_id}_{manager.current_mode}_{manager.current_engine}"
        )
        manager.emit_event(
            {
                "type": "record",
                "record": {
                    "timestamp": now_ts,
                    "component_id": comp_id,
                    "mode": manager.current_mode,
                    "engine": manager.current_engine,
                    "vmid": manager.current_vmid,
                    "ip": manager.current_ip,
                    "status": "success",
                    "deployment": "success",
                    "running": True,
                    "http_ok": manager.current_http_ok,
                    "http_url": manager.current_http_url,
                    "first_run_token": manager.current_first_run_token,
                    "report_file": manager.current_report_file,
                    "is_package": False,
                },
            }
        )
        return

    if (
        "❌ Component verification failed" in line
        or "❌ Package verification failed" in line
        or "❌ Error during test of" in line
    ):
        _handle_failure_line(manager, line, now_ts)
        return

    if "🏷️ Failure Category:" in line or "🏷️ [" in line:
        cat = "Onbekend"
        if "[" in line and "]" in line:
            cat = line.split("[", 1)[1].split("]", 1)[0].strip()
        manager.emit_event({"type": "log", "content": f"🏷️ [Diagnose Categorie] {cat}"})
        return

    for marker, phase_msg in _MILESTONE_EVENTS:
        if marker in line:
            manager.emit_event({"type": "log", "content": phase_msg})
            return

    if "⏭️ Skipping" in line:
        _, skip_part = line.split("Skipping", 1)
        comp_id = next(iter(skip_part.strip().split()), "unknown").strip(":")
        manager.emit_event(
            {
                "type": "record",
                "record": {
                    "timestamp": now_ts,
                    "component_id": comp_id,
                    "mode": manager.current_mode,
                    "engine": manager.current_engine,
                    "vmid": manager.current_vmid,
                    "ip": manager.current_ip,
                    "status": "skipped",
                    "deployment": "skipped",
                    "running": False,
                    "http_ok": None,
                    "http_url": None,
                    "error_message": line.strip(),
                    "is_package": False,
                },
            }
        )
