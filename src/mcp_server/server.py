# src/mcp_server/server.py
"""Zero-dependency JSON-RPC 2.0 stdio transport for the NjordDeploy MCP server."""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, Optional, TextIO

from mcp_server.tools import NjordMcpToolset

SUPPORTED_PROTOCOL_VERSIONS = ("2025-03-26", "2024-11-05")
DEFAULT_PROTOCOL_VERSION = "2024-11-05"


def _jsonrpc_result(req_id: Any, result: Dict[str, Any]) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


class NjordMcpServer:
    """Minimal, deterministic JSON-RPC 2.0 MCP server over newline-delimited stdio."""

    def __init__(
        self,
        toolset: NjordMcpToolset,
        *,
        server_name: str = "njord-deploy-mcp",
        server_version: str = "1.2.0",
    ) -> None:
        self.toolset = toolset
        self.server_name = server_name
        self.server_version = server_version

    def handle_message(self, message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Process one decoded JSON-RPC message; return None for notifications."""
        req_id = message.get("id")
        method = message.get("method")
        params = message.get("params")

        if not isinstance(method, str):
            return _jsonrpc_error(req_id, -32600, "Invalid Request: missing method.")

        if method == "notifications/initialized":
            return None

        if method == "ping":
            return _jsonrpc_result(req_id, {})

        if method == "initialize":
            client_version = (
                params.get("protocolVersion") if isinstance(params, dict) else None
            )
            negotiated = (
                client_version
                if client_version in SUPPORTED_PROTOCOL_VERSIONS
                else DEFAULT_PROTOCOL_VERSION
            )
            return _jsonrpc_result(
                req_id,
                {
                    "protocolVersion": negotiated,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {
                        "name": self.server_name,
                        "version": self.server_version,
                    },
                },
            )

        if method == "tools/list":
            return _jsonrpc_result(req_id, {"tools": self.toolset.list_tools()})

        if method == "tools/call":
            if not isinstance(params, dict) or not isinstance(params.get("name"), str):
                return _jsonrpc_error(
                    req_id, -32602, "Invalid params: 'name' string is required."
                )
            tool_name = params["name"]
            arguments = params.get("arguments")
            if arguments is not None and not isinstance(arguments, dict):
                return _jsonrpc_error(
                    req_id, -32602, "Invalid params: 'arguments' must be an object."
                )
            tool_result = self.toolset.dispatch_tool(tool_name, arguments or {})
            return _jsonrpc_result(
                req_id,
                {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(tool_result, ensure_ascii=False),
                        }
                    ],
                    "isError": not bool(tool_result.get("ok", False)),
                },
            )

        if req_id is None:
            return None
        return _jsonrpc_error(req_id, -32601, f"Method not found: {method}")

    def serve_stdio(
        self,
        in_stream: Optional[TextIO] = None,
        out_stream: Optional[TextIO] = None,
    ) -> None:
        """Read newline-delimited JSON-RPC messages and write responses to stdout."""
        reader = in_stream or sys.stdin
        writer = out_stream or sys.stdout

        for raw_line in reader:
            line = raw_line.strip()
            if not line:
                continue
            try:
                decoded = json.loads(line)
            except json.JSONDecodeError as exc:
                err_resp = _jsonrpc_error(None, -32700, f"Parse error: {exc}")
                writer.write(json.dumps(err_resp, ensure_ascii=False) + "\n")
                writer.flush()
                continue

            if not isinstance(decoded, dict):
                err_resp = _jsonrpc_error(
                    None, -32600, "Invalid Request: expected JSON object."
                )
                writer.write(json.dumps(err_resp, ensure_ascii=False) + "\n")
                writer.flush()
                continue

            response = self.handle_message(decoded)
            if response is not None:
                writer.write(json.dumps(response, ensure_ascii=False) + "\n")
                writer.flush()
