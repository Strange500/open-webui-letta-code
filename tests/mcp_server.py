"""Single-purpose MCP stdio fixture. No HTTP, external services or file reads."""

import json
import sys


TOOL = {
    "name": "lookup",
    "description": "Look up a synthetic record",
    "inputSchema": {
        "type": "object",
        "properties": {"key": {"type": "string"}},
        "required": ["key"],
        "additionalProperties": False,
    },
}


def serve():
    state = "new"
    for line in sys.stdin:
        message = json.loads(line)
        method = message["method"]
        if "id" not in message:
            if method == "notifications/initialized" and state == "negotiated":
                state = "ready"
            continue

        reply = {"jsonrpc": "2.0", "id": message["id"]}
        params = message.get("params", {})
        if method == "initialize" and state == "new":
            reply["result"] = {
                "protocolVersion": "2025-06-18",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "personnel-fixture", "version": "1.0.0"},
            }
            state = "negotiated"
        elif method == "ping":
            reply["result"] = {}
        elif state != "ready":
            reply["error"] = {"code": -32600, "message": "Initialize first"}
        elif method == "tools/list":
            reply["result"] = {"tools": [TOOL]}
        elif method == "tools/call" and params.get("name") == TOOL["name"]:
            allowed = params.get("arguments") == {"key": "public"}
            reply["result"] = {
                "isError": not allowed,
                "content": [{"type": "text", "text": "record-42" if allowed else "denied"}],
            }
        else:
            reply["error"] = {"code": -32601, "message": "Unknown method or tool"}
        print(json.dumps(reply), flush=True)


if __name__ == "__main__":
    serve()
