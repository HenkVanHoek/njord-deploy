# scripts/proxmox_helpers/gui_pdf.py
"""Report resolution, Markdown-to-PDF rendering, and NixOS fallback report builders."""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import shutil
import subprocess  # nosec B404
import tempfile
from pathlib import Path
from typing import Callable, Optional, Tuple

from utils.security_utils import redact_credentials

logger = logging.getLogger("proxmox_gui")

_PDF_STYLE_BLOCK = (
    "<style>\n"
    "  @page { size: A4; margin: 15mm; }\n"
    "  body {\n"
    "    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', "
    "Roboto, Helvetica, Arial, sans-serif;\n"
    "    color: #1e293b; background: #ffffff; margin: 0; padding: 0;\n"
    "    line-height: 1.5; font-size: 13px;\n"
    "  }\n"
    "  h1 { font-size: 20px; color: #0f172a; border-bottom: 2px solid "
    "#e2e8f0; padding-bottom: 8px; margin-top: 0; page-break-after: avoid; }\n"
    "  h2 { font-size: 16px; color: #1e293b; border-bottom: 1px solid "
    "#e2e8f0; padding-bottom: 4px; margin-top: 22px; page-break-after: avoid; }\n"
    "  h3 { font-size: 14px; color: #334155; margin-top: 16px; "
    "page-break-after: avoid; }\n"
    "  h4 { font-size: 13px; color: #475569; margin-top: 14px; "
    "page-break-after: avoid; }\n"
    "  h5 { font-size: 12px; color: #64748b; margin-top: 12px; "
    "page-break-after: avoid; }\n"
    "  table {\n"
    "    width: 100%; border-collapse: collapse; margin: 12px 0 18px 0;\n"
    "    font-size: 11px; page-break-inside: avoid;\n"
    "  }\n"
    "  th, td { border: 1px solid #cbd5e1; padding: 5px 8px; text-align: left; }\n"
    "  th { background-color: #f1f5f9; font-weight: 600; color: #334155; }\n"
    "  tr:nth-child(even) { background-color: #f8fafc; }\n"
    "  code {\n"
    "    background: #f1f5f9; border: 1px solid #e2e8f0; padding: 1px 4px;\n"
    "    border-radius: 3px; font-family: ui-monospace, SFMono-Regular, "
    "Menlo, monospace; font-size: 11px;\n"
    "  }\n"
    "  pre {\n"
    "    background: #f8fafc; border: 1px solid #e2e8f0; padding: 8px;\n"
    "    border-radius: 4px; font-size: 11px; page-break-inside: avoid;\n"
    "  }\n"
    "  img {\n"
    "    max-width: 100%; max-height: 280px; object-fit: contain;\n"
    "    border-radius: 6px; border: 1px solid #cbd5e1; display: block;\n"
    "    margin: 6px 0 12px 0; page-break-inside: avoid;\n"
    "  }\n"
    "  a { color: #2563eb; text-decoration: none; }\n"
    "  hr { border: none; border-top: 1px solid #e2e8f0; margin: 20px 0; }\n"
    "</style>\n"
)


def resolve_report_path(
    docs_dir: Path,
    report_type: str = "latest",
    target_file: str = "",
    comp_id: str = "",
) -> Optional[Path]:
    """Resolves target markdown report path based on query parameters."""
    docs_resolved = docs_dir.resolve()
    valid_reports = (
        {
            f.name: f
            for f in docs_resolved.iterdir()
            if f.is_file() and f.name.endswith(".md")
        }
        if docs_resolved.is_dir()
        else {}
    )

    if target_file:
        clean_name = os.path.basename(target_file)
        if clean_name in valid_reports:
            return valid_reports[clean_name]
        if clean_name.startswith("PROXMOX_NIXOS_"):
            return None

    if comp_id:
        clean_comp_id = re.sub(r"[^a-zA-Z0-9_-]", "", comp_id)
        if clean_comp_id:
            matching = sorted(
                [
                    f
                    for f in valid_reports.values()
                    if f.name.startswith("PROXMOX_") and clean_comp_id in f.name
                ],
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            cand = next(iter(matching), None)
            if cand:
                return cand

    package_reports = sorted(
        [
            f
            for f in valid_reports.values()
            if f.name.startswith("PROXMOX_PACKAGE_TESTS_")
        ],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    component_report = valid_reports.get("PROXMOX_TESTS.md")
    package_summary = valid_reports.get("PROXMOX_PACKAGE_TESTS.md")

    if report_type == "package":
        return next(iter(package_reports), package_summary)
    if report_type == "component":
        return component_report

    latest_pkg = next(iter(package_reports), None)
    if latest_pkg and component_report:
        if latest_pkg.stat().st_mtime > component_report.stat().st_mtime:
            return latest_pkg
        return component_report
    return latest_pkg or component_report or package_summary


def render_html_to_pdf_bytes(full_html: str) -> Optional[bytes]:
    """Renders HTML string to A4 PDF bytes via Playwright or headless Chromium."""
    try:
        from playwright.sync_api import sync_playwright  # type: ignore

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.set_content(full_html, wait_until="load")
            pdf_bytes = page.pdf(
                format="A4",
                margin={
                    "top": "15mm",
                    "bottom": "15mm",
                    "left": "15mm",
                    "right": "15mm",
                },
                print_background=True,
                display_header_footer=True,
                header_template="<div></div>",
                footer_template=(
                    '<div style="font-size: 9px; color: #94a3b8; '
                    "font-family: sans-serif; width: 100%; text-align: right; "
                    'padding-right: 15mm;">'
                    'Page <span class="pageNumber"></span> of '
                    '<span class="totalPages"></span> | NjordDeploy Test Report</div>'
                ),
            )
            browser.close()
            return pdf_bytes
    except ImportError:
        pass

    browser_bin = (
        shutil.which("google-chrome")
        or shutil.which("chromium")
        or shutil.which("chromium-browser")
    )
    if not browser_bin:
        logger.error("PDF export failed: neither playwright nor chromium/chrome found.")
        return None

    with tempfile.TemporaryDirectory() as tmp_dir:
        html_path = Path(tmp_dir) / "report.html"
        pdf_path = Path(tmp_dir) / "report.pdf"
        html_path.write_text(full_html, encoding="utf-8")
        proc = subprocess.run(  # nosec B603
            [
                browser_bin,
                "--headless=new",
                "--disable-gpu",
                "--no-pdf-header-footer",
                f"--print-to-pdf={pdf_path}",
                html_path.as_uri(),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
        )
        if proc.returncode == 0 and pdf_path.is_file():
            data = pdf_path.read_bytes()
            return data if data else None
        logger.error(
            f"Headless browser PDF generation failed (rc={proc.returncode}): "
            f"{proc.stderr[:250]}"
        )
        return None


def render_markdown_to_pdf(
    markdown_text: str,
    docs_dir: Path,
    project_root: Path,
    html_to_pdf_fn: Callable[[str], Optional[bytes]] = render_html_to_pdf_bytes,
) -> Optional[bytes]:
    """Renders markdown text into an A4 PDF with embedded images."""
    # noinspection PyBroadException
    try:
        import mistune  # type: ignore
    except ImportError as err:
        logger.error(f"Required PDF export package missing: {err}")
        return None

    # noinspection PyBroadException
    try:
        rendered_html = mistune.html(markdown_text)
        html_content = (
            rendered_html if isinstance(rendered_html, str) else str(rendered_html)
        )

        def embed_img(match: re.Match) -> str:
            rel_path = match.group(1)
            if rel_path.startswith("docs/"):
                img_file = (project_root / rel_path).resolve()
            else:
                img_file = (docs_dir / rel_path).resolve()
            if img_file.exists() and (
                img_file.is_relative_to(docs_dir.resolve())
                or img_file.is_relative_to(project_root.resolve())
            ):
                data = base64.b64encode(img_file.read_bytes()).decode("ascii")
                ext = img_file.suffix.lstrip(".").lower() or "png"
                return f'src="data:image/{ext};base64,{data}"'
            return match.group(0)

        html_content = re.sub(
            r'src="((?:docs/)?images/[^"]+)"', embed_img, html_content
        )
        full_html = (
            "<!DOCTYPE html>\n<html>\n<head>\n"
            '<meta charset="utf-8">\n'
            f"{_PDF_STYLE_BLOCK}"
            "</head>\n<body>\n"
            f"{html_content}\n"
            "</body>\n</html>"
        )
        return html_to_pdf_fn(full_html)
    except Exception as err:
        logger.error(f"Failed to generate PDF from markdown: {err}")
        return None


def build_nixos_fallback_report(
    project_root: Path, target_file: str, comp_id: str
) -> Optional[Tuple[str, str]]:
    """Synthesizes Markdown report content from proxmox_nixos_results.json."""
    nix_file = project_root / "tests" / "proxmox_nixos_results.json"
    if not nix_file.exists():
        return None
    # noinspection PyBroadException
    try:
        data = json.loads(nix_file.read_text(encoding="utf-8"))
    except Exception:  # nosec B110
        return None
    if not isinstance(data, dict):
        return None

    lookup_cid = comp_id.strip()
    if not lookup_cid and target_file.startswith("PROXMOX_NIXOS_"):
        stem = Path(target_file).stem
        lookup_cid = stem[len("PROXMOX_NIXOS_") :].strip()
    rec = data.get(lookup_cid)
    if not isinstance(rec, dict):
        return None

    status_label = "PASS" if rec.get("status") == "tested" else "FAIL"
    details = redact_credentials(str(rec.get("details") or ""))
    md = "\n".join(
        [
            f"# NixOS Proxmox Test Report: `{lookup_cid}`",
            "",
            "| Field | Value |",
            "| --- | --- |",
            f"| Component | `{lookup_cid}` |",
            "| Target Mode | `VM` |",
            "| Engine | `NIXOS` |",
            f"| Status | **{status_label}** |",
            f"| Scenario | `{rec.get('scenario', lookup_cid)}` |",
            f"| VMID | `{rec.get('vmid', '—')}` |",
            f"| IP Address | `{rec.get('ip', '—')}` |",
            f"| Last Tested | `{rec.get('last_tested', '—')}` |",
            "",
            "## Verification Details",
            "",
            f"```\n{details}\n```",
            "",
        ]
    )
    out_name = os.path.basename(target_file) or f"PROXMOX_NIXOS_{lookup_cid}.md"
    return out_name, md
