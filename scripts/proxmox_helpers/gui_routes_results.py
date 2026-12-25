# scripts/proxmox_helpers/gui_routes_results.py
"""Proxmox GUI routes for reports, PDF export, screenshot serving, and results."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Dict, List, Tuple, Union

from flask import Flask, Response, jsonify, request, send_from_directory
from werkzeug.security import safe_join

from utils.security_utils import redact_credentials

logger = logging.getLogger("proxmox_gui")


def _load_component_results(results_file: Path) -> List[Dict[str, Any]]:
    """Loads recent component test results with credential redaction."""
    items: List[Dict[str, Any]] = []
    if not results_file.exists():
        return items
    # noinspection PyBroadException
    try:
        with open(results_file, "r", encoding="utf-8") as f:
            history_data = json.load(f)
            if isinstance(history_data, list):
                for rec in history_data[-200:]:
                    if isinstance(rec, dict):
                        rec_copy = rec.copy()
                        rec_copy["is_package"] = False
                        err_msg = rec_copy.get("error_message")
                        if isinstance(err_msg, str):
                            masked = redact_credentials(err_msg)
                            rec_copy["error_message"] = (
                                masked[:200] + "... (truncated)"
                                if len(masked) > 200
                                else masked
                            )
                        items.append(rec_copy)
    except Exception as exc:
        logger.warning(f"Failed to read results file: {exc}")
    return items


def _load_package_results(pkg_results_file: Path) -> List[Dict[str, Any]]:
    """Loads package/stack test results in unified dashboard format."""
    items: List[Dict[str, Any]] = []
    if not pkg_results_file.exists():
        return items
    # noinspection PyBroadException
    try:
        with open(pkg_results_file, "r", encoding="utf-8") as f:
            pkg_history = json.load(f)
            if isinstance(pkg_history, list):
                for prec in pkg_history:
                    if not isinstance(prec, dict):
                        continue
                    comp_statuses = prec.get("components", {})
                    running_count = sum(
                        1
                        for c in comp_statuses.values()
                        if isinstance(c, dict) and c.get("running")
                    )
                    total_comps = len(comp_statuses)
                    items.append(
                        {
                            "timestamp": prec.get("timestamp") or "",
                            "component_id": prec.get("package_id"),
                            "package_name": prec.get("package_name"),
                            "mode": (prec.get("mode") or "LXC").upper(),
                            "engine": (prec.get("engine") or "DOCKER").upper(),
                            "vmid": prec.get("vmid"),
                            "ip": prec.get("ip"),
                            "deployment": prec.get("deployment") or "success",
                            "running": (
                                running_count == total_comps and total_comps > 0
                            ),
                            "running_details": f"{running_count}/{total_comps} Apps",
                            "http_ok": prec.get("status") == "success",
                            "status": prec.get("status", "success"),
                            "error_message": prec.get("error_message", ""),
                            "report_file": prec.get("report_file", ""),
                            "is_package": True,
                            "components": comp_statuses,
                        }
                    )
    except Exception as exc:
        logger.warning(f"Failed to read package results file: {exc}")
    return items


def _load_nixos_results(nix_results_file: Path) -> List[Dict[str, Any]]:
    """Loads NixOS VM test results in unified dashboard format."""
    items: List[Dict[str, Any]] = []
    if not nix_results_file.exists():
        return items
    # noinspection PyBroadException
    try:
        nix_data = json.loads(nix_results_file.read_text(encoding="utf-8"))
        if isinstance(nix_data, dict):
            for cid, nrec in nix_data.items():
                if not isinstance(nrec, dict):
                    continue
                raw_ts = str(nrec.get("last_tested") or "")
                ts_clean = raw_ts.replace("T", " ").split(".", 1)[0]
                is_ok = str(nrec.get("status") or "failed").lower() == "tested"
                raw_details = str(nrec.get("details") or "")
                masked_err = "" if is_ok else redact_credentials(raw_details)
                if len(masked_err) > 200:
                    masked_err = masked_err[:200] + "... (truncated)"
                items.append(
                    {
                        "timestamp": ts_clean or raw_ts,
                        "component_id": str(cid),
                        "mode": "VM",
                        "engine": "NIXOS",
                        "vmid": nrec.get("vmid") or "—",
                        "ip": nrec.get("ip") or "—",
                        "deployment": "success" if is_ok else "failed",
                        "running": is_ok,
                        "http_ok": None,
                        "http_url": None,
                        "status": "success" if is_ok else "failed",
                        "error_message": masked_err,
                        "report_file": str(
                            nrec.get("report_file") or f"PROXMOX_NIXOS_{cid}.md"
                        ),
                        "is_package": False,
                    }
                )
    except Exception as exc:
        logger.warning(f"Failed to read NixOS results file: {exc}")
    return items


def register_results_routes(app: Flask, gui_mod: Any, runner_mgr: Any) -> None:
    """Register report viewing, PDF export, image serving, and results routes."""

    @app.route("/api/report", methods=["GET"])
    def get_report() -> Response:
        docs_dir = gui_mod.project_root / "docs"
        report_type = request.args.get("type", "latest")
        target_file = request.args.get("file", "").strip()
        comp_id = request.args.get("component", "").strip()

        target_path = gui_mod._resolve_report_path(
            docs_dir=docs_dir,
            report_type=report_type,
            target_file=target_file,
            comp_id=comp_id,
        )
        if target_path and target_path.is_file():
            content = target_path.read_text(encoding="utf-8")
            return jsonify(
                {"report": content, "filename": target_path.name, "success": True}
            )
        nix_fallback = gui_mod._build_nixos_fallback_report(target_file, comp_id)
        if nix_fallback:
            fname, md_content = nix_fallback
            return jsonify({"report": md_content, "filename": fname, "success": True})
        return jsonify({"report": "", "filename": "", "success": False})

    @app.route("/api/report/pdf", methods=["GET"])
    def export_report_pdf() -> Union[Response, Tuple[Response, int]]:
        docs_dir = gui_mod.project_root / "docs"
        report_type = request.args.get("type", "latest")
        target_file = request.args.get("file", "").strip()
        comp_id = request.args.get("component", "").strip()

        target_path = gui_mod._resolve_report_path(
            docs_dir=docs_dir,
            report_type=report_type,
            target_file=target_file,
            comp_id=comp_id,
        )
        content = ""
        pdf_stem = ""
        if target_path and target_path.is_file():
            content = target_path.read_text(encoding="utf-8")
            pdf_stem = target_path.stem
        else:
            nix_fallback = gui_mod._build_nixos_fallback_report(target_file, comp_id)
            if nix_fallback:
                fname, content = nix_fallback
                pdf_stem = Path(fname).stem

        if not content:
            return jsonify({"error": "Report file not found"}), 404

        pdf_bytes = gui_mod.render_markdown_to_pdf(content, docs_dir)
        if not pdf_bytes:
            return jsonify({"error": "Failed to generate PDF"}), 500

        response = Response(pdf_bytes, mimetype="application/pdf")
        response.headers["Content-Disposition"] = (
            f'attachment; filename="{pdf_stem}.pdf"'
        )
        return response

    @app.route("/images/<path:filename>", methods=["GET"])
    @app.route("/docs/images/<path:filename>", methods=["GET"])
    def serve_docs_image(filename: str) -> Union[Response, Tuple[Response, int]]:
        images_dir = os.path.abspath(
            str((gui_mod.project_root / "docs" / "images").resolve())
        )
        safe_path = safe_join(images_dir, filename)
        if not safe_path:
            return jsonify({"error": "Access denied"}), 403
        norm_path = os.path.normpath(safe_path)
        if not norm_path.startswith(images_dir + os.sep) or not os.path.isfile(
            norm_path
        ):
            return jsonify({"error": "Image not found"}), 404
        rel_posix = Path(os.path.relpath(norm_path, images_dir)).as_posix()
        return send_from_directory(images_dir, rel_posix)

    @app.route("/api/results", methods=["GET"])
    def get_results() -> Response:
        tests_dir = gui_mod.project_root / "tests"
        combined: List[Dict[str, Any]] = []
        combined.extend(_load_component_results(tests_dir / "proxmox_results.json"))
        combined.extend(
            _load_package_results(tests_dir / "proxmox_package_results.json")
        )
        combined.extend(_load_nixos_results(tests_dir / "proxmox_nixos_results.json"))
        return jsonify(combined)

    @app.route("/api/results/clear", methods=["POST"])
    def clear_results() -> Union[Response, Tuple[Response, int]]:
        tests_dir = gui_mod.project_root / "tests"
        results_file = tests_dir / "proxmox_results.json"
        pkg_results_file = tests_dir / "proxmox_package_results.json"
        nix_results_file = tests_dir / "proxmox_nixos_results.json"
        # noinspection PyBroadException
        try:
            with open(results_file, "w", encoding="utf-8") as f:
                json.dump([], f)
                f.write("\n")
            if pkg_results_file.exists():
                with open(pkg_results_file, "w", encoding="utf-8") as f:
                    json.dump([], f)
                    f.write("\n")
            if nix_results_file.exists():
                with open(nix_results_file, "w", encoding="utf-8") as f:
                    json.dump({}, f)
                    f.write("\n")
            runner_mgr.results_history = []
            return jsonify({"success": True})
        except Exception as exc:
            logger.error(f"Failed to clear results file: {exc}")
            return (
                jsonify({"success": False, "error": "Failed to clear results file."}),
                500,
            )
