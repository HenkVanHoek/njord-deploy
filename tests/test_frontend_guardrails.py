# tests/test_frontend_guardrails.py
"""Deterministic CI guardrails enforcing CSP-safe, Lazy AJAX, Zero-Inline UI."""

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"

INLINE_HANDLER_RE = re.compile(
    r"\bon(?:click|change|submit|input|error|load|keyup|keydown|focus|blur|"
    r"mouseover|mouseout)\s*=",
    re.IGNORECASE,
)
JAVASCRIPT_URL_RE = re.compile(r"javascript\s*:", re.IGNORECASE)
LOCATION_RELOAD_RE = re.compile(r"(?:window\.)?location\.reload\s*\(")
BLOCKING_FORM_POST_RE = re.compile(
    r"<form\b[^>]*\bmethod\s*=\s*[\"']post[\"'][^>]*>",
    re.IGNORECASE,
)
SCRIPT_TAG_RE = re.compile(
    r"<script\b([^>]*)>(.*?)</script>",
    re.IGNORECASE | re.DOTALL,
)
DOT_ONCLICK_RE = re.compile(r"\.onclick\s*=")


def _iter_html_templates() -> list[Path]:
    return sorted(SRC_DIR.rglob("*.html"))


def _iter_js_files() -> list[Path]:
    return sorted(SRC_DIR.rglob("*.js"))


def test_no_location_reload_in_src():
    """Zero-tolerance gate: no window.location.reload() or location.reload()."""
    violations: list[str] = []
    for path in _iter_html_templates() + _iter_js_files():
        text = path.read_text(encoding="utf-8")
        for idx, line in enumerate(text.splitlines(), start=1):
            if LOCATION_RELOAD_RE.search(line):
                violations.append(f"{path.relative_to(PROJECT_ROOT)}:{idx}")
    assert not violations, f"Disallowed location.reload() found: {violations}"


def test_no_inline_event_handlers_in_templates():
    """Zero-tolerance gate: no onclick=/onchange=/onsubmit=/etc. in HTML templates."""
    violations: list[str] = []
    for path in _iter_html_templates():
        text = path.read_text(encoding="utf-8")
        for idx, line in enumerate(text.splitlines(), start=1):
            if INLINE_HANDLER_RE.search(line):
                violations.append(f"{path.relative_to(PROJECT_ROOT)}:{idx}")
    assert not violations, f"Inline event handlers found: {violations}"


def test_no_javascript_urls_in_frontend():
    """Zero-tolerance gate: no javascript: URLs in HTML templates or JS files."""
    violations: list[str] = []
    for path in _iter_html_templates() + _iter_js_files():
        text = path.read_text(encoding="utf-8")
        for idx, line in enumerate(text.splitlines(), start=1):
            if JAVASCRIPT_URL_RE.search(line):
                violations.append(f"{path.relative_to(PROJECT_ROOT)}:{idx}")
    assert not violations, f"Disallowed javascript: URLs found: {violations}"


def test_no_inline_executable_scripts_in_templates():
    """All JS logic must live in external .js files; only passive data blocks ok."""
    allowed_data_types = {
        "application/json",
        "application/ld+json",
        "text/markdown",
    }
    violations: list[str] = []
    for path in _iter_html_templates():
        text = path.read_text(encoding="utf-8")
        for match in SCRIPT_TAG_RE.finditer(text):
            attrs = match.group(1)
            body = match.group(2).strip()
            has_src = re.search(r"\bsrc\s*=", attrs, re.IGNORECASE) is not None
            type_match = re.search(
                r"\btype\s*=\s*[\"']([^\"']+)[\"']", attrs, re.IGNORECASE
            )
            script_type = type_match.group(1).lower() if type_match else ""
            if has_src:
                continue
            if script_type in allowed_data_types:
                continue
            if body:
                violations.append(str(path.relative_to(PROJECT_ROOT)))
    assert not violations, f"Inline executable <script> found in: {violations}"


def test_no_blocking_form_post_redirects_in_templates():
    """Mutations must use Lazy AJAX fetch() instead of blocking <form method='post'>."""
    violations: list[str] = []
    for path in _iter_html_templates():
        text = path.read_text(encoding="utf-8")
        if BLOCKING_FORM_POST_RE.search(text):
            violations.append(str(path.relative_to(PROJECT_ROOT)))
    assert not violations, f"Blocking form POST found in: {violations}"


def test_no_dot_onclick_assignments_in_js():
    """Ratchet gate: prevent introducing any new .onclick = assignments in JS."""
    legacy_ratchet = {
        "src/configurator_app/static/js/app.js": 2,
        "src/editor_app/static/editor.v2.js": 9,
        "src/editor_app/static/ui_render_utils.js": 2,
    }
    violations: list[str] = []
    for path in _iter_js_files():
        rel = str(path.relative_to(PROJECT_ROOT))
        text = path.read_text(encoding="utf-8")
        count = sum(1 for line in text.splitlines() if DOT_ONCLICK_RE.search(line))
        allowed = legacy_ratchet.get(rel, 0)
        if count > allowed:
            violations.append(f"{rel}: found {count}, ratchet max {allowed}")
    assert not violations, f"New .onclick assignments exceeded ratchet: {violations}"


def test_fetch_calls_include_same_origin_credentials():
    """Every direct fetch() call in JS must use credentials: 'same-origin'."""
    violations: list[str] = []
    fetch_call_re = re.compile(r"\bfetch\s*\(")
    cred_re = re.compile(r"credentials\s*:\s*[\"']same-origin[\"']")

    for path in _iter_js_files():
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        for idx, line in enumerate(lines):
            if not fetch_call_re.search(line):
                continue
            window_chunk = "\n".join(lines[idx : min(idx + 8, len(lines))])
            # Wrapper functions like fetchAPI/fetchJson/fetchText add credentials
            if re.search(r"fetch\s*\(\s*url\s*,\s*\{", window_chunk) and cred_re.search(
                window_chunk
            ):
                continue
            if not cred_re.search(window_chunk):
                violations.append(f"{path.relative_to(PROJECT_ROOT)}:{idx + 1}")
    assert (
        not violations
    ), f"fetch() calls missing credentials: 'same-origin': {violations}"
