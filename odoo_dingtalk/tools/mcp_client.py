# -*- coding: utf-8 -*-
"""Minimal MCP (Model Context Protocol) client for the DingTalk MCP gateway.

DingTalk publishes its MCP services on the ``Streamable HTTP`` transport: every
call is a JSON-RPC 2.0 message POSTed to the endpoint copied from the MCP market
(``https://mcp-gw.dingtalk.com/server/xxxx?key=yyyy``), and the answer comes back
either as ``application/json`` or as a ``text/event-stream`` stream.

Only the standard library and ``requests`` are used: no MCP SDK is required, so
the module keeps working on a plain Odoo installation.

Reference: https://modelcontextprotocol.io/specification/2025-06-18/basic/transports
"""
import json
import logging

import requests

_logger = logging.getLogger(__name__)

#: Protocol revisions we know how to speak, newest first
SUPPORTED_PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_PROTOCOL_VERSION = SUPPORTED_PROTOCOL_VERSIONS[0]
CLIENT_INFO = {"name": "odoo-dingtalk", "version": "20.0.3.0.0"}

#: Human readable hints for the HTTP statuses the gateway is known to return
HTTP_HINTS = {
    400: "the request does not match the MCP protocol, check that the endpoint "
         "is a Streamable HTTP URL copied from the market (it must carry the key)",
    401: "the key of the MCP endpoint is invalid, regenerate the endpoint in the MCP market",
    403: "this DingTalk account or application is not allowed to use this MCP service, "
         "open it first in the MCP market",
    404: "the MCP endpoint does not exist or the session expired, copy a fresh endpoint",
    405: "this endpoint does not accept Streamable HTTP, copy the MCP Server configuration again",
    429: "too many calls, retry in a few seconds",
}


class MCPError(Exception):
    """Raised for transport failures, HTTP errors and JSON-RPC errors."""

    def __init__(self, code, message, data=None, http_status=None):
        self.code = code
        self.message = message
        self.data = data
        self.http_status = http_status
        text = "MCP error [%s] %s" % (code, message)
        hint = HTTP_HINTS.get(http_status)
        if hint:
            text += " - %s" % hint
        super().__init__(text)

    def __str__(self):
        return super().__str__()


class DingTalkMCPClient:
    """Small synchronous MCP client (initialize / tools.list / tools.call)."""

    MAX_ATTEMPTS = 2
    RETRY_DELAY = 1.0
    MAX_TOOL_PAGES = 50

    def __init__(self, url, timeout=30, verify=True, headers=None):
        if not url:
            raise ValueError("The MCP endpoint is required.")
        self.url = url
        self.timeout = timeout or 30
        self.verify = verify
        self.session = requests.Session()
        self.session.headers.update({
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": "odoo-dingtalk-mcp/1.0",
        })
        for key, value in (headers or {}).items():
            if value:
                self.session.headers[key] = value
        self.session_id = None
        self.protocol_version = None
        self.server_info = {}
        self.capabilities = {}
        self.instructions = ""
        self._request_id = 0
        self._initialized = False
        if not verify:
            requests.packages.urllib3.disable_warnings()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def initialize(self):
        """Run the handshake, return the ``initialize`` result."""
        last_error = None
        for version in SUPPORTED_PROTOCOL_VERSIONS:
            try:
                result = self._rpc("initialize", {
                    "protocolVersion": version,
                    "capabilities": {"roots": {"listChanged": False}},
                    "clientInfo": CLIENT_INFO,
                }, allow_reinit=False)
            except MCPError as exc:
                # 400 / -32602 usually means the revision is not supported by the server
                last_error = exc
                if exc.http_status == 400 or exc.code == -32602:
                    _logger.info("MCP server refused protocol %s, trying an older revision", version)
                    self.reset()
                    continue
                raise
            self.protocol_version = result.get("protocolVersion") or version
            self.server_info = result.get("serverInfo") or {}
            self.capabilities = result.get("capabilities") or {}
            self.instructions = result.get("instructions") or ""
            self._initialized = True
            # the notification has no id and no answer, a 202 is expected
            self._rpc("notifications/initialized", notify=True, allow_reinit=False)
            return result
        raise last_error or MCPError(-1, "Unable to negotiate a MCP protocol version")

    def list_tools(self):
        """Return every tool exposed by the server (follows the pagination cursor)."""
        self._ensure_initialized()
        tools, cursor, pages = [], None, 0
        while pages < self.MAX_TOOL_PAGES:
            pages += 1
            result = self._rpc("tools/list", {"cursor": cursor} if cursor else {})
            tools.extend(result.get("tools") or [])
            cursor = result.get("nextCursor")
            if not cursor:
                break
        return tools

    def call_tool(self, name, arguments=None):
        """Call one tool, raise :class:`MCPError` when the tool reports a failure."""
        self._ensure_initialized()
        result = self._rpc("tools/call", {"name": name, "arguments": arguments or {}})
        if result.get("isError"):
            raise MCPError(-2, format_tool_result(result) or "the tool returned an error", data=result)
        return result

    def ping(self):
        """Health check allowed by the specification."""
        self._ensure_initialized()
        return self._rpc("ping")

    def terminate(self):
        """Close the server side session, best effort."""
        if not self.session_id:
            return
        try:
            self.session.delete(self.url, headers={"Mcp-Session-Id": self.session_id},
                                timeout=(5, self.timeout), verify=self.verify)
        except requests.exceptions.RequestException:
            pass
        finally:
            self.reset()

    def reset(self):
        self.session_id = None
        self.protocol_version = None
        self._initialized = False

    def close(self):
        self.session.close()

    # ------------------------------------------------------------------
    # JSON-RPC plumbing
    # ------------------------------------------------------------------
    def _ensure_initialized(self):
        if not self._initialized:
            self.initialize()

    def _next_id(self):
        self._request_id += 1
        return self._request_id

    def _rpc(self, method, params=None, notify=False, allow_reinit=True):
        """Send one JSON-RPC message and return its result (or None for a notification)."""
        attempt = 0
        while True:
            attempt += 1
            payload = {"jsonrpc": "2.0", "method": method}
            if params is not None:
                payload["params"] = params
            request_id = None
            if not notify:
                request_id = self._next_id()
                payload["id"] = request_id
            try:
                response = self._post(payload)
            except MCPError as exc:
                # an expired session answers 404: start a new one and replay the call once
                if exc.http_status == 404 and allow_reinit and self._initialized and not notify:
                    _logger.info("MCP session expired, opening a new one")
                    self.reset()
                    self.initialize()
                    return self._rpc(method, params, notify=notify, allow_reinit=False)
                if exc.http_status is None and attempt < self.MAX_ATTEMPTS:
                    _logger.warning("MCP transport error on %s, retrying: %s", method, exc)
                    continue
                raise
            if notify:
                return None
            if not isinstance(response, dict):
                raise MCPError(-1, "Unexpected answer to %s: %r" % (method, response))
            if response.get("error"):
                error = response["error"] or {}
                raise MCPError(
                    error.get("code", -1),
                    error.get("message") or "unknown JSON-RPC error",
                    data=error.get("data"),
                )
            return response.get("result")

    def _post(self, payload):
        headers = {}
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        if self.protocol_version:
            headers["MCP-Protocol-Version"] = self.protocol_version
        try:
            response = self.session.post(
                self.url, json=payload, headers=headers,
                timeout=(10, self.timeout), verify=self.verify, stream=True,
            )
        except requests.exceptions.RequestException as exc:
            raise MCPError(-1, "Network error: %s" % exc) from exc

        with response:
            session_id = response.headers.get("Mcp-Session-Id")
            if session_id:
                self.session_id = session_id
            if response.status_code >= 400:
                body = self._safe_text(response)
                code, message = self._parse_error_body(body)
                raise MCPError(code, message or "HTTP %s" % response.status_code,
                               data=body, http_status=response.status_code)
            content_type = (response.headers.get("Content-Type") or "").lower()
            if "text/event-stream" in content_type:
                return self._read_stream(response, payload.get("id"))
            if not response.content:
                return None
            if "json" not in content_type and not response.content.lstrip().startswith(b"{"):
                # some deployments answer with a plain text body on notifications
                return None
            try:
                return response.json()
            except ValueError as exc:
                raise MCPError(-1, "The MCP server returned a malformed JSON body") from exc

    def _read_stream(self, response, request_id):
        """Read a SSE stream and return the JSON-RPC answer matching ``request_id``."""
        data_lines, pending = [], []
        for raw in response.iter_lines(decode_unicode=True):
            if raw is None:
                continue
            line = raw.rstrip("\r")
            if not line:
                if data_lines:
                    message = self._decode_event("\n".join(data_lines))
                    data_lines = []
                    if message is not None:
                        if request_id is not None and message.get("id") == request_id:
                            return message
                        pending.append(message)
                continue
            if line.startswith(":"):
                continue
            if line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
        if data_lines:
            message = self._decode_event("\n".join(data_lines))
            if message is not None:
                if request_id is not None and message.get("id") == request_id:
                    return message
                pending.append(message)
        if pending:
            # the stream carried notifications only, hand back the last message
            return pending[-1]
        if request_id is None:
            return None
        raise MCPError(-1, "The MCP server closed the stream before answering")

    @staticmethod
    def _decode_event(chunk):
        try:
            return json.loads(chunk)
        except ValueError:
            _logger.debug("Ignoring a non JSON SSE event: %s", chunk[:200])
            return None

    @staticmethod
    def _safe_text(response):
        try:
            return response.text[:2000]
        except Exception:  # pragma: no cover - defensive
            return ""

    @staticmethod
    def _parse_error_body(body):
        """Extract ``code`` / ``message`` from an error body, whatever its shape."""
        if not body:
            return -1, ""
        try:
            data = json.loads(body)
        except ValueError:
            return -1, body[:300]
        if isinstance(data, dict):
            error = data.get("error")
            if isinstance(error, dict):
                return error.get("code", -1), error.get("message") or ""
            return data.get("code") or -1, data.get("message") or data.get("msg") or ""
        return -1, str(data)[:300]


# ----------------------------------------------------------------------
# Helpers shared with the models
# ----------------------------------------------------------------------
def format_tool_result(result):
    """Turn a ``tools/call`` result into readable text for the user interface."""
    if result is None:
        return ""
    if isinstance(result, str):
        return result
    if not isinstance(result, dict):
        return json.dumps(result, ensure_ascii=False, indent=2)
    content = result.get("content")
    if isinstance(content, list) and content:
        parts = []
        for item in content:
            if isinstance(item, dict):
                if item.get("type") == "text":
                    parts.append(item.get("text") or "")
                else:
                    parts.append(json.dumps(item, ensure_ascii=False, indent=2))
            else:
                parts.append(str(item))
        text = "\n".join(part for part in parts if part)
        if text:
            return text
    structured = result.get("structuredContent")
    if structured is not None:
        return json.dumps(structured, ensure_ascii=False, indent=2)
    return json.dumps(result, ensure_ascii=False, indent=2)


def default_arguments_from_schema(schema):
    """Build an argument skeleton from a JSON schema, used to prefill the wizard."""
    if not isinstance(schema, dict):
        return {}
    properties = schema.get("properties") or {}
    required = set(schema.get("required") or [])
    arguments = {}
    for name, spec in properties.items():
        if not isinstance(spec, dict):
            arguments[name] = ""
            continue
        if "default" in spec:
            arguments[name] = spec["default"]
            continue
        kind = spec.get("type")
        if kind == "string":
            arguments[name] = ""
        elif kind in ("integer", "number"):
            arguments[name] = 0
        elif kind == "boolean":
            arguments[name] = False
        elif kind == "array":
            arguments[name] = []
        elif kind == "object":
            arguments[name] = {}
        else:
            arguments[name] = "" if name in required else None
    return arguments
