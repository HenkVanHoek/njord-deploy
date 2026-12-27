# tests/mcp_server/test_server_stdio.py
"""Unit tests for the zero-dependency JSON-RPC 2.0 stdio MCP server."""

from __future__ import annotations

import io
import json
from unittest.mock import MagicMock

from mcp_server.policy import ok_response
from mcp_server.server import DEFAULT_PROTOCOL_VERSION, NjordMcpServer


def _make_server() -> tuple[NjordMcpServer, MagicMock]:
    toolset = MagicMock()
    toolset.list_tools.return_value = [{"name": f"tool_{i}"} for i in range(7)]
    toolset.dispatch_tool.return_value = ok_response({"status": "ok"})
    return NjordMcpServer(toolset=toolset, server_version="1.2.0"), toolset


def test_stdio_protocol_full_roundtrip() -> None:
    server, toolset = _make_server()
    messages = [
        "",
        "not valid json",
        json.dumps([1, 2, 3]),
        json.dumps({"jsonrpc": "2.0", "id": 1}),
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "initialize",
                "params": {"protocolVersion": "2025-03-26"},
            }
        ),
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "initialize",
                "params": {"protocolVersion": "1999-01-01"},
            }
        ),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/custom_ignored"}),
        json.dumps({"jsonrpc": "2.0", "id": 4, "method": "ping"}),
        json.dumps({"jsonrpc": "2.0", "id": 5, "method": "tools/list"}),
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {
                    "name": "njord_list_components",
                    "arguments": {"query": "g"},
                },
            }
        ),
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 7,
                "method": "tools/call",
                "params": {},
            }
        ),
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 8,
                "method": "tools/call",
                "params": {"name": "njord_list_components", "arguments": "not-dict"},
            }
        ),
        json.dumps({"jsonrpc": "2.0", "id": 9, "method": "unknown/method"}),
    ]

    in_buf = io.StringIO("\n".join(messages) + "\n")
    out_buf = io.StringIO()
    server.serve_stdio(in_stream=in_buf, out_stream=out_buf)

    responses = [json.loads(line) for line in out_buf.getvalue().splitlines() if line]
    # Notifications produce no response: 11 responses for 13 non-empty lines
    assert len(responses) == 11

    assert responses[0]["error"]["code"] == -32700
    assert responses[1]["error"]["code"] == -32600
    assert responses[2]["error"]["code"] == -32600
    assert responses[3]["result"]["protocolVersion"] == "2025-03-26"
    assert responses[4]["result"]["protocolVersion"] == DEFAULT_PROTOCOL_VERSION
    assert responses[5]["result"] == {}
    assert len(responses[6]["result"]["tools"]) == 7

    call_res = responses[7]["result"]
    assert call_res["isError"] is False
    decoded_text = json.loads(call_res["content"][0]["text"])
    assert decoded_text["ok"] is True
    toolset.dispatch_tool.assert_called_once_with(
        "njord_list_components", {"query": "g"}
    )

    assert responses[8]["error"]["code"] == -32602
    assert responses[9]["error"]["code"] == -32602
    assert responses[10]["error"]["code"] == -32601
