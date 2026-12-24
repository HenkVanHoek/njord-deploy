#!/usr/bin/env python3
"""
scripts/sync_components_repo.py

Synchronizes verified component definitions, templates, and metadata
from the njord-deploy source repository to the separate
njord-deploy-components repository (and optionally njord-deploy-site).
"""

import argparse
import json
import logging
import os
import shutil
import subprocess  # nosec B404
import sys
from pathlib import Path
from typing import Optional

_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from scripts._sync_repo_helpers import (  # noqa: E402
    regenerate_component_docs,
    sync_site_repo_helper,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("sync_components_repo")


def parse_args() -> argparse.Namespace:
    """Parses command line arguments."""
    parser = argparse.ArgumentParser(
        description="Sync components metadata and templates to njord-deploy-components."
    )
    parser.add_argument("--source", type=Path, default=None)
    parser.add_argument("--target", type=Path, default=None)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--commit", action="store_true")
    parser.add_argument("--push", action="store_true")
    parser.add_argument("--message", type=str, default=None)
    parser.add_argument("--sync-site", action="store_true")
    parser.add_argument("--site-dir", type=Path, default=None)
    parser.add_argument("--skip-readmes", action="store_true")
    return parser.parse_args()


def get_default_target_dir(source_root: Path) -> Path:
    """Resolves the default target directory for njord-deploy-components."""
    env_path = os.environ.get("COMPONENTS_REPO_PATH")
    if env_path:
        return Path(env_path).resolve()
    return (source_root.parent / "njord-deploy-components").resolve()


def get_default_site_dir(source_root: Path) -> Path:
    """Resolves the default directory for njord-deploy-site."""
    env_path = os.environ.get("SITE_REPO_PATH")
    if env_path:
        return Path(env_path).resolve()
    return (source_root.parent / "njord-deploy-site").resolve()


def validate_metadata_file(metadata_path: Path) -> dict:
    """Validates that the metadata file exists and contains valid JSON."""
    if not metadata_path.exists():
        raise FileNotFoundError(f"Metadata file not found: {metadata_path}")

    with open(metadata_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    if not isinstance(data, dict):
        raise ValueError(
            f"Invalid metadata structure in {metadata_path}, expected a JSON object."
        )
    return data


def _files_differ(file_a: Path, file_b: Path) -> bool:
    """Checks if two files differ in content, avoiding mtime cache artifacts."""
    if file_a.stat().st_size != file_b.stat().st_size:
        return True
    return file_a.read_bytes() != file_b.read_bytes()


def sync_templates(
    src_dir: Path, dst_dir: Path, check_only: bool = False
) -> tuple[int, int, int]:
    """Synchronizes files from src_dir to dst_dir, pruning obsolete targets."""
    updated_count = 0
    deleted_count = 0
    unchanged_count = 0

    if not src_dir.exists():
        raise FileNotFoundError(f"Source templates directory not found: {src_dir}")

    for root, _, files in os.walk(src_dir):
        rel_root = Path(root).relative_to(src_dir)
        target_root = dst_dir / rel_root
        for filename in files:
            src_file = Path(root) / filename
            dst_file = target_root / filename
            if not dst_file.exists() or _files_differ(src_file, dst_file):
                updated_count += 1
                if not check_only:
                    target_root.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_file, dst_file)
            else:
                unchanged_count += 1

    if dst_dir.exists():
        for root, _, files in os.walk(dst_dir):
            rel_root = Path(root).relative_to(dst_dir)
            source_root_check = src_dir / rel_root
            for filename in files:
                dst_file = Path(root) / filename
                if not (source_root_check / filename).exists():
                    deleted_count += 1
                    if not check_only:
                        dst_file.unlink()

        if not check_only:
            for root, dirs, _ in os.walk(dst_dir, topdown=False):
                for dir_name in dirs:
                    dir_path = Path(root) / dir_name
                    if next(iter(dir_path.iterdir()), None) is None:
                        dir_path.rmdir()

    return updated_count, deleted_count, unchanged_count


def sync_metadata(src_file: Path, dst_file: Path, check_only: bool = False) -> bool:
    """Synchronizes a single file if different. Returns True if updated."""
    needs_copy = not dst_file.exists() or _files_differ(src_file, dst_file)
    if needs_copy and not check_only:
        dst_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_file, dst_file)
    return needs_copy


def run_git_command(
    args: list[str], cwd: Path, check: bool = True
) -> subprocess.CompletedProcess:
    """Executes a git command in the target directory."""
    logger.info("Running git in %s: %s", cwd, " ".join(args))
    try:
        return subprocess.run(  # nosec B603
            ["git"] + args,
            cwd=cwd,
            capture_output=True,
            text=True,
            check=check,
        )
    except subprocess.CalledProcessError as err:
        if err.stdout:
            logger.error("git stdout:\n%s", err.stdout.strip())
        if err.stderr:
            logger.error("git stderr:\n%s", err.stderr.strip())
        raise


def commit_and_push(
    target_repo: Path, commit_msg: Optional[str], push: bool = False
) -> None:
    """Stages, commits, and optionally pushes changes in the target repository."""
    stage_items = ["components_metadata.json", "component_templates"]
    for extra in ("stacks", "CATALOG.md", "docs/test-reports"):
        if (target_repo / extra).exists():
            stage_items.append(extra)

    run_git_command(["add"] + stage_items, cwd=target_repo)
    diff_res = run_git_command(
        ["diff", "--cached", "--quiet"], cwd=target_repo, check=False
    )
    if diff_res.returncode != 0:
        msg = (
            commit_msg
            or "chore(components): sync verified templates and metadata "
            "from njord-deploy"
        )
        run_git_command(["commit", "-m", msg], cwd=target_repo)
        logger.info("Committed changes with message: %s", msg)
    else:
        logger.info("No changes to commit in target repository.")

    if not push:
        return

    branch_res = run_git_command(["rev-parse", "--abbrev-ref", "HEAD"], cwd=target_repo)
    active_branch = branch_res.stdout.strip() or "main"
    ahead_res = run_git_command(
        ["rev-list", "--count", f"origin/{active_branch}..HEAD"],
        cwd=target_repo,
        check=False,
    )
    if ahead_res.returncode == 0 and ahead_res.stdout.strip() == "0":
        logger.info("Target repository is already up-to-date with origin.")
        return
    logger.info("Pushing to origin/%s...", active_branch)
    run_git_command(["push", "origin", active_branch], cwd=target_repo)
    logger.info("Successfully pushed to origin/%s.", active_branch)


def sync_site_repo(
    source_root: Path,
    site_repo: Path,
    check_only: bool = False,
    commit: bool = False,
    push: bool = False,
    custom_msg: Optional[str] = None,
) -> None:
    """Synchronizes metadata and documentation to the njord-deploy-site repository."""
    sync_site_repo_helper(
        source_root=source_root,
        site_repo=site_repo,
        sync_metadata_fn=sync_metadata,
        sync_templates_fn=sync_templates,
        run_git_fn=run_git_command,
        check_only=check_only,
        commit=commit,
        push=push,
        custom_msg=custom_msg,
    )


def _sync_components_artifacts(
    source_root: Path, target_repo: Path, check_only: bool
) -> None:
    """Mirrors metadata, templates, stacks, CATALOG.md, and test-reports."""
    action = "Would update" if check_only else "Updated"
    if sync_metadata(
        source_root / "config" / "components_metadata.json",
        target_repo / "components_metadata.json",
        check_only=check_only,
    ):
        logger.info("%s components_metadata.json.", action)
    else:
        logger.info("components_metadata.json is already up-to-date.")

    up, deleted, unch = sync_templates(
        source_root / "component_templates",
        target_repo / "component_templates",
        check_only=check_only,
    )
    logger.info(
        "Templates summary: %d updated/added, %d deleted, %d unchanged.",
        up,
        deleted,
        unch,
    )

    for rel_dir, label in (("stacks", "Stacks"), ("docs/test-reports", "Test reports")):
        src_sub = source_root / rel_dir
        if src_sub.exists():
            s_up, s_del, s_unch = sync_templates(
                src_sub, target_repo / rel_dir, check_only=check_only
            )
            logger.info(
                "%s summary: %d updated/added, %d deleted, %d unchanged.",
                label,
                s_up,
                s_del,
                s_unch,
            )

    source_cat = source_root / "docs" / "CATALOG.md"
    if source_cat.exists() and sync_metadata(
        source_cat, target_repo / "CATALOG.md", check_only=check_only
    ):
        logger.info("%s CATALOG.md in components repository.", action)


def main() -> int:
    """Main execution entry point."""
    args = parse_args()
    source_root = (args.source or Path(__file__).resolve().parent.parent).resolve()
    source_metadata = source_root / "config" / "components_metadata.json"
    target_repo = args.target or get_default_target_dir(source_root)

    logger.info("Source repository: %s", source_root)
    logger.info("Target repository: %s", target_repo)

    if not target_repo.exists() or not (target_repo / ".git").exists():
        logger.error("Target repository is not a valid git repo: %s", target_repo)
        return 1

    metadata_data = validate_metadata_file(source_metadata)
    logger.info(
        "Source metadata is valid JSON with %d components and %d packages.",
        len(metadata_data.get("components", {})),
        len(metadata_data.get("packages", {})),
    )

    if not args.skip_readmes:
        regenerate_component_docs(source_root, metadata_data, args.check)

    _sync_components_artifacts(source_root, target_repo, args.check)

    if not args.check and (args.commit or args.push):
        commit_and_push(target_repo, args.message, push=args.push)

    if args.sync_site:
        site_repo = args.site_dir or get_default_site_dir(source_root)
        sync_site_repo(
            source_root=source_root,
            site_repo=site_repo,
            check_only=args.check,
            commit=args.commit,
            push=args.push,
            custom_msg=args.message,
        )

    if args.check:
        logger.info("Check complete (dry-run mode). No files were modified.")
        return 0

    logger.info("Components synchronization finished successfully.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
