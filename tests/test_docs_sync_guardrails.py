"""CMMI Level 5 Defect Prevention: Documentation & Catalog Sync Guardrails.

Verifies deterministically that derived documentation, badges, catalog counts,
and internal Markdown links never lag behind the Single Source of Truth
(`config/components_metadata.json`).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
METADATA_PATH = PROJECT_ROOT / "config" / "components_metadata.json"
README_PATH = PROJECT_ROOT / "README.md"
SUPPORTED_SERVICES_PATH = PROJECT_ROOT / "docs" / "SUPPORTED_SERVICES.md"
CATALOG_PATH = PROJECT_ROOT / "docs" / "CATALOG.md"
LATEST_RUN_PATH = PROJECT_ROOT / "docs" / "test-reports" / "LATEST_RUN.md"

TRACKED_GUIDE_DOCS = [
    PROJECT_ROOT / "docs" / "FAQ.md",
    PROJECT_ROOT / "docs" / "GETTING_STARTED_FOR_BEGINNERS.md",
    PROJECT_ROOT / "docs" / "EDITOR_FEATURE_GUIDE.md",
]

# Gitignored local-only strategy/launch docs: checked when present locally,
# skipped cleanly on GitHub Actions CI where they are absent by design.
OPTIONAL_LOCAL_DOCS = [
    PROJECT_ROOT / "docs" / "COMMUNITY_LAUNCH_KIT.md",
    PROJECT_ROOT / "docs" / "MARKETING_PLAN.md",
]

LINK_CHECK_DOCS = [
    README_PATH,
    PROJECT_ROOT / "docs" / "ARCHITECTURE.md",
    *TRACKED_GUIDE_DOCS,
]

MD_LINK_PATTERN = re.compile(r'!?\[[^\]]*\]\(([^)]+)\)|(?:href|src)="([^"]+)"')
STALE_PLUS_COUNT_PATTERN = re.compile(
    r"\b(\d+)\+\s*(?:curated|verified|modular|pre-tested|available|one-click|"
    r"self-hosted|services|components|apps|applications|stacks)\b",
    re.IGNORECASE,
)


def _load_sst_counts() -> tuple[dict, dict]:
    """Load components and packages from the Single Source of Truth."""
    data = json.loads(METADATA_PATH.read_text(encoding="utf-8"))
    components = data.get("components", {})
    packages = data.get("packages", {})
    assert isinstance(components, dict) and components, "SST components missing"
    assert isinstance(packages, dict) and packages, "SST packages missing"
    return components, packages


def test_supported_services_matches_sst() -> None:
    """docs/SUPPORTED_SERVICES.md must match config/components_metadata.json."""
    components, _ = _load_sst_counts()
    content = SUPPORTED_SERVICES_PATH.read_text(encoding="utf-8")
    table_rows = [
        line
        for line in content.splitlines()
        if line.startswith("| ")
        and not line.startswith("| Service ")
        and not line.startswith("|---")
    ]
    assert len(table_rows) == len(components), (
        f"docs/SUPPORTED_SERVICES.md has {len(table_rows)} rows, "
        f"but config/components_metadata.json defines {len(components)} components. "
        "Run: python scripts/generate_services_doc.py"
    )


def test_catalog_doc_matches_sst() -> None:
    """docs/CATALOG.md must list all SST components and turnkey stacks."""
    components, packages = _load_sst_counts()
    content = CATALOG_PATH.read_text(encoding="utf-8")

    comp_rows = re.findall(r"^\| `([^`]+)` \|", content, flags=re.MULTILINE)
    assert set(comp_rows) == set(components.keys()), (
        "docs/CATALOG.md component set differs from components_metadata.json. "
        "Run: python scripts/generate_component_readmes.py"
    )

    stack_links = re.findall(r"\(stacks/([^/]+)/README\.md\)", content)
    assert set(stack_links) == set(packages.keys()), (
        "docs/CATALOG.md stack set differs from components_metadata.json. "
        "Run: python scripts/generate_component_readmes.py"
    )


def test_readme_badges_and_counts_match_sst() -> None:
    """README.md badges and catalog counts must not lag behind SST."""
    components, packages = _load_sst_counts()
    comp_count = len(components)
    pkg_count = len(packages)
    expected_floor = (comp_count // 10) * 10

    readme = README_PATH.read_text(encoding="utf-8")

    catalog_badge = re.search(r"Catalog-(\d+)%20Services", readme)
    assert catalog_badge is not None, "Missing Catalog services badge in README.md"
    assert int(catalog_badge.group(1)) == comp_count, (
        f"README.md Catalog badge shows {catalog_badge.group(1)} Services, "
        f"expected {comp_count}."
    )

    fleet_badge = re.search(r"Fleet%20Health-(\d+)%2F(\d+)%20Stacks", readme)
    assert fleet_badge is not None, "Missing Fleet Health stacks badge in README.md"
    passed_stacks, total_stacks = int(fleet_badge.group(1)), int(fleet_badge.group(2))
    assert passed_stacks == pkg_count and total_stacks == pkg_count, (
        f"README.md Fleet Health badge shows {passed_stacks}/{total_stacks} Stacks, "
        f"expected {pkg_count}/{pkg_count}."
    )

    quick_link = re.search(r"<strong>(\d+)\s+App Catalog</strong>", readme)
    assert quick_link is not None, "Missing App Catalog quick-link count in README.md"
    assert int(quick_link.group(1)) == comp_count, (
        f"README.md quick-link shows {quick_link.group(1)} App Catalog, "
        f"expected {comp_count}."
    )

    for match in STALE_PLUS_COUNT_PATTERN.finditer(readme):
        claimed = int(match.group(1))
        assert expected_floor <= claimed <= comp_count, (
            f"Stale catalog count '{match.group(0)}' in README.md; "
            f"expected between {expected_floor}+ and {comp_count}."
        )


def test_marketing_docs_catalog_counts_not_stale() -> None:
    """Key guides and marketing docs must not advertise stale catalog counts."""
    components, _ = _load_sst_counts()
    comp_count = len(components)
    expected_floor = (comp_count // 10) * 10

    docs_to_check = [
        *TRACKED_GUIDE_DOCS,
        *(p for p in OPTIONAL_LOCAL_DOCS if p.exists()),
    ]

    violations: list[str] = []
    for doc_path in docs_to_check:
        text = doc_path.read_text(encoding="utf-8")
        for match in STALE_PLUS_COUNT_PATTERN.finditer(text):
            claimed = int(match.group(1))
            if claimed < expected_floor or claimed > comp_count:
                rel = doc_path.relative_to(PROJECT_ROOT)
                violations.append(
                    f"{rel}: '{match.group(0)}' (expected {expected_floor}+)"
                )

    assert not violations, "Stale catalog counts found:\n" + "\n".join(violations)


def test_latest_run_report_matches_sst() -> None:
    """docs/test-reports/LATEST_RUN.md and stack reports must match SST."""
    components, packages = _load_sst_counts()
    content = LATEST_RUN_PATH.read_text(encoding="utf-8")

    expected_fragment = (
        f"**Stacks:** {len(packages)}/{len(packages)} Verified | "
        f"**Components:** {len(components)} Total"
    )
    assert expected_fragment in content, (
        f"docs/test-reports/LATEST_RUN.md header is out of sync "
        f"(expected '{expected_fragment}'). "
        "Run: python scripts/generate_test_reports_hub.py"
    )

    stacks_dir = PROJECT_ROOT / "docs" / "test-reports" / "stacks"
    missing_reports = [
        pkg_id
        for pkg_id in sorted(packages.keys())
        if not (stacks_dir / f"{pkg_id}.md").exists()
    ]
    assert not missing_reports, (
        f"Missing stack test reports in docs/test-reports/stacks/: {missing_reports}. "
        "Run: python scripts/generate_test_reports_hub.py"
    )


def test_internal_markdown_links_resolve() -> None:
    """All internal file and image links in core Markdown docs must exist."""
    broken: list[str] = []

    docs_to_check = [
        *LINK_CHECK_DOCS,
        *(p for p in OPTIONAL_LOCAL_DOCS if p.exists()),
    ]

    for doc_path in docs_to_check:
        text = doc_path.read_text(encoding="utf-8")
        for match in MD_LINK_PATTERN.finditer(text):
            raw_url = (match.group(1) or match.group(2) or "").strip()
            if not raw_url or raw_url.startswith(
                ("http://", "https://", "mailto:", "#", "?doc=")
            ):
                continue
            target_part, *_ = raw_url.split("#", 1)
            clean_path, *_ = target_part.split("?", 1)
            if not clean_path:
                continue
            if clean_path.startswith("/"):
                resolved = PROJECT_ROOT / clean_path.lstrip("/")
            else:
                resolved = (doc_path.parent / clean_path).resolve()
            if not resolved.exists():
                rel = doc_path.relative_to(PROJECT_ROOT)
                broken.append(f"{rel} -> {raw_url}")

    assert not broken, "Broken internal Markdown links detected:\n" + "\n".join(broken)
