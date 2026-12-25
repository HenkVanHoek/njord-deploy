# scripts/proxmox_helpers/reporting.py
"""Shared Markdown reporting and Signal notification helpers for Proxmox runners."""

from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import requests

logger = logging.getLogger("proxmox_helpers.reporting")


def format_markdown_table(headers: List[str], rows: List[List[str]]) -> List[str]:
    """Formats markdown table with aligned columns to satisfy IDE linters."""
    cols = len(headers)
    widths = [len(h) for h in headers]
    for r in rows:
        for idx in range(cols):
            cell_val = str(r[idx]) if idx < len(r) else ""
            if len(cell_val) > widths[idx]:
                widths[idx] = len(cell_val)
    hdr_cells = [h.ljust(widths[i]) for i, h in enumerate(headers)]
    header_str = "| " + " | ".join(hdr_cells) + " |"
    sep_str = "|:" + "-|:".join("-" * widths[i] for i in range(cols)) + "-|"
    lines = [header_str, sep_str]
    for r in rows:
        row_cells = [
            (str(r[i]) if i < len(r) else "").ljust(widths[i]) for i in range(cols)
        ]
        row_str = "| " + " | ".join(row_cells) + " |"
        lines.append(row_str)
    return lines


def build_signal_report_message(
    results_summary: List[Dict[str, Any]],
    matrix: List[Tuple[str, str]],
    passed_count: int,
    skipped_count: int,
    failed_count: int,
) -> str:
    """Builds a structured, human-readable notification message for Proxmox tests."""
    if not results_summary:
        overall_status = "❌ INCOMPLETE / NO TESTS EXECUTED"
    elif failed_count == 0:
        overall_status = "✅ ALL SUCCESSFUL"
    else:
        overall_status = "❌ FAILED"

    envs_desc = ", ".join(f"{m.upper()}+{e.upper()}" for m, e in matrix)
    tested_components: List[str] = []
    for r in results_summary:
        cid = r.get("component_id")
        if cid and cid not in tested_components:
            tested_components.append(cid)

    if len(tested_components) == 1:
        first_comp, *_ = tested_components
        header = f"🚢 NjordDeploy Proxmox Test Report: {first_comp}"
        comp_line = f"Component: {first_comp}\n"
    elif 1 < len(tested_components) <= 8:
        header = (
            f"🚢 NjordDeploy Proxmox Test Report ({len(tested_components)} components)"
        )
        comp_line = f"Components: {', '.join(tested_components)}\n"
    elif len(tested_components) > 8:
        header = (
            f"🚢 NjordDeploy Proxmox Test Report ({len(tested_components)} components)"
        )
        subset = tested_components[:6]
        comp_line = (
            f"Components: {len(tested_components)} items ({', '.join(subset)}, ...)\n"
        )
    else:
        header = "🚢 NjordDeploy Proxmox Test Report"
        comp_line = ""

    signal_msg = (
        f"{header}\n"
        f"{comp_line}"
        f"Environments: {envs_desc}\n"
        f"Status: {overall_status}\n"
        f"Total tested: {len(results_summary)}\n"
        f"Passed: {passed_count}\n"
        f"Skipped: {skipped_count}\n"
        f"Failed: {failed_count}"
    )

    if passed_count > 0 and len(tested_components) > 1 and passed_count <= 8:
        passed_list = [
            f"{r['component_id']}"
            + (
                f" ({r.get('mode', 'LXC')}/{r.get('engine', 'DOCKER')})"
                if len(matrix) > 1
                else ""
            )
            for r in results_summary
            if r.get("status") == "success"
        ]
        signal_msg += f"\nPassed: {', '.join(passed_list)}"

    if skipped_count > 0 and skipped_count <= 8:
        skipped_list = [
            f"{r['component_id']}"
            + (
                f" ({r.get('mode', 'LXC')}/{r.get('engine', 'DOCKER')})"
                if len(matrix) > 1
                else ""
            )
            for r in results_summary
            if r.get("status") == "skipped"
        ]
        signal_msg += f"\nSkipped: {', '.join(skipped_list)}"

    if failed_count > 0:
        failed_list = [
            f"{r['component_id']} ({r.get('mode', 'LXC')}/{r.get('engine', 'DOCKER')})"
            for r in results_summary
            if r.get("status") not in ("success", "skipped")
        ]
        signal_msg += f"\nFailed: {', '.join(failed_list)}"

    return signal_msg


def build_package_signal_report_message(
    results_summary: List[Dict[str, Any]],
    passed_count: int,
    failed_count: int,
) -> str:
    """Builds a structured, human-readable notification message for package tests."""
    overall_status = "✅ ALL SUCCESSFUL" if failed_count == 0 else "❌ FAILED"

    tested_packages: List[str] = []
    for r in results_summary:
        pid = r.get("package_id")
        if pid and pid not in tested_packages:
            tested_packages.append(pid)

    if len(tested_packages) == 1:
        first_pkg, *_ = tested_packages
        header = f"🚢 NjordDeploy Proxmox Package Test Report: {first_pkg}"
        pkg_line = f"Package: {first_pkg}\n"
    elif 1 < len(tested_packages) <= 8:
        header = (
            f"🚢 NjordDeploy Proxmox Package Test Report "
            f"({len(tested_packages)} packages)"
        )
        pkg_line = f"Packages: {', '.join(tested_packages)}\n"
    elif len(tested_packages) > 8:
        header = (
            f"🚢 NjordDeploy Proxmox Package Test Report "
            f"({len(tested_packages)} packages)"
        )
        subset_pkgs = tested_packages[:6]
        pkg_line = (
            f"Packages: {len(tested_packages)} items "
            f"({', '.join(subset_pkgs)}, ...)\n"
        )
    else:
        header = "🚢 NjordDeploy Proxmox Package Test Report"
        pkg_line = ""

    signal_msg = (
        f"{header}\n"
        f"{pkg_line}"
        f"Status: {overall_status}\n"
        f"Total packages tested: {len(results_summary)}\n"
        f"Passed: {passed_count}\n"
        f"Failed: {failed_count}"
    )

    if passed_count > 0 and len(tested_packages) > 1 and passed_count <= 8:
        passed_list = [
            f"{r['package_id']} ({r.get('mode', 'LXC')})"
            for r in results_summary
            if r.get("status") == "success"
        ]
        signal_msg += f"\nPassed: {', '.join(passed_list)}"

    if failed_count > 0:
        failed_list = [
            f"{r['package_id']} ({r.get('mode')})"
            for r in results_summary
            if r.get("status") != "success"
        ]
        signal_msg += f"\nFailed: {', '.join(failed_list)}"

    return signal_msg


def send_signal_message(message: str) -> None:
    """Sends a Signal message using the configured Signal API in the environment."""
    signal_api = os.getenv("SIGNAL_API")
    signal_sender = os.getenv("SIGNAL_SENDER")
    signal_recipient = os.getenv("SIGNAL_RECIPIENT")

    if not (signal_api and signal_sender and signal_recipient):
        logger.debug(
            "Signal notification skipped: "
            "SIGNAL_API, SIGNAL_SENDER, or SIGNAL_RECIPIENT not set."
        )
        return

    logger.info("Sending Signal notification...")
    # noinspection PyBroadException
    try:
        payload = {
            "message": message,
            "number": signal_sender,
            "recipients": [signal_recipient],
        }
        res = requests.post(signal_api, json=payload, timeout=15)
        if res.status_code in (200, 201):
            logger.info("Signal notification sent successfully.")
        else:
            logger.error(
                f"Failed to send Signal message. "
                f"Status: {res.status_code}, Response: {res.text}"
            )
    except Exception as e:
        logger.error(f"Error sending Signal message: {e}")


def _append_component_screenshots(
    md_lines: List[str], results: List[Dict[str, Any]], engine: str
) -> None:
    """Appends the Web UI screenshot section for component test reports."""
    screenshots_records = [r for r in results if r.get("screenshot_path")]
    if not screenshots_records:
        return
    md_lines.extend(["", "## Visual Verification & Web UI Screenshots", ""])
    for s_rec in screenshots_records:
        cid = s_rec.get("component_id", "service")
        smode = (s_rec.get("mode") or "LXC").upper()
        sengine = (s_rec.get("engine") or engine).upper()
        surl = s_rec.get("http_url") or "N/A"
        vmid_val = s_rec.get("vmid", "—")
        ip_val = s_rec.get("ip", "—")
        md_lines.extend(
            [
                f"### Component: `{cid}` ({smode} + {sengine})",
                f"- **Web UI Endpoint:** [{surl}]({surl})",
                f"- **Target Mode:** `{smode}` | **Engine:** `{sengine}`",
                f"- **VM ID:** {vmid_val} | **IP:** `{ip_val}`",
                "",
                f"![{cid} Web UI]({s_rec['screenshot_path']})",
                "",
            ]
        )


def _append_component_first_run(
    md_lines: List[str], results: List[Dict[str, Any]], engine: str
) -> None:
    """Appends the First-Run Credentials & Onboarding Verification section."""
    first_run_records = [
        r for r in results if r.get("first_run_token") or r.get("first_run_auth_type")
    ]
    if not first_run_records:
        return
    md_lines.extend(["", "## 🔑 First-Run Credentials & Onboarding Verification", ""])
    fr_headers = [
        "Component ID",
        "Target",
        "Engine",
        "Auth Type",
        "Extracted Setup Key / Token",
        "Status",
    ]
    fr_rows: List[List[str]] = []
    for f_rec in first_run_records:
        cid = f_rec.get("component_id", "service")
        fmode = (f_rec.get("mode") or "LXC").upper()
        fengine = (f_rec.get("engine") or engine).upper()
        atype = f_rec.get("first_run_auth_type") or "none"
        token = f_rec.get("first_run_token")
        missing = f_rec.get("first_run_token_missing", False)
        if token:
            display_text, f_status = f"`{token}`", "✅ EXTRACTED"
        elif missing:
            display_text, f_status = "*Missing in container logs*", "⚠️ TOKEN MISSING"
        elif atype == "wizard":
            display_text, f_status = "*Onboarding Wizard*", "ℹ️ WIZARD"
        elif atype == "preconfigured":
            display_text, f_status = "*Preconfigured in variables*", "ℹ️ PRECONFIGURED"
        else:
            display_text, f_status = "—", "ℹ️ NONE"
        fr_rows.append(
            [
                f"`{cid}`",
                f"`{fmode}`",
                f"`{fengine}`",
                f"`{atype}`",
                display_text,
                f_status,
            ]
        )
    md_lines.extend(format_markdown_table(fr_headers, fr_rows))
    md_lines.append("")


def write_component_markdown_report(
    report_path: Path,
    results: List[Dict[str, Any]],
    failed_count: int,
    title_suffix: str = "",
    engine: str = "docker",
) -> None:
    """Writes a clean, formatted Markdown report of component test outcomes."""
    total_count = len(results)
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    title = "Proxmox Automated Component Testing Report"
    if title_suffix:
        title += f" - {title_suffix}"

    skipped_count = sum(1 for r in results if r.get("status") == "skipped")
    passed_count = sum(1 for r in results if r.get("status") == "success")

    md_lines = [
        f"# {title}",
        "",
        f"**Run Timestamp:** {timestamp}",
        (
            f"**Execution Profile:** `{engine}` | "
            f"**Total Tested:** {total_count} | "
            f"**Passed:** {passed_count} | "
            f"**Skipped:** {skipped_count} | "
            f"**Failed:** {failed_count}"
        ),
        "",
        "## Results Table",
        "",
    ]

    res_headers = [
        "Date / Time",
        "Component ID",
        "Target",
        "Engine",
        "VM ID",
        "IP Address",
        "Deployment",
        "Containers",
        "HTTP",
        "Status",
    ]
    res_rows: List[List[str]] = []
    for record in results:
        if record["status"] == "success":
            status_emoji = "✅ PASS"
        elif record["status"] == "skipped":
            status_emoji = "⚠️ SKIPPED"
        else:
            status_emoji = "❌ FAIL"
        rec_mode = record.get("mode", "LXC").upper()
        rec_engine = record.get("engine", engine).upper()
        rec_time = record.get("timestamp") or timestamp
        http_val = (
            "N/A"
            if record["http_ok"] is None
            else ("OK" if record["http_ok"] else "FAIL")
        )
        res_rows.append(
            [
                rec_time,
                f"`{record['component_id']}`",
                f"`{rec_mode}`",
                f"`{rec_engine}`",
                str(record["vmid"]),
                record["ip"] or "N/A",
                str(record["deployment"]),
                "Running" if record["running"] else "Stopped",
                http_val,
                f"**{status_emoji}**",
            ]
        )

    md_lines.extend(format_markdown_table(res_headers, res_rows))
    _append_component_screenshots(md_lines, results, engine)
    _append_component_first_run(md_lines, results, engine)

    md_lines.extend(["", "## Details & Failures", ""])
    has_failures = False
    for record in results:
        if record["status"] not in ("success", "skipped"):
            has_failures = True
            rec_mode = record.get("mode", "LXC").upper()
            rec_engine = record.get("engine", engine).upper()
            cid = record["component_id"]
            md_lines.extend(
                [
                    f"### Component: `{cid}` ({rec_mode} + {rec_engine})",
                    f"- **Target Mode:** `{rec_mode}`",
                    f"- **Engine:** `{rec_engine}`",
                    f"- **VMID:** {record['vmid']}",
                    f"- **IP:** {record['ip'] or 'N/A'}",
                    f"- **Deployment Outcome:** {record['deployment']}",
                    "- **Error / Logs:**",
                    "```",
                    record["error_message"] or "Unknown error",
                    "```",
                    "",
                ]
            )

    if not has_failures:
        md_lines.append(
            "All components completed execution and verification successfully!"
        )

    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(md_lines).rstrip() + "\n")


def update_master_markdown_report(
    history: List[Dict[str, Any]], project_root: Path
) -> None:
    """Consolidates latest test results into docs/PROXMOX_TESTS.md."""
    # noinspection PyBroadException
    try:
        docs_dir = project_root / "docs"
        docs_dir.mkdir(exist_ok=True)
        latest_report_path = docs_dir / "PROXMOX_TESTS.md"

        comp_meta_file = project_root / "config" / "components_metadata.json"
        cat_ids: set[str] = set()
        if comp_meta_file.exists():
            # noinspection PyBroadException
            try:
                with open(comp_meta_file, "r", encoding="utf-8") as cmf:
                    cat_meta = json.load(cmf)
                    cat_ids = set(cat_meta.get("components", {}).keys())
            except Exception as cmf_err:
                logger.debug(f"Could not load components metadata: {cmf_err}")

        latest_map: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
        for h_item in history:
            cid = h_item.get("component_id")
            if cat_ids and cid not in cat_ids:
                continue
            h_mode = (h_item.get("mode") or "lxc").upper()
            h_eng = (h_item.get("engine") or "docker").upper()
            latest_map[(str(cid), h_mode, h_eng)] = h_item

        consolidated_records = list(latest_map.values())
        consolidated_records.sort(
            key=lambda x: (
                str(x.get("component_id", "")),
                str(x.get("mode", "")),
                str(x.get("engine", "")),
            )
        )
        total_failed_hist = sum(
            1
            for r in consolidated_records
            if r.get("status") not in ("success", "skipped")
        )
        write_component_markdown_report(
            latest_report_path,
            consolidated_records,
            total_failed_hist,
            title_suffix="All Components Master Matrix",
            engine="MATRIX (4 envs)",
        )
        logger.info(
            f"Updated consolidated master report at: {latest_report_path} "
            f"({len(consolidated_records)} permutations)"
        )
    except Exception as rep_err:
        logger.warning(f"Could not write master PROXMOX_TESTS.md: {rep_err}")


def _append_package_component_details(
    md_lines: List[str], components_data: Dict[str, Any]
) -> None:
    """Appends per-component health, screenshot, and first-run tables for a package."""
    md_lines.extend(["", "#### Component Health Status:", ""])
    comp_headers = [
        "Component ID",
        "Container Running",
        "HTTP UI Port",
        "Log Error (Traceback/Fatal)",
        "Version",
        "Status",
    ]
    comp_rows: List[List[str]] = []
    for comp_id, comp_record in components_data.items():
        running = "Running" if comp_record.get("running") else "Stopped"
        http_val = (
            "N/A"
            if comp_record.get("http_ok") is None
            else ("OK" if comp_record.get("http_ok") else "FAIL")
        )
        log_err = "Yes ❌" if comp_record.get("logs_error") else "None"
        ver = comp_record.get("detected_version") or "unknown"
        comp_status = (
            "✅ OK"
            if comp_record.get("running")
            and (comp_record.get("http_ok") is None or comp_record.get("http_ok"))
            else "❌ FAILED"
        )
        comp_rows.append([f"`{comp_id}`", running, http_val, log_err, ver, comp_status])
    md_lines.extend(format_markdown_table(comp_headers, comp_rows))

    pkg_shots = [
        (cid, crec)
        for cid, crec in components_data.items()
        if crec.get("screenshot_path")
    ]
    if pkg_shots:
        md_lines.extend(["", "#### Web UI Screenshots:", ""])
        for cid, crec in pkg_shots:
            surl = crec.get("http_url") or "N/A"
            md_lines.extend(
                [
                    f"##### Component: `{cid}`",
                    f"- **Endpoint:** [{surl}]({surl})",
                    "",
                    f"![{cid} Web UI]({crec['screenshot_path']})",
                    "",
                ]
            )

    first_run_entries = [
        (cid, crec)
        for cid, crec in components_data.items()
        if crec.get("first_run_token") or crec.get("first_run_auth_type")
    ]
    if first_run_entries:
        md_lines.extend(
            ["", "#### 🔑 First-Run Credentials & Onboarding Verification:", ""]
        )
        fr_headers = [
            "Component ID",
            "Auth Type",
            "Extracted Setup Key / Token",
            "Status",
        ]
        fr_rows: List[List[str]] = []
        for cid, crec in first_run_entries:
            atype = crec.get("first_run_auth_type") or "none"
            token = crec.get("first_run_token")
            if token:
                display_text, f_status = f"`{token}`", "✅ EXTRACTED"
            elif atype == "wizard":
                display_text, f_status = "*Onboarding Wizard*", "ℹ️ WIZARD"
            elif atype == "preconfigured":
                display_text, f_status = (
                    "*Preconfigured in variables*",
                    "ℹ️ PRECONFIGURED",
                )
            elif atype == "log_token":
                display_text, f_status = (
                    "*Missing in container logs*",
                    "⚠️ TOKEN MISSING",
                )
            else:
                display_text, f_status = "—", "ℹ️ NONE"
            fr_rows.append([f"`{cid}`", f"`{atype}`", display_text, f_status])
        md_lines.extend(format_markdown_table(fr_headers, fr_rows))
        md_lines.append("")


def write_package_markdown_report(
    report_path: Path,
    results: List[Dict[str, Any]],
    failed_count: int,
) -> None:
    """Writes a clean, formatted Markdown report of package test outcomes."""
    total_count = len(results)
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    md_lines = [
        "# Proxmox Automated Package Testing Report",
        "",
        f"**Run Timestamp:** {timestamp}",
        (
            f"**Total Packages Tested:** {total_count} | "
            f"**Passed:** {total_count - failed_count} | "
            f"**Failed:** {failed_count}"
        ),
        "",
        "## Packages Summary Table",
        "",
    ]

    pkg_headers = [
        "Package ID",
        "Package Name",
        "Target",
        "Engine",
        "VM ID",
        "IP Address",
        "Deployment",
        "Status",
    ]
    pkg_rows: List[List[str]] = []
    for record in results:
        mode_val = (record.get("mode") or "lxc").upper()
        engine_val = (record.get("engine") or "docker").upper()
        status_emoji = "✅ PASS" if record["status"] == "success" else "❌ FAIL"
        pkg_rows.append(
            [
                f"`{record['package_id']}`",
                str(record["package_name"]),
                mode_val,
                engine_val,
                str(record["vmid"]),
                record["ip"] or "N/A",
                str(record["deployment"]),
                f"**{status_emoji}**",
            ]
        )
    md_lines.extend(format_markdown_table(pkg_headers, pkg_rows))
    md_lines.extend(["", "## Detailed Components Verification Status", ""])

    for record in results:
        mode_val = (record.get("mode") or "lxc").upper()
        engine_val = (record.get("engine") or "docker").upper()
        md_lines.extend(
            [
                f"### Package: `{record['package_id']}` ({record['package_name']})",
                f"- **Target:** {mode_val} | **Engine:** {engine_val}",
                f"- **VMID:** {record['vmid']}",
                f"- **IP:** {record['ip'] or 'N/A'}",
                f"- **Deployment:** {record['deployment']}",
                (
                    "- **Overall Status:** "
                    f"{'✅ PASS' if record['status'] == 'success' else '❌ FAIL'}"
                ),
            ]
        )

        components_data = record.get("components", {})
        if components_data:
            _append_package_component_details(md_lines, components_data)

        if record.get("error_message"):
            md_lines.extend(
                [
                    "",
                    "**Error / Failures Message:**",
                    "```",
                    record["error_message"],
                    "```",
                ]
            )
        md_lines.extend(["", "---", ""])

    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(md_lines).rstrip() + "\n")
