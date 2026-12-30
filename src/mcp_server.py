import asyncio
import json
import secrets
from urllib.parse import urlparse

SUPPORTED_PROTOCOL_VERSIONS = ("2025-03-26", "2025-06-18", "2025-11-25")
LATEST_PROTOCOL_VERSION = SUPPORTED_PROTOCOL_VERSIONS[-1]
MAX_BODY = 1024 * 1024
MAX_HEADER_BYTES = 16384
_HEADER_TIMEOUT = 5.0
_BODY_TIMEOUT = 5.0
_HANDLER_TIMEOUT = 10.0


def _send(writer, status, body=b"", extra=None):
    if isinstance(body, (dict, list)):
        body = json.dumps(body).encode()
    elif isinstance(body, str):
        body = body.encode()
    reason = {200: "OK", 202: "Accepted", 400: "Bad Request", 401: "Unauthorized",
              403: "Forbidden", 405: "Method Not Allowed", 411: "Length Required",
              413: "Payload Too Large", 414: "URI Too Long", 431: "Request Header Fields Too Large",
              500: "Internal Server Error", 501: "Not Implemented"}.get(status, "Error")
    lines = [f"HTTP/1.1 {status} {reason}", "Content-Type: application/json",
             f"Content-Length: {len(body)}", "Connection: close"]
    if extra:
        lines.extend(extra)
    writer.write(("\r\n".join(lines) + "\r\n\r\n").encode() + body)


def _rpc_error(req_id, code, message):
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


class MCPServer:
    def __init__(self, tools, call, notify):
        self.tools = list(tools)
        self._call = call
        self._notify = notify
        self._server = None
        self._tasks = set()
        self._token = None
        self._port = None
        self.running = False

    @property
    def token(self):
        return self._token

    @property
    def port(self):
        return self._port

    @property
    def endpoint(self):
        return f"http://127.0.0.1:{self._port}/mcp" if self._port else None

    def _emit(self, data):
        try:
            self._notify(dict(data))
        except Exception:
            pass

    async def start(self, port):
        if self.running:
            self._emit({"status": "error", "error": "MCP server already running"})
            return
        if not isinstance(port, int) or isinstance(port, bool) or not (0 <= port <= 65535):
            self._emit({"status": "error", "error": "Invalid port"})
            return
        self._token = secrets.token_urlsafe(32)
        try:
            self._server = await asyncio.start_server(self._handle, "127.0.0.1", port)
        except OSError as exc:
            self._server = None
            self._token = None
            self._port = None
            self._emit({"status": "error", "error": f"Failed to start MCP server: {exc}"})
            return
        self._port = self._server.sockets[0].getsockname()[1]
        self.running = True
        self._emit({"status": "running", "port": self._port, "endpoint": self.endpoint,
                    "token": self._token, "tools": [t.get("name") for t in self.tools if isinstance(t, dict)]})

    async def stop(self):
        if not self.running and self._server is None:
            return
        self._token = None
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if self._server is not None:
            self._server.close()
            try:
                await self._server.wait_closed()
            except Exception:
                pass
        self._server = None
        self.running = False
        self._port = None
        self._emit({"status": "stopped"})

    async def _handle(self, reader, writer):
        task = asyncio.current_task()
        self._tasks.add(task)
        try:
            await asyncio.wait_for(self._serve(reader, writer), _HEADER_TIMEOUT + _BODY_TIMEOUT + _HANDLER_TIMEOUT + 5)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            try:
                writer.close()
            except Exception:
                pass
        except Exception:
            try:
                _send(writer, 500, {"error": "internal error"})
            except Exception:
                pass
        finally:
            self._tasks.discard(task)
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

    async def _read_headers(self, reader):
        raw = b""
        while b"\r\n\r\n" not in raw:
            chunk = await asyncio.wait_for(reader.read(4096), _HEADER_TIMEOUT)
            if not chunk:
                return None
            raw += chunk
            if len(raw) > MAX_HEADER_BYTES:
                return "too_large"
        head, rest = raw.split(b"\r\n\r\n", 1)
        lines = head.decode("latin-1").split("\r\n")
        parts = lines[0].split(" ")
        if len(parts) != 3:
            return "bad_request"
        method, target, version = parts
        if version not in ("HTTP/1.1", "HTTP/1.0") or len(target) > 2048:
            return "bad_request"
        headers = {}
        for line in lines[1:]:
            if ":" not in line or line.startswith((" ", "\t")):
                return "bad_request"
            name, value = line.split(":", 1)
            key = name.strip().lower()
            if not key or key in headers:  # ambiguous duplicate header
                return "bad_request"
            headers[key] = value.strip()
        return method, target, headers, rest

    async def _serve(self, reader, writer):
        parsed = await self._read_headers(reader)
        if parsed is None:
            return
        if parsed == "too_large":
            _send(writer, 431, {"error": "headers too large"}); return
        if parsed == "bad_request":
            _send(writer, 400, {"error": "bad request"}); return
        method, target, headers, rest = parsed
        if "transfer-encoding" in headers:
            _send(writer, 400, {"error": "transfer-encoding not supported"}); return
        if method in ("GET", "DELETE"):
            _send(writer, 405, {"error": "method not allowed"}, ["Allow: POST"]); return
        if method != "POST":
            _send(writer, 405, {"error": "method not allowed"}, ["Allow: POST"]); return
        # Host / Origin enforced before auth/processing
        host = headers.get("host")
        if not host:
            _send(writer, 400, {"error": "missing Host"}); return
        actual_port = self._port
        if host not in (f"127.0.0.1:{actual_port}", f"localhost:{actual_port}"):
            _send(writer, 403, {"error": "invalid Host"}); return
        origin = headers.get("origin")
        if origin is not None:
            try:
                u = urlparse(origin)
                ok = u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost") and u.port == actual_port
            except Exception:
                ok = False
            if not ok:
                _send(writer, 403, {"error": "invalid Origin"}); return
        if target.split("?")[0] != "/mcp":
            _send(writer, 404, {"error": "not found"}); return
        auth = headers.get("authorization", "")
        if self._token is None or not secrets.compare_digest(auth, f"Bearer {self._token}"):
            _send(writer, 401, {"error": "unauthorized"}, ["WWW-Authenticate: Bearer"]); return
        if not headers.get("content-type", "").lower().startswith("application/json"):
            _send(writer, 415, {"error": "expected application/json"}); return
        if "content-length" not in headers:
            _send(writer, 411, {"error": "missing Content-Length"}); return
        try:
            length = int(headers["content-length"])
        except ValueError:
            _send(writer, 400, {"error": "invalid Content-Length"}); return
        if length < 0 or length > MAX_BODY:
            _send(writer, 413, {"error": "payload too large"}); return
        body = rest
        while len(body) < length:
            chunk = await asyncio.wait_for(reader.read(min(65536, length - len(body))), _BODY_TIMEOUT)
            if not chunk:
                _send(writer, 400, {"error": "truncated body"}); return
            body += chunk
        try:
            payload = json.loads(body[:length])
        except Exception:
            _send(writer, 200, _rpc_error(None, -32700, "Parse error")); return
        status, response = await self._dispatch(payload)
        if status == 202:
            _send(writer, 202, b"")
        else:
            _send(writer, status, response)

    async def _dispatch(self, payload):
        if not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0" or not isinstance(payload.get("method"), str):
            rid = payload.get("id") if isinstance(payload, dict) else None
            return 200, _rpc_error(rid, -32600, "Invalid Request")
        method = payload["method"]
        is_notification = "id" not in payload
        if is_notification:
            if method == "notifications/initialized":
                return 202, None
            return 202, None
        rid = payload["id"]
        if not isinstance(rid, (int, str)) or isinstance(rid, bool):
            return 200, _rpc_error(None, -32600, "Invalid Request")
        params = payload.get("params", {})
        if params is None:
            params = {}
        if not isinstance(params, dict):
            return 200, _rpc_error(rid, -32602, "Invalid params")
        if method == "initialize":
            requested = params.get("protocolVersion")
            version = requested if requested in SUPPORTED_PROTOCOL_VERSIONS else LATEST_PROTOCOL_VERSION
            return 200, {"jsonrpc": "2.0", "id": rid, "result": {
                "protocolVersion": version, "capabilities": {"tools": {}},
                "serverInfo": {"name": "Deimos", "version": "1.0.0"}}}
        if method == "ping":
            return 200, {"jsonrpc": "2.0", "id": rid, "result": {}}
        if method == "tools/list":
            return 200, {"jsonrpc": "2.0", "id": rid, "result": {"tools": self.tools}}
        if method == "tools/call":
            name = params.get("name")
            arguments = params.get("arguments", {})
            if not isinstance(name, str) or not isinstance(arguments, dict):
                return 200, _rpc_error(rid, -32602, "Invalid params")
            if name not in {t.get("name") for t in self.tools if isinstance(t, dict)}:
                self._emit({"activity": "tools/call", "tool": name, "ok": False})
                return 200, {"jsonrpc": "2.0", "id": rid, "result": {
                    "content": [{"type": "text", "text": f"Unknown tool: {name}"}], "isError": True}}
            try:
                value = await asyncio.wait_for(self._call(name, arguments), _HANDLER_TIMEOUT)
                json.dumps(value)  # must be JSON-ready
            except ValueError as exc:
                self._emit({"activity": "tools/call", "tool": name, "ok": False})
                return 200, {"jsonrpc": "2.0", "id": rid, "result": {
                    "content": [{"type": "text", "text": str(exc)}], "isError": True}}
            except Exception:
                self._emit({"activity": "tools/call", "tool": name, "ok": False})
                return 200, _rpc_error(rid, -32603, "Internal error")
            self._emit({"activity": "tools/call", "tool": name, "ok": True})
            return 200, {"jsonrpc": "2.0", "id": rid, "result": {
                "content": [{"type": "text", "text": json.dumps(value)}], "isError": False}}
        return 200, _rpc_error(rid, -32601, f"Method not found: {method}")
