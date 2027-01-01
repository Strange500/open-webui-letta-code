"""Local fixture tests plus an adapter check invoked by tests/wheel.py."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SERVER = str(Path(__file__).resolve().with_name("mcp_server.py"))
TOOL = "mcp__fixture__lookup"


def check_mcp(cli, env, agent):
    # Use the unmodified Letta CLI. Its MCP catalogue is keyed by agent ID
    # and local store path. Never expose this server to the chat test agent.
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp).resolve()
        settings = home / ".letta/settings.json"
        settings.parent.mkdir()
        server = dict(name="fixture", transport="stdio", command=sys.executable,
                      args=["-IB", SERVER], env={"FIXTURE_VALUE": "synthetic-only"})
        entry = dict(agentId=agent, baseUrl=f"local:{home}/.letta/lc-local-backend",
                     mcpServers=[server])
        settings.write_text(json.dumps({"agents": [entry]}))

        def mcp(*args, owner=agent, expected=0):
            result = subprocess.run(
                [*cli, "mcp", *args, "--agent", owner],
                cwd=home, env=dict(env, HOME=str(home)), stdin=subprocess.DEVNULL,
                capture_output=True, timeout=20,
            )
            assert result.returncode == expected, (args[0], result.returncode)
            return json.loads(result.stdout)

        assert mcp("list", owner="agent-local-other") == []
        assert mcp("get", "fixture")["env"] == {"FIXTURE_VALUE": "[REDACTED]"}
        tool, = mcp("tools", "--full")
        assert tool["name"] == TOOL and tool["inputSchema"]["required"] == ["key"]
        for key, code, text in [("public", 0, "record-42"), ("private", 2, "denied")]:
            result = mcp("call", TOOL, "--args", json.dumps({"key": key}), expected=code)
            assert result["isError"] is bool(code)
            assert result["content"] == [{"type": "text", "text": text}]
        print("Letta MCP stdio: agent scope, redaction, discovery, success and refusal OK")


class FixtureTests(unittest.TestCase):
    def test_stdio_session(self):
        requests = [
            {"id": 0, "method": "tools/list"},
            {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"id": 2, "method": "tools/list"},
            {"method": "notifications/initialized"},
            {"id": 3, "method": "tools/list"},
            {"id": 4, "method": "tools/call", "params": {"name": "lookup", "arguments": {"key": "public"}}},
            {"id": 5, "method": "tools/call", "params": {"name": "lookup", "arguments": {"key": "private"}}},
            {"id": 6, "method": "unknown"},
        ]
        stream = "".join(json.dumps(dict(r, jsonrpc="2.0")) + "\n" for r in requests)
        out = subprocess.check_output(
            [sys.executable, "-IB", SERVER], input=stream, text=True, timeout=5,
        )
        replies = [json.loads(line) for line in out.splitlines()]
        self.assertEqual([(r["jsonrpc"], r["id"]) for r in replies], [("2.0", i) for i in range(7)])
        self.assertEqual(replies[0]["error"]["code"], -32600)
        self.assertEqual(replies[1]["result"]["capabilities"], {"tools": {}})
        self.assertEqual(replies[2]["error"]["code"], -32600)
        self.assertEqual(replies[3]["result"]["tools"][0]["name"], "lookup")
        self.assertEqual(replies[4]["result"]["content"][0]["text"], "record-42")
        self.assertTrue(replies[5]["result"]["isError"])
        self.assertNotIn("private", out)
        self.assertEqual(replies[6]["error"]["code"], -32601)


if __name__ == "__main__":
    unittest.main()
