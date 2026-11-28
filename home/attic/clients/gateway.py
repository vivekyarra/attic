"""Credential-free discovery of connectors granted to this Sprite."""

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import re
import sqlite3
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


API_ORIGIN = "https://api.sprites.dev"
GATEWAY = f"{API_ORIGIN}/v1/gateway"
_PROVIDER = r"[a-z][a-z0-9_-]{0,60}"
_CONNECTION = r"[a-zA-Z0-9_-]{1,128}"
# gateway_base_url is /v1/gateway/<provider> or /v1/gateway/<provider>/<connection_id> (both seen in Fly docs).
_GATEWAY_PATH = re.compile(rf"/v1/gateway/({_PROVIDER})(?:/({_CONNECTION}))?/?")
_SCOPE = re.compile(r"[a-zA-Z0-9_.:/-]{1,80}")
_MAX_DISCOVERY = 2 * 1024 * 1024


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_request(request, *, timeout):
    # Gateway authentication uses the Sprite network identity. Inherited proxy
    # settings and upstream redirects would take requests outside that boundary.
    return build_opener(ProxyHandler({}), _NoRedirect()).open(request, timeout=timeout)


@dataclass(frozen=True)
class Connection:
    provider: str
    connection_id: str
    base_url: str
    scopes: tuple[str, ...]


@dataclass(frozen=True)
class Discovery:
    status: str
    checked_at: str
    connections: tuple[Connection, ...] = ()


def _connections(payload):
    connections = {}

    def walk(node, provider=None):
        if isinstance(node, list):
            for value in node:
                walk(value, provider)
            return
        if not isinstance(node, dict):
            return

        provider = str(node.get("provider", provider or ""))
        url = node.get("gateway_base_url")
        scopes = node.get("scopes", [])
        if isinstance(scopes, str):
            scopes = scopes.replace(",", " ").split()
        if not isinstance(scopes, list):
            scopes = []
        scopes = tuple(sorted({s for s in scopes if isinstance(s, str) and _SCOPE.fullmatch(s)}))
        if isinstance(url, str):
            parts = urlsplit(url)
            match = _GATEWAY_PATH.fullmatch(parts.path)
            if parts.scheme == "https" and parts.netloc == "api.sprites.dev" and match:
                route_provider, identifier = match.groups()
                base = f"{GATEWAY}/{route_provider}" + (f"/{identifier}" if identifier else "")
                connection = Connection(route_provider, identifier or "", base, scopes)
                key = (route_provider, identifier)
                if key not in connections or len(connections[key].scopes) < len(scopes):
                    connections[key] = connection

        for key, child in node.items():
            if key in {"available", "available_providers", "unconnected"}:
                continue
            walk(child, provider)

    walk(payload)
    return tuple(connections[key] for key in sorted(connections))


def _cache_connections(db_path, discovery):
    with sqlite3.connect(db_path, timeout=5) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS connectors (
                provider TEXT NOT NULL, connection_id TEXT NOT NULL,
                base_url TEXT NOT NULL, scopes_json TEXT NOT NULL, discovered_at TEXT NOT NULL,
                PRIMARY KEY (provider, connection_id)
            )
        """)
        db.execute("DELETE FROM connectors")
        db.executemany(
            "INSERT INTO connectors (provider, connection_id, base_url, scopes_json, discovered_at) "
            "VALUES (?, ?, ?, ?, ?)",
            [(c.provider, c.connection_id, c.base_url, json.dumps(c.scopes), discovery.checked_at)
             for c in discovery.connections],
        )


def discover(db_path=None):
    """Fetch fresh grants. A failed request never revives previously cached grants."""
    checked_at = datetime.now(timezone.utc).isoformat()
    request = Request(f"{GATEWAY}/list", headers={"Accept": "application/json"})
    try:
        with open_request(request, timeout=5) as response:
            data = response.read(_MAX_DISCOVERY + 1)
        if len(data) > _MAX_DISCOVERY:
            return Discovery("invalid_response", checked_at)
        payload = json.loads(data)
        if not isinstance(payload, (dict, list)):
            return Discovery("invalid_response", checked_at)
        result = Discovery("live", checked_at, _connections(payload))
    except HTTPError as exc:
        status = "sprite_identity_required" if exc.code == 401 else "gateway_http_error"
        return Discovery(status, checked_at)
    except (ValueError, RecursionError):
        return Discovery("invalid_response", checked_at)
    except (URLError, OSError):
        return Discovery("gateway_unavailable", checked_at)

    if db_path is not None:
        _cache_connections(db_path, result)
    return result


def public_connectors(discovery):
    """Expose only provider and scope metadata to public proof."""
    providers = {}
    for connector in discovery.connections:
        providers.setdefault(connector.provider, set()).update(connector.scopes)
    return {
        "status": discovery.status,
        "checked_at": discovery.checked_at,
        "connectors": [
            {"provider": provider, "scopes": sorted(scopes)}
            for provider, scopes in sorted(providers.items())
        ],
    }



class GatewayError(RuntimeError):
    pass


def connection_for(discovery, *names):
    """Pick the single granted connection whose provider matches one of names."""
    if discovery is None:
        return None
    matches = [c for c in discovery.connections if any(n in c.provider for n in names)]
    return matches[0] if len(matches) == 1 else None


def call_json(connection, method, path, body=None, *, timeout=60, headers=None, maximum=4 * 1024 * 1024, raw=None):
    """JSON request through the gateway. Never sends an Authorization header."""
    url = f"{connection.base_url}/{path.lstrip('/')}"
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    request = Request(url, data=data, method=method, headers={
        "Accept": "application/json", **({"Content-Type": "application/json"} if body is not None else {}), **(headers or {})})
    try:
        with open_request(request, timeout=timeout) as response:
            payload = response.read(maximum + 1)
    except HTTPError as exc:
        raise GatewayError(f"{connection.provider} returned HTTP {exc.code}", exc.code) from None
    except (URLError, OSError):
        raise GatewayError(f"{connection.provider} gateway unavailable", None) from None
    if len(payload) > maximum:
        raise GatewayError(f"{connection.provider} response too large", None)
    try:
        return json.loads(payload) if payload.strip() else {}
    except ValueError:
        raise GatewayError(f"{connection.provider} returned non-JSON", None) from None
