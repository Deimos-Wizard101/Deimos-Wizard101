import asyncio
import json
import unittest
import urllib.error
import urllib.request

from src.mcp_server import MCPServer

TOOLS = [
    {
        "name": "echo",
        "description": "Echo",
        "inputSchema": {
            "type": "object",
            "properties": {"v": {"type": "string"}},
        },
    }
]


async def call(name, args):
    if name == "echo":
        if args.get("bad"):
            raise ValueError("bad input")
        return {"echo": args.get("v")}
    raise AssertionError(name)


def _sync_req(port, token, payload, method="POST", headers=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req_headers = {"Content-Type": "application/json"}
    if token:
        req_headers["Authorization"] = f"Bearer {token}"
    req_headers.update(headers or {})
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/mcp", data=data, method=method, headers=req_headers
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        with exc:
            body = exc.read()
            return exc.code, (json.loads(body) if body else {})


async def req(port, token, payload, method="POST", headers=None):
    return await asyncio.to_thread(_sync_req, port, token, payload, method, headers)


class TestMCP(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.notes = []
        self.s = MCPServer(TOOLS, call, self.notes.append)
        await self.s.start(0)
        self.assertTrue(self.s.running)
        self.port = self.s.port
        self.token = self.s.token

    async def asyncTearDown(self):
        await self.s.stop()
        self.assertFalse(self.s.running)
        self.assertIsNone(self.s.token)

    async def test_auth_and_initialize(self):
        status, _ = await req(self.port, None, {"jsonrpc": "2.0", "id": 1, "method": "ping"})
        self.assertEqual(status, 401)
        status, result = await req(
            self.port, self.token,
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-03-26"}},
        )
        self.assertEqual((status, result["result"]["protocolVersion"]), (200, "2025-03-26"))
        _, result = await req(
            self.port, self.token,
            {"jsonrpc": "2.0", "id": 2, "method": "initialize",
             "params": {"protocolVersion": "1999-01-01"}},
        )
        self.assertEqual(result["result"]["protocolVersion"], "2025-11-25")

    async def test_rejects_external_origin(self):
        status, _ = await req(
            self.port, self.token, {"jsonrpc": "2.0", "id": 1, "method": "ping"},
            headers={"Origin": "http://evil.example"},
        )
        self.assertEqual(status, 403)

    async def test_list_call_errors_and_methods(self):
        _, result = await req(self.port, self.token, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        self.assertEqual(result["result"]["tools"], TOOLS)
        _, result = await req(
            self.port, self.token,
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
             "params": {"name": "echo", "arguments": {"v": "hi"}}},
        )
        self.assertFalse(result["result"]["isError"])
        self.assertEqual(json.loads(result["result"]["content"][0]["text"]), {"echo": "hi"})
        _, result = await req(
            self.port, self.token,
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "echo", "arguments": {"bad": 1}}},
        )
        self.assertTrue(result["result"]["isError"])
        status, _ = await req(self.port, self.token, None, method="GET")
        self.assertEqual(status, 405)
        status, _ = await req(
            self.port, self.token, {"jsonrpc": "2.0", "method": "notifications/initialized"}
        )
        self.assertEqual(status, 202)
        self.assertTrue(any(n.get("status") == "running" for n in self.notes))


if __name__ == "__main__":
    unittest.main()
