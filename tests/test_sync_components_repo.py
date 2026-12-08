"""
tests/test_sync_components_repo.py

Unit tests for scripts/sync_components_repo.py.
"""

import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from scripts.sync_components_repo import (
    commit_and_push,
    get_default_target_dir,
    main,
    run_git_command,
    sync_metadata,
    sync_templates,
    validate_metadata_file,
)


def test_get_default_target_dir() -> None:
    source_root = Path("/fake/path/njord-deploy")
    with patch.dict("os.environ", {}, clear=True):
        target = get_default_target_dir(source_root)
        assert target == (source_root.parent / "njord-deploy-components").resolve()

    with patch.dict("os.environ", {"COMPONENTS_REPO_PATH": "/custom/path"}):
        target = get_default_target_dir(source_root)
        assert target == Path("/custom/path").resolve()


def test_validate_metadata_file(tmp_path: Path) -> None:
    meta_file = tmp_path / "components_metadata.json"
    data: dict[str, Any] = {"components": {"caddy": {}}, "packages": {}}
    meta_file.write_text(json.dumps(data), encoding="utf-8")

    result = validate_metadata_file(meta_file)
    assert result == data

    # Missing file
    non_existent = tmp_path / "missing.json"
    with pytest.raises(FileNotFoundError):
        validate_metadata_file(non_existent)

    # Invalid JSON structure (not a dict)
    invalid_file = tmp_path / "invalid.json"
    invalid_file.write_text("['not', 'a', 'dict']", encoding="utf-8")
    with pytest.raises(ValueError):
        validate_metadata_file(invalid_file)


def test_sync_metadata(tmp_path: Path) -> None:
    src_file = tmp_path / "src" / "metadata.json"
    dst_file = tmp_path / "dst" / "metadata.json"
    src_file.parent.mkdir(parents=True)

    src_file.write_text('{"version": 1}', encoding="utf-8")

    # 1. Target doesn't exist -> copies
    updated = sync_metadata(src_file, dst_file, check_only=False)
    assert updated is True
    assert dst_file.exists()
    assert dst_file.read_text(encoding="utf-8") == '{"version": 1}'

    # 2. Both identical -> skips
    updated = sync_metadata(src_file, dst_file, check_only=False)
    assert updated is False

    # 3. Source changed, check_only=True -> reports True but does not overwrite
    src_file.write_text('{"version": 2}', encoding="utf-8")
    updated = sync_metadata(src_file, dst_file, check_only=True)
    assert updated is True
    assert dst_file.read_text(encoding="utf-8") == '{"version": 1}'

    # 4. Actual update
    updated = sync_metadata(src_file, dst_file, check_only=False)
    assert updated is True
    assert dst_file.read_text(encoding="utf-8") == '{"version": 2}'


def test_sync_templates(tmp_path: Path) -> None:
    src_dir = tmp_path / "src_templates"
    dst_dir = tmp_path / "dst_templates"

    # Setup source templates
    (src_dir / "caddy").mkdir(parents=True)
    (src_dir / "caddy" / "docker-compose.template.yml").write_text("caddy_v1")
    (src_dir / "vaultwarden").mkdir(parents=True)
    (src_dir / "vaultwarden" / "docker-compose.template.yml").write_text("vw_v1")

    # Setup obsolete file in dst
    (dst_dir / "obsolete").mkdir(parents=True)
    (dst_dir / "obsolete" / "docker-compose.template.yml").write_text("old")

    # Run check_only
    updated, deleted, unchanged = sync_templates(src_dir, dst_dir, check_only=True)
    assert updated == 2
    assert deleted == 1
    assert unchanged == 0
    assert not (dst_dir / "caddy").exists()

    # Run actual sync
    updated, deleted, unchanged = sync_templates(src_dir, dst_dir, check_only=False)
    assert updated == 2
    assert deleted == 1
    assert unchanged == 0

    assert (dst_dir / "caddy" / "docker-compose.template.yml").read_text() == "caddy_v1"
    assert (
        dst_dir / "vaultwarden" / "docker-compose.template.yml"
    ).read_text() == "vw_v1"
    assert not (dst_dir / "obsolete").exists()

    # Run again without changes
    updated, deleted, unchanged = sync_templates(src_dir, dst_dir, check_only=False)
    assert updated == 0
    assert deleted == 0
    assert unchanged == 2


def test_run_git_command(tmp_path: Path) -> None:
    import subprocess

    with patch("subprocess.run") as mock_run:
        mock_res = MagicMock()
        mock_run.return_value = mock_res
        res = run_git_command(["status"], cwd=tmp_path)
        assert res == mock_res
        mock_run.assert_called_once_with(
            ["git", "status"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=True,
        )

    with patch("subprocess.run") as mock_run:
        mock_run.side_effect = subprocess.CalledProcessError(
            1, ["git", "push"], output="out", stderr="pre-push failed"
        )
        with pytest.raises(subprocess.CalledProcessError):
            run_git_command(["push"], cwd=tmp_path)


def test_commit_and_push(tmp_path: Path) -> None:
    with patch("scripts.sync_components_repo.run_git_command") as mock_git:
        # 1. No staged changes detected and already up-to-date with origin
        diff_clean = MagicMock()
        diff_clean.returncode = 0
        branch_res_1 = MagicMock()
        branch_res_1.stdout = "main\n"
        ahead_zero = MagicMock()
        ahead_zero.returncode = 0
        ahead_zero.stdout = "0\n"
        mock_git.side_effect = [
            MagicMock(),
            diff_clean,
            branch_res_1,
            ahead_zero,
        ]

        commit_and_push(tmp_path, commit_msg=None, push=True)
        assert mock_git.call_count == 4

        mock_git.reset_mock()

        # 2. Staged changes detected, push=True
        diff_dirty = MagicMock()
        diff_dirty.returncode = 1
        branch_res = MagicMock()
        branch_res.stdout = "main\n"
        ahead_one = MagicMock()
        ahead_one.returncode = 0
        ahead_one.stdout = "1\n"

        # Side effects for add, diff --cached --quiet, commit, rev-parse, rev-list, push
        mock_git.side_effect = [
            MagicMock(),
            diff_dirty,
            MagicMock(),
            branch_res,
            ahead_one,
            MagicMock(),
        ]

        commit_and_push(tmp_path, commit_msg="chore(test): update", push=True)
        assert mock_git.call_count == 6


def test_main_cli_dry_run(tmp_path: Path) -> None:
    source_dir = tmp_path / "njord-deploy"
    target_dir = tmp_path / "njord-deploy-components"
    (source_dir / "config").mkdir(parents=True)
    (source_dir / "component_templates").mkdir(parents=True)
    (target_dir / ".git").mkdir(parents=True)
    (target_dir / "component_templates").mkdir(parents=True)

    meta_file = source_dir / "config" / "components_metadata.json"
    meta_file.write_text(json.dumps({"components": {}}), encoding="utf-8")

    test_args = [
        "sync_components_repo.py",
        "--source",
        str(source_dir),
        "--target",
        str(target_dir),
        "--check",
    ]
    with patch("sys.argv", test_args):
        code = main()
        assert code == 0
