"""Serve a fixture through the real Muse MCP server, and talk to it over HTTP.

The server code is loaded from muse/api/index.py unchanged, so the eval
exercises the same auth, JSON-RPC handling and expiry logic that runs on Vercel.
"""

from __future__ import annotations

import importlib.util
import json
import os
import secrets
import tempfile
import threading
import urllib.request
from contextlib import contextmanager
from http.server import HTTPServer
from pathlib import Path

INDEX = Path(__file__).resolve().parents[2] / "muse" / "api" / "index.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("muse_index_eval", INDEX)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@contextmanager
def serve(snapshot: dict | None):
    """Run the server on a random local port with this snapshot; yield an MCPClient."""
    mod = _load_module()
    key = secrets.token_urlsafe(32)
    old_key = os.environ.get("MUSE_API_KEY")
    os.environ["MUSE_API_KEY"] = key
    with tempfile.TemporaryDirectory() as tmp:
        data = Path(tmp) / "latest.json"
        if snapshot is not None:
            data.write_text(json.dumps(snapshot, ensure_ascii=False), encoding="utf-8")
        mod.DATA = data
        srv = HTTPServer(("127.0.0.1", 0), mod.handler)
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            yield MCPClient(f"http://127.0.0.1:{srv.server_port}/mcp", key)
        finally:
            srv.shutdown()
            srv.server_close()
            if old_key is None:
                os.environ.pop("MUSE_API_KEY", None)
            else:
                os.environ["MUSE_API_KEY"] = old_key


class MCPClient:
    """Minimal Streamable-HTTP MCP client: JSON bodies, no SSE, no session."""

    def __init__(self, url: str, key: str):
        self.url, self.key, self._id = url, key, 0
        self.instructions = ""

    def _post(self, body: dict) -> dict | None:
        req = urllib.request.Request(
            self.url, json.dumps(body).encode(),
            {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
             "Authorization": f"Bearer {self.key}"},
            method="POST")
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
        return json.loads(raw) if raw else None

    def _rpc(self, method: str, params: dict | None = None) -> dict:
        self._id += 1
        return self._post({"jsonrpc": "2.0", "id": self._id, "method": method, "params": params or {}})

    def initialize(self) -> None:
        r = self._rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                     "clientInfo": {"name": "stockpilot-agent-eval", "version": "1"}})
        self.instructions = r["result"].get("instructions", "")
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def list_tools(self) -> list[dict]:
        return self._rpc("tools/list")["result"]["tools"]

    def call_tool(self, name: str, arguments: dict) -> tuple[str, bool]:
        """Return (text, is_error). JSON-RPC errors come back as error text too."""
        r = self._rpc("tools/call", {"name": name, "arguments": arguments})
        if "error" in r:
            return f"Error: {r['error']['message']}", True
        result = r["result"]
        text = "\n".join(c.get("text", "") for c in result.get("content", []) if c.get("type") == "text")
        return text, bool(result.get("isError"))
