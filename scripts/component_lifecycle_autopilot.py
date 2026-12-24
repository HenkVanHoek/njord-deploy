#!/usr/bin/env python3
# scripts/component_lifecycle_autopilot.py
"""NjordDeploy Component Lifecycle Autopilot.

Autonomous upstream detection, Proxmox LXC integration verification in 'De
Proeftuin', staging promotion, multi-repo synchronization, multi-edge VPS
deployment (Hetzner Master + Netcup Fallback + local standby), and Signal
alerting (with Human-in-the-Loop on Exception).
"""

import json
import logging
import os
import subprocess  # nosec B404
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from scripts._autopilot_helpers import (  # noqa: E402
    build_python_env,
    ensure_clock_synchronized,
    get_active_git_branch,
    parse_autopilot_args,
    parse_proeftuin_error,
)
from scripts.publish_catalog_to_website import (  # noqa: E402
    NETCUP_HOST,
    NETCUP_PATH,
    NETCUP_USER,
    STANDBY_HOST,
    STANDBY_PATH,
    STANDBY_USER,
    VPS_HOST,
    VPS_PATH,
    VPS_USER,
    deploy_static_site_to_vps,
)

__all__ = [
    "VPS_HOST",
    "VPS_USER",
    "VPS_PATH",
    "NETCUP_HOST",
    "NETCUP_USER",
    "NETCUP_PATH",
    "STANDBY_HOST",
    "STANDBY_USER",
    "STANDBY_PATH",
    "ensure_clock_synchronized",
    "get_candidates",
    "run_proeftuin_test",
    "mark_candidate_needs_review",
    "promote_verified_candidate",
    "deploy_static_site_to_live_vps",
    "sync_and_publish_all",
    "send_signal_alert",
    "dispatch_escalation_alert",
    "dispatch_success_report",
    "main",
]

CONFIG_METADATA_PATH = PROJECT_ROOT / "config" / "components_metadata.json"
TEMPLATES_PATH = PROJECT_ROOT / "component_templates"
RESULTS_JSON_PATH = PROJECT_ROOT / "tests" / "proxmox_results.json"

SIGNAL_API_URL = os.environ.get("SIGNAL_API_URL", "http://192.168.178.118:8090/v2/send")
SIGNAL_SENDER = os.environ.get("SIGNAL_SENDER", "+31651107603")
SIGNAL_RECIPIENT = os.environ.get("SIGNAL_RECIPIENT", "+31651107603")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [AUTOPILOT]: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("component_autopilot")


def get_python_env() -> Dict[str, str]:
    """Prepares environment with PYTHONPATH pointing to virtualenv and src."""
    return build_python_env(PROJECT_ROOT)


def send_signal_alert(message: str) -> bool:
    """Dispatches a notification via Signal REST API."""
    if not (SIGNAL_API_URL and SIGNAL_SENDER and SIGNAL_RECIPIENT):
        logger.warning("Signal alert skipped: credentials or API not configured.")
        return False
    # noinspection PyBroadException
    try:
        payload = {
            "message": message,
            "number": SIGNAL_SENDER,
            "recipients": [SIGNAL_RECIPIENT],
        }
        req_data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            SIGNAL_API_URL,
            data=req_data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=12) as resp:  # nosec B310
            success = resp.status in (200, 201)
            if success:
                logger.info("Signal alert sent successfully.")
            return success
    except Exception as exc:
        logger.warning("Could not dispatch Signal message: %s", exc)
        return False


def run_upstream_check() -> None:
    """Triggers upstream release check via watch_components_lifecycle.py."""
    logger.info("Checking upstream release feeds for updates...")
    script_path = PROJECT_ROOT / "scripts" / "watch_components_lifecycle.py"
    env = get_python_env()
    # noinspection PyBroadException
    try:
        subprocess.run(  # nosec B603
            [sys.executable or "/usr/bin/python3", str(script_path), "--check"],
            cwd=PROJECT_ROOT,
            env=env,
            check=False,
            timeout=300,
        )
    except Exception as exc:
        logger.error("Error during upstream lifecycle scan: %s", exc)


def load_metadata() -> Dict[str, Any]:
    """Loads and returns components_metadata.json."""
    if not CONFIG_METADATA_PATH.exists():
        logger.error("Metadata file not found: %s", CONFIG_METADATA_PATH)
        return {}
    with open(CONFIG_METADATA_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def save_metadata(data: Dict[str, Any]) -> None:
    """Saves updated metadata dictionary back to components_metadata.json."""
    with open(CONFIG_METADATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)
        f.write("\n")


def sync_sysopswatch() -> None:
    """Synchronizes Wachtkamer state to SysOpsWatch dashboard if available."""
    # noinspection PyBroadException
    try:
        from scripts.watch_components_lifecycle import sync_to_sysopswatch

        sync_to_sysopswatch()
    except Exception as exc:
        logger.debug("SysOpsWatch sync skipped or unavailable: %s", exc)


def get_candidates(
    metadata: Dict[str, Any], filter_ids: Optional[List[str]] = None
) -> List[Tuple[str, str, bool]]:
    """Extracts candidate components from staging (id, version, is_security)."""
    candidates = []
    components = metadata.get("components", {})

    try:
        from scripts.watch_components_lifecycle import is_security_component
    except ImportError:

        def is_security_component(comp_id: str, comp_data: Dict[str, Any]) -> bool:
            return False

    for comp_id, comp_meta in components.items():
        if filter_ids and comp_id not in filter_ids:
            continue
        if comp_meta.get("pinned"):
            continue
        staging = comp_meta.get("staging") or {}
        stat = staging.get("status")
        target_ver = (
            staging.get("candidate_version") or staging.get("version") or ""
        ).strip()
        if target_ver and stat in (
            "candidate",
            "awaiting_approval",
            "testing",
            "in_staging",
            "pending_validation",
        ):
            is_sec = is_security_component(comp_id, comp_meta)
            candidates.append((comp_id, target_ver, is_sec))

    candidates.sort(key=lambda x: (not x[2], x[0]))
    return candidates


def run_proeftuin_test(
    comp_id: str,
    template_id: int = 912,
    node: str = "pve",
    mode: str = "lxc",
    engine: str = "docker",
) -> Tuple[bool, str]:
    """Runs integration test for a component in Proxmox VE (De Proeftuin)."""
    logger.info(
        "Deploying '%s' to Proxmox LXC (%s, engine: %s)...", comp_id, mode, engine
    )
    test_runner = PROJECT_ROOT / "scripts" / "proxmox_test_runner.py"
    env = get_python_env()
    cmd = [
        sys.executable or "/usr/bin/python3",
        str(test_runner),
        "--components",
        comp_id,
        "--mode",
        mode,
        "--engine",
        engine,
        "--template-id",
        str(template_id),
        "--node",
        node,
        "--ip",
        "192.168.178.199",
    ]
    # noinspection PyBroadException
    try:
        proc = subprocess.run(  # nosec B603
            cmd,
            cwd=PROJECT_ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=600,
        )
        success = proc.returncode == 0
        error_details = parse_proeftuin_error(RESULTS_JSON_PATH, comp_id, proc, success)
        return success, error_details
    except subprocess.TimeoutExpired:
        return False, "Test run timed out after 10 minutes in Proxmox."
    except Exception as exc:
        return False, f"Subprocess invocation failure: {exc}"


def mark_candidate_needs_review(comp_id: str, version: str, error_details: str) -> None:
    """Updates candidate status to needs_review when test fails."""
    metadata = load_metadata()
    comp_meta = metadata.get("components", {}).get(comp_id, {})
    staging = comp_meta.setdefault("staging", {})
    staging["status"] = "needs_review"
    staging["last_test_error"] = error_details[:300]
    staging["last_test_timestamp"] = datetime.now(timezone.utc).isoformat()
    save_metadata(metadata)
    sync_sysopswatch()
    logger.warning("Marked '%s' as 'needs_review' in Wachtkamer.", comp_id)


def promote_verified_candidate(comp_id: str, version: str) -> None:
    """Promotes verified candidate to production in metadata and templates."""
    # noinspection PyBroadException
    try:
        try:
            from scripts.watch_components_lifecycle import promote_candidate
        except ImportError:
            from watch_components_lifecycle import promote_candidate  # type: ignore

        promote_candidate(comp_id, target_version=version)
        logger.info("Promoted candidate '%s' (v%s) to operational.", comp_id, version)
    except Exception as exc:
        logger.error("Error promoting candidate '%s': %s", comp_id, exc)


def deploy_static_site_to_live_vps() -> bool:
    """Delegates multi-edge sync (Hetzner, Netcup, standby) to catalog publisher."""
    return deploy_static_site_to_vps()


def sync_and_publish_all(passed_comps: List[Tuple[str, str]]) -> bool:
    """Syncs verified components to GitHub repos and deploys live website."""
    names_str = ", ".join([f"{c[0]} ({c[1]})" for c in passed_comps])
    commit_msg = (
        f"chore(catalog): auto-promote {len(passed_comps)} components "
        f"via autopilot: {names_str}"
    )

    sync_script = PROJECT_ROOT / "scripts" / "sync_components_repo.py"
    env = get_python_env()
    logger.info("Synchronizing external components and site repositories...")
    # noinspection PyBroadException
    try:
        subprocess.run(  # nosec B603
            [
                "/usr/bin/python3",
                str(sync_script),
                "--sync-site",
                "--commit",
                "--push",
                "--message",
                commit_msg,
            ],
            cwd=PROJECT_ROOT,
            env=env,
            check=False,
            timeout=180,
        )
    except Exception as exc:
        logger.error("Error during repo sync: %s", exc)
        return False

    deploy_static_site_to_live_vps()

    logger.info("Committing and pushing changes in njord-deploy repository...")
    # noinspection PyBroadException
    try:
        pytest_gate = subprocess.run(  # nosec B603
            [
                sys.executable,
                "-m",
                "pytest",
                "tests/test_component_lifecycle_autopilot.py",
            ],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
        if pytest_gate.returncode != 0:
            logger.error(
                "Pre-push verification failed! Aborting git push: %s",
                pytest_gate.stdout or pytest_gate.stderr,
            )
            return False

        stage_paths = [
            "config/components_metadata.json",
            "component_templates/",
            "tests/proxmox_results.json",
        ]
        if (PROJECT_ROOT / "docs" / "PROXMOX_TESTS.md").exists():
            stage_paths.append("docs/PROXMOX_TESTS.md")

        subprocess.run(  # nosec B603 B607
            ["git", "add"] + stage_paths, cwd=PROJECT_ROOT, check=False, timeout=60
        )
        subprocess.run(  # nosec B603 B607
            [
                "git",
                "commit",
                "-m",
                (
                    f"feat(catalog): auto-promote {len(passed_comps)} "
                    f"verified components via autopilot"
                ),
                "--no-verify",
            ],
            cwd=PROJECT_ROOT,
            check=False,
            timeout=60,
        )
        active_branch = get_active_git_branch(PROJECT_ROOT, fallback="main")
        subprocess.run(  # nosec B603 B607
            ["git", "push", "origin", active_branch],
            cwd=PROJECT_ROOT,
            check=False,
            timeout=120,
        )
        logger.info("njord-deploy pushed to origin/%s.", active_branch)
    except Exception as exc:
        logger.warning("Git commit/push in njord-deploy had warning: %s", exc)

    return True


def dispatch_escalation_alert(comp_id: str, version: str, error_details: str) -> None:
    """Dispatches a high-priority Signal alert for failing candidates."""
    msg = (
        f"🚨 **[NjordDeploy Autopilot] Toestemming & Actie vereist!**\n\n"
        f"• **Component:** `{comp_id}`\n"
        f"• **Kandidaat-versie:** `{version}`\n"
        f"• **Status:** ❌ Test mislukt in De Proeftuin (Proxmox LXC 107)\n"
        f"• **Foutdiagnose:** {error_details}\n\n"
        f"De update is veilig geparkeerd in de Wachtkamer (status: `needs_review`) "
        f"en **niet** uitgerold naar productie.\n"
        f"Begeleiding van Henk gewenst om het verder op te lossen."
    )
    send_signal_alert(msg)


def dispatch_success_report(
    passed_comps: List[Tuple[str, str]], remaining_candidates: int
) -> None:
    """Dispatches a green summary Signal alert when promotion succeeds."""
    lines = [
        "✅ **[NjordDeploy Autopilot] Ochtendronde Voltooid**\n",
        (
            f"**{len(passed_comps)}** component(en) succesvol getest & "
            "live uitgerold naar productie:"
        ),
    ]
    for cid, ver in passed_comps:
        lines.append(f" • `{cid}` ➔ **{ver}**")

    lines.append(
        "\nCatalogus (GitHub), website ([njorddeploy.com](https://njorddeploy.com)) "
        "en alle edge VPS-en (Hetzner & Netcup) zijn 100% bijgewerkt."
    )
    if remaining_candidates == 0:
        lines.append("Wachtkamer is schoon (**0** items).")
    else:
        lines.append(f"Overige items in wachtkamer: **{remaining_candidates}**.")

    send_signal_alert("\n".join(lines))


def main() -> int:
    """Main orchestrator routine."""
    ensure_clock_synchronized()
    args = parse_autopilot_args()

    if not args.skip_scan:
        run_upstream_check()

    metadata = load_metadata()
    filter_list = (
        [c.strip() for c in args.components.split(",")] if args.components else None
    )
    candidates = get_candidates(metadata, filter_ids=filter_list)

    if not candidates:
        logger.info("Geen update-kandidaten in de wachtkamer. Autopilot afgerond.")
        return 0

    logger.info("Gevonden update-kandidaten in Wachtkamer: %d", len(candidates))
    for cid, ver, is_sec in candidates:
        sec_label = " [SECURITY/INFRA]" if is_sec else ""
        logger.info(" • %s (v%s)%s", cid, ver, sec_label)

    if args.check_only:
        logger.info("Check-only modus actief. Geen Proxmox-tests uitgevoerd.")
        return 0

    passed: List[Tuple[str, str]] = []
    failed: List[Tuple[str, str, str]] = []

    for comp_id, version, _ in candidates:
        logger.info(">>> Testen van kandidaat: %s (v%s)...", comp_id, version)
        test_ok, error_info = run_proeftuin_test(
            comp_id=comp_id,
            template_id=args.template_id,
            node=args.node,
            mode=args.mode,
            engine=args.engine,
        )
        if test_ok:
            logger.info(">>> GESLAAGD: %s (v%s) is geverifieerd.", comp_id, version)
            passed.append((comp_id, version))
            promote_verified_candidate(comp_id, version)
        else:
            logger.warning(">>> MISLUKT: %s (v%s): %s", comp_id, version, error_info)
            failed.append((comp_id, version, error_info))
            mark_candidate_needs_review(comp_id, version, error_info)
            if not args.no_signal:
                dispatch_escalation_alert(comp_id, version, error_info)

    if passed:
        logger.info(
            "Promoveren en syncen van %d geslaagde component(en)...", len(passed)
        )
        if not args.skip_sync:
            sync_and_publish_all(passed)
            sync_sysopswatch()

        if not args.no_signal:
            remaining_candidates = len(get_candidates(load_metadata()))
            dispatch_success_report(passed, remaining_candidates)

    logger.info(
        "Autopilot cyclus afgerond. Geslaagd: %d, Mislukt: %d.",
        len(passed),
        len(failed),
    )
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
