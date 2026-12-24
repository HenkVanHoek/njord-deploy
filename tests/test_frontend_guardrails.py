# tests/test_frontend_guardrails.py
"""Deterministic CI guardrails enforcing CSP-safe, Lazy AJAX, Zero-Inline UI."""

import re
from html.parser import HTMLParser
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
DOT_ONCLICK_RE = re.compile(r"\.onclick\s*=")


class _InlineScriptCollector(HTMLParser):
    """Collects <script> tag attributes and inline bodies via stdlib HTMLParser."""

    def __init__(self) -> None:
        super().__init__()
        self._in_script = False
        self._current_attrs: dict[str, str] = {}
        self._current_chunks: list[str] = []
        self.scripts: list[tuple[dict[str, str], str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "script":
            self._in_script = True
            self._current_attrs = {k.lower(): (v or "") for k, v in attrs}
            self._current_chunks = []

    def handle_data(self, data: str) -> None:
        if self._in_script:
            self._current_chunks.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script" and self._in_script:
            self.scripts.append((self._current_attrs, "".join(self._current_chunks)))
            self._in_script = False
            self._current_attrs = {}
            self._current_chunks = []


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
        parser = _InlineScriptCollector()
        parser.feed(path.read_text(encoding="utf-8"))
        for attrs, raw_body in parser.scripts:
            body = raw_body.strip()
            has_src = "src" in attrs
            script_type = attrs.get("type", "").strip().lower()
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
        "src/editor_app/static/ui_render_utils.js": 2,
    }
    violations: list[str] = []
    for path in _iter_js_files():
        rel = path.relative_to(PROJECT_ROOT).as_posix()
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
