# src/mcp_server/policy.py
"""Fail-closed security policy, two-phase plan store, and secret hygiene for MCP."""

from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from utils.security_utils import redact_credentials

# Canonical machine-readable error codes returned by MCP tools
E_INVALID_INPUT = "E_INVALID_INPUT"
E_CREDENTIAL_IN_INPUT = "E_CREDENTIAL_IN_INPUT"
E_NOT_FOUND = "E_NOT_FOUND"
E_ALREADY_EXISTS = "E_ALREADY_EXISTS"
E_VALIDATION_FAILED = "E_VALIDATION_FAILED"
E_SOVEREIGNTY_BLOCKED = "E_SOVEREIGNTY_BLOCKED"
E_MATRIX_UNSUPPORTED = "E_MATRIX_UNSUPPORTED"
E_PLAN_REQUIRED = "E_PLAN_REQUIRED"
E_PLAN_MISMATCH = "E_PLAN_MISMATCH"
E_WRITE_DISABLED = "E_WRITE_DISABLED"
E_SSH_CONNECT = "E_SSH_CONNECT"
E_DEPLOY_FAILED = "E_DEPLOY_FAILED"

FORBIDDEN_INPUT_SECRET_KEYS: frozenset[str] = frozenset(
    {
        "password",
        "passwd",
        "ssh_password",
        "ansible_password",
        "ansible_become_password",
        "private_key",
        "ssh_private_key",
        "secret_key",
        "api_key",
        "api_token",
    }
)

SENSITIVE_VAR_SUBSTRINGS: Tuple[str, ...] = (
    "PASSWORD",
    "PASSWD",
    "SECRET",
    "TOKEN",
    "API_KEY",
    "PRIVATE_KEY",
)


def ok_response(
    data: Any,
    warnings: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Build a uniform successful MCP tool envelope."""
    return {
        "ok": True,
        "data": data,
        "warnings": list(warnings or []),
        "error": None,
    }


def error_response(
    code: str,
    message: str,
    *,
    details: Optional[Dict[str, Any]] = None,
    warnings: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Build a uniform failed MCP tool envelope."""
    return {
        "ok": False,
        "data": None,
        "warnings": list(warnings or []),
        "error": {
            "code": code,
            "message": message,
            "details": details or {},
        },
    }


def _env_truthy(name: str) -> bool:
    """Return True when an opt-in environment flag is explicitly enabled."""
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


@dataclass
class McpSecurityPolicy:
    """Fail-closed permission and credential-hygiene policy for local MCP tools."""

    allow_deploy: bool = False
    allow_component_write: bool = False
    plan_ttl_seconds: int = 600

    @classmethod
    def from_env(
        cls,
        *,
        allow_deploy: Optional[bool] = None,
        allow_component_write: Optional[bool] = None,
        plan_ttl_seconds: int = 600,
    ) -> "McpSecurityPolicy":
        """Construct policy with explicit CLI flags taking precedence over env vars."""
        deploy_enabled = (
            allow_deploy
            if allow_deploy is not None
            else _env_truthy("NJORD_MCP_ALLOW_DEPLOY")
        )
        write_enabled = (
            allow_component_write
            if allow_component_write is not None
            else _env_truthy("NJORD_MCP_ALLOW_COMPONENT_WRITE")
        )
        return cls(
            allow_deploy=deploy_enabled,
            allow_component_write=write_enabled,
            plan_ttl_seconds=max(30, int(plan_ttl_seconds)),
        )

    def check_no_plaintext_secrets(
        self,
        arguments: Dict[str, Any],
        *,
        password_var_ids: Optional[Set[str]] = None,
    ) -> Optional[str]:
        """Reject plaintext passwords or secret values passed inside tool arguments."""
        for key, value in arguments.items():
            if key.lower() in FORBIDDEN_INPUT_SECRET_KEYS and value not in (None, ""):
                return (
                    f"Plaintext credential field '{key}' is forbidden in MCP tool "
                    "arguments. Use SSH keys or a local env_file instead."
                )

        non_secret_vars = arguments.get("non_secret_vars")
        if isinstance(non_secret_vars, dict):
            pw_ids = password_var_ids or set()
            for var_key, var_val in non_secret_vars.items():
                if var_val in (None, ""):
                    continue
                upper_key = str(var_key).upper()
                if var_key in pw_ids or any(
                    marker in upper_key for marker in SENSITIVE_VAR_SUBSTRINGS
                ):
                    return (
                        f"Sensitive variable '{var_key}' must not be supplied in "
                        "non_secret_vars. Store secrets in a local env_file instead."
                    )
        return None

    def sanitize_output(
        self,
        value: Any,
        *,
        extra_secrets: Optional[Iterable[str]] = None,
    ) -> Any:
        """Recursively redact credentials from strings inside tool responses."""
        secrets_list = list(extra_secrets) if extra_secrets else None
        if isinstance(value, str):
            return redact_credentials(value, extra_secrets=secrets_list)
        if isinstance(value, list):
            return [
                self.sanitize_output(item, extra_secrets=secrets_list) for item in value
            ]
        if isinstance(value, dict):
            return {
                k: self.sanitize_output(v, extra_secrets=secrets_list)
                for k, v in value.items()
            }
        return value


def load_local_env_file(env_file_path: str) -> Tuple[Dict[str, str], Optional[str]]:
    """Read KEY=VALUE pairs from a local .env file without echoing values to LLM."""
    path = Path(env_file_path).expanduser().resolve()
    if not path.is_file():
        return {}, f"Local env_file not found: {env_file_path}"

    loaded: Dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        clean_key = key.strip()
        clean_val = val.strip().strip('"').strip("'")
        if clean_key:
            loaded[clean_key] = clean_val
    return loaded, None


def compute_plan_digest(plan_payload: Dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 hash over canonical deployment plan inputs."""
    canonical = json.dumps(plan_payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class PlanStore:
    """In-memory two-phase plan registry with TTL and SHA-256 verification."""

    def __init__(self, ttl_seconds: int = 600) -> None:
        self._ttl_seconds = max(30, int(ttl_seconds))
        self._plans: Dict[str, Dict[str, Any]] = {}

    def _purge_expired(self, now: float) -> None:
        expired_ids = [
            pid for pid, rec in self._plans.items() if rec["expires_at"] <= now
        ]
        for pid in expired_ids:
            self._plans.pop(pid, None)

    def create_plan(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Store a validated plan and return its ID, SHA-256 digest, and TTL."""
        now = time.monotonic()
        self._purge_expired(now)
        plan_id = f"plan_{uuid.uuid4().hex[:12]}"
        digest = compute_plan_digest(payload)
        self._plans[plan_id] = {
            "payload": payload,
            "sha256": digest,
            "expires_at": now + self._ttl_seconds,
        }
        return {
            "plan_id": plan_id,
            "plan_sha256": digest,
            "expires_in_seconds": self._ttl_seconds,
        }

    def consume_plan(
        self,
        plan_id: str,
        plan_sha256: str,
        confirm_target_host: str,
    ) -> Tuple[Optional[Dict[str, Any]], Optional[Tuple[str, str]]]:
        """Validate and consume a one-shot deployment plan."""
        now = time.monotonic()
        self._purge_expired(now)

        record = self._plans.get(plan_id)
        if not record:
            return None, (
                E_PLAN_REQUIRED,
                f"Unknown or expired plan_id '{plan_id}'. Run njord_plan_deployment "
                "first.",
            )

        if record["sha256"] != plan_sha256:
            return None, (
                E_PLAN_MISMATCH,
                "Provided plan_sha256 does not match stored deployment plan.",
            )

        expected_host = str(record["payload"].get("target_host", ""))
        if confirm_target_host.strip() != expected_host:
            return None, (
                E_PLAN_MISMATCH,
                f"confirm_target_host '{confirm_target_host}' does not match planned "
                f"target_host '{expected_host}'.",
            )

        consumed = self._plans.pop(plan_id)
        return consumed["payload"], None
