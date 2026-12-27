# src/mcp_server/deploy_tools.py
"""Target inspection, dry-run planning, and gated deployment execution MCP tools."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from mcp_server.policy import (
    E_CREDENTIAL_IN_INPUT,
    E_DEPLOY_FAILED,
    E_INVALID_INPUT,
    E_MATRIX_UNSUPPORTED,
    E_NOT_FOUND,
    E_SSH_CONNECT,
    E_VALIDATION_FAILED,
    E_WRITE_DISABLED,
    McpSecurityPolicy,
    PlanStore,
    error_response,
    load_local_env_file,
    ok_response,
)
from utils.component_validator import (
    VALID_ENGINES,
    VALID_TARGET_MODES,
    render_and_validate_engines,
)


def extract_host_port(port_spec: str) -> Optional[str]:
    """Extract host port token from a Docker Compose port mapping string."""
    clean = str(port_spec).strip().split("/")[0]
    if ":" not in clean:
        return None
    parts = clean.split(":")
    host_part = parts[-2].strip()
    return host_part if host_part.isdigit() else None


def collect_password_var_ids(components: List[Dict[str, Any]]) -> Set[str]:
    """Return variable IDs typed as 'password' across selected components."""
    pw_ids: Set[str] = set()
    for comp in components:
        for var in comp.get("required_variables", []):
            if var.get("type") == "password":
                var_id = var.get("id") or var.get("name")
                if isinstance(var_id, str):
                    pw_ids.add(var_id)
    return pw_ids


def check_plan_conflicts_and_matrix(
    selected_components: List[Dict[str, Any]],
    engine: str,
    target_mode: str,
) -> Tuple[List[str], List[str]]:
    """Verify matrix compatibility and mutual conflicts among selected items."""
    matrix_errors: List[str] = []
    conflict_errors: List[str] = []
    selected_ids = {str(c.get("id")) for c in selected_components}

    for comp in selected_components:
        cid = str(comp.get("id"))
        matrix = comp.get("supported_matrix")
        if isinstance(matrix, dict):
            allowed_engines = matrix.get("engines", list(VALID_ENGINES))
            allowed_modes = matrix.get("modes", list(VALID_TARGET_MODES))
            if engine not in allowed_engines:
                matrix_errors.append(
                    f"Component '{cid}' does not support engine '{engine}' "
                    f"(supported: {allowed_engines})."
                )
            if target_mode not in allowed_modes:
                matrix_errors.append(
                    f"Component '{cid}' does not support target_mode "
                    f"'{target_mode}' (supported: {allowed_modes})."
                )
        for conflict_id in comp.get("conflicts_with", []):
            if conflict_id in selected_ids:
                conflict_errors.append(
                    f"Component '{cid}' conflicts with '{conflict_id}'."
                )
    return matrix_errors, conflict_errors


def handle_inspect_target(
    args: Dict[str, Any],
    *,
    policy: McpSecurityPolicy,
    ssh_factory: Callable[..., Any],
    backup_factory: Callable[..., Any],
) -> Dict[str, Any]:
    """Tool 3: Read-only SSH inspection of a target node's managed stack."""
    secret_err = policy.check_no_plaintext_secrets(args)
    if secret_err:
        return error_response(E_CREDENTIAL_IN_INPUT, secret_err)

    target_host = str(args.get("target_host", "")).strip()
    if not target_host:
        return error_response(E_INVALID_INPUT, "'target_host' is required.")

    ssh_user = str(args.get("ssh_user", "root")).strip() or "root"
    ssh_port = int(args.get("ssh_port", 22))
    stack_dir = str(args.get("stack_dir", "/opt/njorddeploy")).strip()

    ssh = ssh_factory(
        hostname=target_host,
        username=ssh_user,
        password="",  # nosec B106
        port=ssh_port,
        allow_auto_add=True,
        load_system_keys=True,
    )
    connected, msg = ssh.connect()
    if not connected:
        return error_response(E_SSH_CONNECT, f"SSH connection failed: {msg}")

    backup_mgr = backup_factory(project_config_dir=stack_dir)
    inspection = backup_mgr.inspect_target(ssh, project_config_dir=stack_dir)
    return ok_response(
        {
            "target_host": target_host,
            "ssh_user": ssh_user,
            "stack_dir": stack_dir,
            "inspection": inspection,
        }
    )


def _resolve_plan_selection(
    args: Dict[str, Any], component_mgr: Any, policy: McpSecurityPolicy
) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Validate plan arguments, component existence, secrets, matrix, and conflicts."""
    raw_components = args.get("components")
    target_host = str(args.get("target_host", "")).strip()
    if not isinstance(raw_components, list) or not raw_components:
        return None, error_response(
            E_INVALID_INPUT, "'components' must be a non-empty list of IDs."
        )
    if not target_host:
        return None, error_response(E_INVALID_INPUT, "'target_host' is required.")

    engine = str(args.get("engine", "docker")).lower()
    target_mode = str(args.get("target_mode", "vm")).lower()
    if engine not in VALID_ENGINES:
        return None, error_response(
            E_INVALID_INPUT, f"Invalid engine '{engine}': use 'docker' or 'podman'."
        )
    if target_mode not in VALID_TARGET_MODES:
        return None, error_response(
            E_INVALID_INPUT,
            f"Invalid target_mode '{target_mode}': use 'lxc' or 'vm'.",
        )

    all_comps = component_mgr.get_all_components(include_variables=True)
    comp_map = {str(c.get("id")): c for c in all_comps if c.get("id")}
    missing_ids = [cid for cid in raw_components if cid not in comp_map]
    if missing_ids:
        return None, error_response(
            E_NOT_FOUND, f"Unknown component ID(s): {', '.join(missing_ids)}."
        )

    selected_components = [comp_map[cid] for cid in raw_components]
    secret_err = policy.check_no_plaintext_secrets(
        args, password_var_ids=collect_password_var_ids(selected_components)
    )
    if secret_err:
        return None, error_response(E_CREDENTIAL_IN_INPUT, secret_err)

    matrix_errors, conflict_errors = check_plan_conflicts_and_matrix(
        selected_components, engine, target_mode
    )
    if matrix_errors:
        return None, error_response(
            E_MATRIX_UNSUPPORTED,
            "One or more components are incompatible with the target matrix.",
            details={"matrix_errors": matrix_errors},
        )
    if conflict_errors:
        return None, error_response(
            E_VALIDATION_FAILED,
            "Selected components contain mutual conflicts.",
            details={"conflicts": conflict_errors},
        )

    return {
        "raw_components": list(raw_components),
        "selected_components": selected_components,
        "target_host": target_host,
        "engine": engine,
        "target_mode": target_mode,
    }, None


def _render_plan_components(
    component_mgr: Any,
    selected_components: List[Dict[str, Any]],
    engine: str,
    target_mode: str,
    provided_keys: Set[str],
) -> Tuple[Optional[Dict[str, Any]], List[str], Optional[Dict[str, Any]]]:
    """Dry-run render each component and check missing vars and host port clashes."""
    missing_required_vars: List[str] = []
    port_owners: Dict[str, str] = {}
    port_collisions: List[str] = []
    render_summary: Dict[str, Any] = {}

    for comp in selected_components:
        cid = str(comp["id"])
        vars_list = comp.get("required_variables", [])
        for var in vars_list:
            vid = var.get("id") or var.get("name")
            is_req = var.get("required") in ("always", "clean-install")
            has_default = var.get("default") not in (None, "")
            if isinstance(vid, str) and is_req and not has_default:
                if vid not in provided_keys:
                    missing_required_vars.append(f"{cid}:{vid}")

        tpl = component_mgr.get_component_template_content(cid) or ""
        render_map = render_and_validate_engines(
            cid, comp, tpl, vars_list, engines=(engine,), target_mode=target_mode
        )
        eng_res = render_map[engine]
        render_summary[cid] = eng_res
        if not eng_res["ok"]:
            return (
                None,
                missing_required_vars,
                error_response(
                    E_VALIDATION_FAILED,
                    f"Dry-run render failed for '{cid}': {eng_res['error']}",
                    details={"component_id": cid, "render_error": eng_res["error"]},
                ),
            )

        for p_spec in eng_res.get("ports", []):
            host_port = extract_host_port(p_spec)
            if host_port:
                if host_port in port_owners and port_owners[host_port] != cid:
                    port_collisions.append(
                        f"Host port {host_port} collides between "
                        f"'{port_owners[host_port]}' and '{cid}'."
                    )
                else:
                    port_owners[host_port] = cid

    if port_collisions:
        return (
            None,
            missing_required_vars,
            error_response(
                E_VALIDATION_FAILED,
                "Host port collision detected during dry-run planning.",
                details={"port_collisions": port_collisions},
            ),
        )
    return render_summary, missing_required_vars, None


def handle_plan_deployment(
    args: Dict[str, Any],
    *,
    component_mgr: Any,
    policy: McpSecurityPolicy,
    plan_store: PlanStore,
    ssh_factory: Callable[..., Any],
    backup_factory: Callable[..., Any],
) -> Dict[str, Any]:
    """Tool 4: Dry-run deployment planner returning signed plan_id + sha256."""
    resolved, err_resp = _resolve_plan_selection(args, component_mgr, policy)
    if err_resp or resolved is None:
        return err_resp or error_response(E_INVALID_INPUT, "Invalid plan input.")

    non_secret_vars = dict(args.get("non_secret_vars") or {})
    env_file = args.get("env_file")
    env_file_vars: Dict[str, str] = {}
    if env_file:
        env_file_vars, env_err = load_local_env_file(str(env_file))
        if env_err:
            return error_response(E_INVALID_INPUT, env_err)

    provided_keys = set(non_secret_vars.keys()) | set(env_file_vars.keys())
    render_summary, missing_required_vars, render_err = _render_plan_components(
        component_mgr,
        resolved["selected_components"],
        resolved["engine"],
        resolved["target_mode"],
        provided_keys,
    )
    if render_err or render_summary is None:
        return render_err or error_response(E_VALIDATION_FAILED, "Render failed.")

    ssh_user = str(args.get("ssh_user", "root")).strip() or "root"
    ssh_port = int(args.get("ssh_port", 22))
    remote_inspection: Optional[Dict[str, Any]] = None

    if args.get("check_remote"):
        inspect_res = handle_inspect_target(
            {
                "target_host": resolved["target_host"],
                "ssh_user": ssh_user,
                "ssh_port": ssh_port,
            },
            policy=policy,
            ssh_factory=ssh_factory,
            backup_factory=backup_factory,
        )
        if not inspect_res["ok"]:
            return inspect_res
        remote_inspection = inspect_res["data"]

    warnings: List[str] = []
    if missing_required_vars:
        warnings.append(
            "Missing required variable(s) without default: "
            + ", ".join(missing_required_vars)
        )

    plan_payload = {
        "components": resolved["raw_components"],
        "target_host": resolved["target_host"],
        "ssh_user": ssh_user,
        "ssh_port": ssh_port,
        "engine": resolved["engine"],
        "target_mode": resolved["target_mode"],
        "non_secret_vars": non_secret_vars,
        "env_file": str(env_file) if env_file else None,
    }
    plan_token = plan_store.create_plan(plan_payload)

    return ok_response(
        {
            "mode": "dry_run",
            "ready_to_deploy": len(missing_required_vars) == 0,
            "plan_id": plan_token["plan_id"],
            "plan_sha256": plan_token["plan_sha256"],
            "expires_in_seconds": plan_token["expires_in_seconds"],
            "target": {
                "host": resolved["target_host"],
                "ssh_user": ssh_user,
                "ssh_port": ssh_port,
                "engine": resolved["engine"],
                "target_mode": resolved["target_mode"],
            },
            "components": resolved["raw_components"],
            "missing_required_vars": missing_required_vars,
            "render_summary": render_summary,
            "remote_inspection": remote_inspection,
            "write_enabled": policy.allow_deploy,
        },
        warnings=warnings,
    )


def _execute_planned_task(
    component_mgr: Any,
    setup_mgr: Any,
    deployment_mgr: Any,
    plan: Dict[str, Any],
    global_vars: Dict[str, str],
    extra_secrets: List[str],
    policy: McpSecurityPolicy,
) -> Dict[str, Any]:
    """Prepare artifacts, run DeploymentManager synchronously, and redact output."""
    selected_ids: List[str] = list(plan["components"])
    all_comps = component_mgr.get_all_components(include_variables=True)
    selected_data = [c for c in all_comps if c.get("id") in selected_ids]

    devices = [
        {
            "ip": plan["target_host"],
            "username": plan["ssh_user"],
            "password": "",  # nosec B105
            "port": plan["ssh_port"],
        }
    ]
    prep_ok, prep_errors = setup_mgr.prepare_deployment_package(
        selected_ids, global_vars, devices
    )
    if not prep_ok:
        return policy.sanitize_output(
            error_response(
                E_DEPLOY_FAILED,
                "Deployment package preparation failed.",
                details={"errors": prep_errors},
            ),
            extra_secrets=extra_secrets,
        )

    output_path = Path(setup_mgr.output_dir)
    component_mgr.generate_deployment_artifacts(
        selected_components_data=selected_data,
        global_vars=global_vars,
        output_path=output_path,
    )

    task_id = uuid.uuid4().hex
    tasks: Dict[str, Any] = {
        task_id: {
            "status": "running",
            "logs": [f"Initializing MCP deployment ({task_id})..."],
            "errors": [],
        }
    }
    deployment_mgr.start_deployment(
        task_id=task_id,
        tasks=tasks,
        output_path=str(output_path),
        devices=devices,
        components_to_clean=[],
        components_to_restart=[],
        selected_components_data=selected_data,
        global_vars=global_vars,
    )

    record = tasks.get(task_id, {})
    status = record.get("status", "failed")
    payload = {
        "task_id": task_id,
        "status": status,
        "target_host": plan["target_host"],
        "components": selected_ids,
        "service_links": record.get("service_links", []),
        "logs": record.get("logs", []),
        "errors": record.get("errors", []),
    }
    if status == "completed":
        return policy.sanitize_output(ok_response(payload), extra_secrets=extra_secrets)
    return policy.sanitize_output(
        error_response(
            E_DEPLOY_FAILED,
            f"Deployment finished with status '{status}'.",
            details=payload,
        ),
        extra_secrets=extra_secrets,
    )


def handle_execute_deployment(
    args: Dict[str, Any],
    *,
    component_mgr: Any,
    setup_mgr: Any,
    deployment_mgr: Any,
    policy: McpSecurityPolicy,
    plan_store: PlanStore,
) -> Dict[str, Any]:
    """Tool 5: Execute a human-confirmed, pre-planned deployment (fail-closed)."""
    secret_err = policy.check_no_plaintext_secrets(args)
    if secret_err:
        return error_response(E_CREDENTIAL_IN_INPUT, secret_err)

    if not policy.allow_deploy:
        return error_response(
            E_WRITE_DISABLED,
            "Deployment execution is disabled by default (fail-closed). "
            "Restart run_mcp.py with --allow-deploy after reviewing the plan.",
        )

    plan_id = str(args.get("plan_id", "")).strip()
    plan_sha256 = str(args.get("plan_sha256", "")).strip()
    confirm_host = str(args.get("confirm_target_host", "")).strip()

    plan, plan_err = plan_store.consume_plan(plan_id, plan_sha256, confirm_host)
    if plan_err or plan is None:
        err_code, err_msg = plan_err or (E_INVALID_INPUT, "Invalid plan.")
        return error_response(err_code, err_msg)

    global_vars: Dict[str, str] = dict(plan.get("non_secret_vars") or {})
    extra_secrets: List[str] = []
    if plan.get("env_file"):
        env_vars, env_err = load_local_env_file(str(plan["env_file"]))
        if env_err:
            return error_response(E_INVALID_INPUT, env_err)
        global_vars.update(env_vars)
        extra_secrets.extend(v for v in env_vars.values() if v)
    global_vars["CONTAINER_ENGINE"] = str(plan["engine"])
    global_vars["TARGET_MODE"] = str(plan["target_mode"])

    return _execute_planned_task(
        component_mgr,
        setup_mgr,
        deployment_mgr,
        plan,
        global_vars,
        extra_secrets,
        policy,
    )
