#!/usr/bin/env python3
"""Helper utilities for scripts/sync_components_repo.py.

Separates README generation, website repository syncing, SEO page generation,
and site git commit/push logic so sync_components_repo.py stays below 500 lines.
"""

from __future__ import annotations

import logging
import os
import subprocess  # nosec B404
import sys
from pathlib import Path
from typing import Any, Callable, Optional

logger = logging.getLogger("sync_components_repo")

SyncMetadataFn = Callable[[Path, Path, bool], bool]
SyncTemplatesFn = Callable[[Path, Path, bool], tuple[int, int, int]]
RunGitFn = Callable[[list[str], Path, bool], subprocess.CompletedProcess[str]]


def regenerate_component_docs(
    source_root: Path,
    metadata_data: dict[str, Any],
    check_only: bool,
) -> None:
    """Auto-generates component/stack READMEs and master CATALOG.md."""
    logger.info("Verifying component and stack README documentation...")
    if str(source_root) not in sys.path:
        sys.path.insert(0, str(source_root))

    # noinspection PyBroadException
    try:
        from scripts.generate_component_readmes import (
            generate_catalog_doc,
            generate_component_readme,
            generate_stack_readme,
            write_file_if_changed,
        )

        group_rules = metadata_data.get("_njorddeploy", {}).get("group_rules", {})
        group_order = metadata_data.get("_njorddeploy", {}).get("group_order", [])
        components = metadata_data.get("components", {})
        packages = metadata_data.get("packages", {})
        source_templates = source_root / "component_templates"

        for comp_id, comp_meta in sorted(components.items()):
            comp_dir = source_templates / comp_id
            if comp_dir.exists():
                rm_text = generate_component_readme(comp_id, comp_dir, comp_meta)
                write_file_if_changed(comp_dir / "README.md", rm_text, check_only)

        source_stacks = source_root / "stacks"
        for pkg_id, pkg_meta in sorted(packages.items()):
            st_text = generate_stack_readme(
                pkg_id, pkg_meta, components, source_templates
            )
            write_file_if_changed(
                source_stacks / pkg_id / "README.md", st_text, check_only
            )

        cat_text = generate_catalog_doc(components, packages, group_rules, group_order)
        write_file_if_changed(source_root / "docs" / "CATALOG.md", cat_text, check_only)
    except Exception as err:
        logger.warning("Could not auto-generate READMEs: %s", err)


def _sync_site_artifacts(
    source_root: Path,
    site_repo: Path,
    sync_metadata_fn: SyncMetadataFn,
    sync_templates_fn: SyncTemplatesFn,
    check_only: bool,
) -> tuple[Path, Path]:
    """Copies metadata, SUPPORTED_SERVICES.md, and docs/test-reports to site repo."""
    source_metadata = source_root / "config" / "components_metadata.json"
    target_metadata = (
        site_repo / "src" / "site_app" / "static" / "components_metadata.json"
    )
    if sync_metadata_fn(source_metadata, target_metadata, check_only):
        action = "Would update" if check_only else "Updated"
        logger.info("%s site components_metadata.json", action)

    source_supported = source_root / "docs" / "SUPPORTED_SERVICES.md"
    target_supported = (
        site_repo / "src" / "site_app" / "static" / "docs" / "SUPPORTED_SERVICES.md"
    )
    if source_supported.exists() and sync_metadata_fn(
        source_supported, target_supported, check_only
    ):
        action = "Would update" if check_only else "Updated"
        logger.info("%s site SUPPORTED_SERVICES.md", action)

    source_reports = source_root / "docs" / "test-reports"
    target_reports = site_repo / "src" / "site_app" / "static" / "docs" / "test-reports"
    if source_reports.exists():
        r_up, r_del, r_unch = sync_templates_fn(
            source_reports, target_reports, check_only
        )
        if r_up or r_del:
            action = "Would sync" if check_only else "Synced"
            logger.info(
                "%s site docs/test-reports (%d updated, %d deleted, %d unchanged).",
                action,
                r_up,
                r_del,
                r_unch,
            )

    return target_metadata, target_supported


def _regenerate_site_seo_pages(site_repo: Path) -> None:
    """Regenerates static EN/NL component & stack pages and sitemap.xml."""
    os.environ.pop("PYTHONPATH", None)
    logger.info("Regenerating site SEO component pages, stack pages and sitemaps...")
    for script_name in ("generate_component_pages.py", "generate_stack_pages.py"):
        gen_script = site_repo / "scripts" / script_name
        if gen_script.exists():
            subprocess.run(  # nosec B603
                ["/usr/bin/python3", str(gen_script)],
                cwd=site_repo,
                check=False,
                timeout=120,
            )


def _commit_and_push_site(
    site_repo: Path,
    target_metadata: Path,
    target_supported: Path,
    run_git_fn: RunGitFn,
    push: bool,
    custom_msg: Optional[str],
) -> None:
    """Stages generated static site assets, commits, and optionally pushes."""
    static_root = site_repo / "src" / "site_app" / "static"
    rel_files = [str(target_metadata.relative_to(site_repo))]
    optional_paths = [
        target_supported,
        static_root / "docs" / "test-reports",
        static_root / "components",
        static_root / "nl" / "components",
        static_root / "stacks",
        static_root / "nl" / "stacks",
        static_root / "sitemap.xml",
    ]
    for path in optional_paths:
        if path.exists():
            rel_files.append(str(path.relative_to(site_repo)))

    run_git_fn(["add"] + rel_files, site_repo, True)
    diff_res = run_git_fn(["diff", "--cached", "--quiet"], site_repo, False)
    if diff_res.returncode != 0:
        msg = (
            custom_msg
            or "chore(site): sync verified metadata and docs from njord-deploy"
        )
        run_git_fn(["commit", "-m", msg], site_repo, True)
        logger.info("Committed changes in site repository: %s", msg)
    else:
        logger.info("No changes to commit in site repository.")

    if not push:
        return

    branch_res = run_git_fn(["rev-parse", "--abbrev-ref", "HEAD"], site_repo, True)
    branch = branch_res.stdout.strip() or "master"
    ahead_res = run_git_fn(
        ["rev-list", "--count", f"origin/{branch}..HEAD"], site_repo, False
    )
    if ahead_res.returncode == 0 and ahead_res.stdout.strip() == "0":
        logger.info("Site repository is already up-to-date with origin.")
        return
    logger.info("Pushing to site remote origin/%s...", branch)
    run_git_fn(["push", "origin", branch], site_repo, True)
    logger.info("Successfully pushed site repository.")


def sync_site_repo_helper(
    source_root: Path,
    site_repo: Path,
    sync_metadata_fn: SyncMetadataFn,
    sync_templates_fn: SyncTemplatesFn,
    run_git_fn: RunGitFn,
    check_only: bool = False,
    commit: bool = False,
    push: bool = False,
    custom_msg: Optional[str] = None,
) -> None:
    """Orchestrates metadata sync, SEO page regeneration, and git push for site."""
    if not site_repo.exists() or not (site_repo / ".git").exists():
        logger.warning(
            "Site repository does not exist or is not a git repo: %s", site_repo
        )
        return

    logger.info("Synchronizing with site repository: %s", site_repo)
    target_metadata, target_supported = _sync_site_artifacts(
        source_root, site_repo, sync_metadata_fn, sync_templates_fn, check_only
    )
    if check_only:
        return

    _regenerate_site_seo_pages(site_repo)
    if commit or push:
        _commit_and_push_site(
            site_repo, target_metadata, target_supported, run_git_fn, push, custom_msg
        )
