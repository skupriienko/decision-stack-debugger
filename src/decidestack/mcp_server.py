"""Zero-dependency Stdio JSON-RPC 2.0 MCP Server (protocolVersion 2026-07-28) for decidestack."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, TextIO

from .engine import (
    audit_decision_bundle,
    read_decision_journal,
    reframe_solomon_distance,
    scan_kahneman_biases,
    unwind_decision_trace,
    verify_license_token,
    verify_popper_falsifiers,
)
from .rust_core import benchmark_backends

SERVER_NAME = "decidestack-mcp"
SERVER_VERSION = "1.0.2"
PROTOCOL_VERSION = "2026-07-28"
MAX_STDIN_LINE_BYTES = 4_194_304

TOOLS: list[dict[str, Any]] = [
    {
        "name": "dsd_unwind_trace",
        "description": "Unwind dependent decision frames and pinpoint root-cause premise.",
        "inputSchema": {
            "type": "object",
            "required": ["frames"],
            "properties": {
                "frames": {"type": "array"},
                "failed_outcome": {"type": "string"},
                "invalidated_assumptions": {"type": "array"},
            },
        },
    },
    {
        "name": "dsd_verify_falsifiers",
        "description": "Gate decision commit unless >=3 concrete failure conditions and mitigations exist.",
        "inputSchema": {
            "type": "object",
            "required": ["claim", "falsifiers"],
            "properties": {
                "decision_id": {"type": "string"},
                "claim": {"type": "string"},
                "falsifiers": {"type": "array"},
                "min_falsifiers": {"type": "integer"},
            },
        },
    },
    {
        "name": "dsd_scan_biases",
        "description": "Detect sunk-cost, anchoring, planning-fallacy, and confirmation-bias signals.",
        "inputSchema": {
            "type": "object",
            "required": ["text"],
            "properties": {"text": {"type": "string"}, "estimates": {"type": "object"}},
        },
    },
    {
        "name": "dsd_reframe_solomon",
        "description": "Apply 3rd-person Solomon's-paradox advisor transform and emit JSONL journal entry.",
        "inputSchema": {
            "type": "object",
            "required": ["statement"],
            "properties": {
                "statement": {"type": "string"},
                "actor_name": {"type": "string"},
                "decision_id": {"type": "string"},
                "outcome_horizon": {"type": "string"},
                "journal_path": {"type": "string"},
            },
        },
    },
    {
        "name": "dsd_audit_decision",
        "description": "Run full 4-check decision bundle audit.",
        "inputSchema": {"type": "object", "required": ["bundle"], "properties": {"bundle": {"type": "object"}}},
    },
    {
        "name": "dsd_read_journal",
        "description": "Read and summarize a JSONL decision journal file.",
        "inputSchema": {"type": "object", "required": ["journal_path"], "properties": {"journal_path": {"type": "string"}}},
    },
    {
        "name": "dsd_verify_license",
        "description": "Verify OSS Apache-2.0 license status.",
        "inputSchema": {"type": "object", "properties": {"token": {"type": "string"}}},
    },
    {
        "name": "dsd_benchmark",
        "description": "Benchmark Python fallback vs Pure Safe Rust worker.",
        "inputSchema": {"type": "object", "properties": {"iterations": {"type": "integer"}}},
    },
]


def _call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "dsd_unwind_trace":
        return unwind_decision_trace(
            args["frames"],
            failed_outcome=args.get("failed_outcome"),
            invalidated_assumptions=args.get("invalidated_assumptions"),
        )
    if name == "dsd_verify_falsifiers":
        return verify_popper_falsifiers(
            decision_id=str(args.get("decision_id", "unnamed-decision")),
            claim=str(args["claim"]),
            falsifiers=args["falsifiers"],
            min_falsifiers=int(args.get("min_falsifiers", 3)),
        )
    if name == "dsd_scan_biases":
        return scan_kahneman_biases(str(args["text"]), estimates=args.get("estimates"))
    if name == "dsd_reframe_solomon":
        jpath = Path(str(args["journal_path"])) if args.get("journal_path") else None
        return reframe_solomon_distance(
            str(args["statement"]),
            actor_name=str(args.get("actor_name", "the decision-maker")),
            decision_id=str(args.get("decision_id", "dec-001")),
            outcome_horizon=str(args.get("outcome_horizon", "6 months")),
            journal_path=jpath,
        )
    if name == "dsd_audit_decision":
        return audit_decision_bundle(args["bundle"])
    if name == "dsd_read_journal":
        return read_decision_journal(Path(str(args["journal_path"])))
    if name == "dsd_verify_license":
        return verify_license_token(args.get("token"))
    if name == "dsd_benchmark":
        return benchmark_backends(int(args.get("iterations", 200)))
    raise KeyError(f"Unknown tool {name!r}")


def handle_rpc_request(req: dict[str, Any]) -> dict[str, Any] | None:
    req_id = req.get("id")
    method = req.get("method")
    if method == "notifications/initialized":
        return None
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = req.get("params") or {}
        try:
            payload = _call_tool(str(params.get("name", "")), dict(params.get("arguments") or {}))
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": json.dumps(payload)}], "isError": False},
            }
        except (KeyError, TypeError, ValueError, OSError) as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": json.dumps({"error": str(exc)})}], "isError": True},
            }
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}


def run_stdio_server(stdin: TextIO | None = None, stdout: TextIO | None = None) -> None:
    in_stream = stdin or sys.stdin
    out_stream = stdout or sys.stdout
    for line in in_stream:
        if len(line.encode("utf-8")) > MAX_STDIN_LINE_BYTES:
            resp: dict[str, Any] | None = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Request line exceeds 4 MiB guard"},
            }
        else:
            raw = line.strip()
            if not raw:
                continue
            try:
                req = json.loads(raw)
                resp = handle_rpc_request(req)
            except json.JSONDecodeError as exc:
                resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}
        if resp is not None:
            out_stream.write(json.dumps(resp) + "\n")
            out_stream.flush()


def main() -> None:
    run_stdio_server()


if __name__ == "__main__":
    main()
